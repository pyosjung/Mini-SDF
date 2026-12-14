package com.minisdf.mes.service;

import com.minisdf.mes.domain.Disposition;
import com.minisdf.mes.domain.DowntimeRules;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.domain.Outcome;
import com.minisdf.mes.domain.ProductionRules;
import com.minisdf.mes.domain.ProductionView;
import com.minisdf.mes.domain.WorkOrder;
import com.minisdf.mes.store.MesStore;
import com.minisdf.mes.store.PlanRecord;
import com.minisdf.mes.store.WorkOrderRecord;
import java.time.Clock;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/**
 * event 1개·API 명령 1개 = transaction 1개 (spec §6). DB에서 view를 읽어 {@code domain} 계산에 넘기고 결과를 저장한다.
 *
 * <p>차·작업지시를 바꾸는 method는 먼저 {@link MesStore#lockLine()}으로 한 번에 하나씩 돌게 한다 (D-28).
 * dispatch를 다시 발행해야 하면 commit이 끝난 뒤에 {@link DispatchSignal}에 알린다.
 */
@Service
public class ProductionService {

    private static final Logger log = LoggerFactory.getLogger(ProductionService.class);

    private final MesStore store;
    private final DispatchSignal dispatch;
    private final Clock clock;

    public ProductionService(MesStore store, DispatchSignal dispatch, Clock clock) {
        this.store = store;
        this.dispatch = dispatch;
        this.clock = clock;
    }

    // ----- MQTT event -----

    @Transactional
    public Disposition onLaunch(Events.Launch ev) {
        store.lockLine();
        return save(ProductionRules.onLaunch(store.viewOfUnit(ev.unitId()), ev));
    }

    /** unit event. {@code equipment}에 없는 설비 code면 경고 log를 남기고 비워서 계산한다 (D-28). */
    @Transactional
    public Disposition onUnitDone(Events.UnitDone ev) {
        Events.UnitDone checked = ev;
        if (ev.equipment() != null && !store.equipmentExists(ev.equipment())) {
            log.warn("unit {}: unknown equipment {}, stored without equipment (no defect row)",
                    ev.unitId(), ev.equipment());
            checked = new Events.UnitDone(ev.ts(), ev.unitId(), null, ev.result());
        }
        store.lockLine();
        return save(ProductionRules.onUnitDone(store.viewOfUnit(checked.unitId()), checked));
    }

    /**
     * {@code simulator} online. 새 기동이면 옛 기동의 재공을 실적으로 끝내거나 되돌리고, {@code line_state}에 기동을
     * 기억하고, 열린 비가동을 online 시각으로 닫는다. 모두 한 transaction이다.
     */
    @Transactional
    public Disposition onSimulatorOnline(Events.SimulatorOnline ev) {
        store.lockLine();
        String lastBoot = store.simBootId();
        boolean newBoot = ev.bootId() != null && !ev.bootId().equals(lastBoot);
        ProductionView view;
        Map<String, Events.RecordedUnit> recorded;
        if (newBoot) {
            view = store.launchedView();
            recorded = store.recordedUnits(store.launchedUnitIds());
        } else {
            view = new ProductionView(List.of(), List.of());
            recorded = Map.of();
        }
        Outcome o = ProductionRules.onSimulatorOnline(view, lastBoot, ev, recorded);
        if (o.newBootId() != null) {
            store.setSimBootId(o.newBootId(), clock.instant());
            for (DowntimeRules.Close c : DowntimeRules.onSimulatorRestart(store.allOpenDowntime(), ev.ts())) {
                store.closeDowntime(c);
            }
            log.info("simulator boot {} (was {}): {} units and {} work orders updated",
                    o.newBootId(), lastBoot, o.changedUnits().size(), o.changedWorkOrders().size());
        }
        return save(o);
    }

    /** status event → 비가동 열기·닫기. {@code equipment}에 없는 설비면 무시한다 (D-28). */
    @Transactional
    public void onStatus(Events.Status ev) {
        if (!store.equipmentExists(ev.equipment())) {
            log.warn("status of unknown equipment {} ignored", ev.equipment());
            return;
        }
        DowntimeRules.Decision d = DowntimeRules.onStatus(store.openDowntime(ev.equipment()),
                store.lastClosedDowntimeEnd(ev.equipment()), ev);
        switch (d) {
            case DowntimeRules.Open o -> {
                store.openDowntime(o);
                log.info("downtime opened: {} at {} (work order {})", o.equipment(), o.startedAt(), o.workOrderId());
            }
            case DowntimeRules.Close c -> {
                store.closeDowntime(c);
                log.info("downtime closed: {} at {}", ev.equipment(), c.endedAt());
            }
            case DowntimeRules.Stale s -> log.warn(s.warning());
            case DowntimeRules.Keep k -> {
                // 바꿀 것 없음
            }
        }
    }

    // ----- API -----

    @Transactional
    public PlanRecord createPlan(LocalDate planDate, String vehicleModel, int quantity) {
        return store.insertPlan(planDate, vehicleModel, quantity);
    }

    @Transactional
    public WorkOrderRecord createWorkOrder(long planId, int quantity) {
        if (!store.planExists(planId)) {
            throw new NotFoundException("plan " + planId + " not found");
        }
        return record(store.insertWorkOrder(planId, quantity));
    }

    /** 하달: 수량만큼 QUEUED 차를 만들고 dispatch를 다시 발행한다. PLANNED가 아니면 409. */
    @Transactional
    public WorkOrderRecord release(long id) {
        store.lockLine();
        WorkOrderRecord rec = record(id);
        WorkOrder wo = store.workOrder(id).orElseThrow();
        ProductionRules.Release r = ProductionRules.release(wo, rec.vehicleModel(), store.lastSeqNo(), clock.instant());
        store.updateWorkOrders(List.of(r.workOrder()));
        store.insertUnits(r.newUnits());
        afterCommit();
        log.info("work order {} released: {} units", id, r.newUnits().size());
        return record(id);
    }

    /** 취소: QUEUED 차만 CANCELLED, line 안의 차는 끝까지 간다. 끝 상태면 409. */
    @Transactional
    public WorkOrderRecord cancel(long id) {
        store.lockLine();
        WorkOrder wo = store.workOrder(id).orElseThrow(() -> new NotFoundException("work order " + id + " not found"));
        save(ProductionRules.cancel(store.viewOfWorkOrders(List.of(id)), wo, clock.instant()));
        log.info("work order {} cancelled", id);
        return record(id);
    }

    // ----- 내부 -----

    private WorkOrderRecord record(long id) {
        return store.workOrderRecord(id).orElseThrow(() -> new NotFoundException("work order " + id + " not found"));
    }

    private Disposition save(Outcome o) {
        if (o.warning() != null) {
            log.warn(o.warning());
        }
        store.updateUnits(o.changedUnits());
        store.updateWorkOrders(o.changedWorkOrders());
        store.insertDefects(o.newDefects());
        if (o.publishDispatch()) {
            afterCommit();
        }
        return o.disposition();
    }

    /** commit이 끝난 뒤 dispatch 발행을 알린다 (rollback되면 알리지 않는다). */
    private void afterCommit() {
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCommit() {
                dispatch.request();
            }
        });
    }
}
