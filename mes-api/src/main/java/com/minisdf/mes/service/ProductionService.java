package com.minisdf.mes.service;

import com.minisdf.mes.domain.Disposition;
import com.minisdf.mes.domain.Downtime;
import com.minisdf.mes.domain.DowntimeRules;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.domain.LineState;
import com.minisdf.mes.domain.Outcome;
import com.minisdf.mes.domain.ProductionPlan;
import com.minisdf.mes.domain.ProductionRules;
import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.domain.VehicleUnit;
import com.minisdf.mes.domain.WorkOrder;
import com.minisdf.mes.store.DefectRepository;
import com.minisdf.mes.store.DowntimeRepository;
import com.minisdf.mes.store.LineStateRepository;
import com.minisdf.mes.store.ProductionPlanRepository;
import com.minisdf.mes.store.SqlQueries;
import com.minisdf.mes.store.VehicleUnitRepository;
import com.minisdf.mes.store.WorkOrderRepository;
import java.time.Clock;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/**
 * event 1개·API 명령 1개 = transaction 1개 (spec §6). entity를 읽어 상태 계산({@code domain})에 넘긴다.
 * 바뀐 entity는 commit 때 Hibernate가 저장한다 (D-29).
 *
 * <p>차·작업지시를 바꾸는 method는 먼저 {@code line_state} 행을 잠가 한 번에 하나씩 돌게 한다 (D-28 2번).
 * dispatch를 다시 발행해야 하면 commit이 끝난 뒤에 {@link DispatchSignal}에 알린다.
 */
@Service
public class ProductionService {

    private static final Logger log = LoggerFactory.getLogger(ProductionService.class);

    private final VehicleUnitRepository units;
    private final WorkOrderRepository workOrders;
    private final ProductionPlanRepository plans;
    private final DefectRepository defects;
    private final DowntimeRepository downtimes;
    private final LineStateRepository lineState;
    private final SqlQueries sql;
    private final DispatchSignal dispatch;
    private final Clock clock;

    public ProductionService(VehicleUnitRepository units, WorkOrderRepository workOrders,
            ProductionPlanRepository plans, DefectRepository defects, DowntimeRepository downtimes,
            LineStateRepository lineState, SqlQueries sql, DispatchSignal dispatch, Clock clock) {
        this.units = units;
        this.workOrders = workOrders;
        this.plans = plans;
        this.defects = defects;
        this.downtimes = downtimes;
        this.lineState = lineState;
        this.sql = sql;
        this.dispatch = dispatch;
        this.clock = clock;
    }

    // ----- MQTT event -----

    @Transactional
    public Disposition onLaunch(Events.Launch ev) {
        lineState.lockLine1();
        return finish(ProductionRules.onLaunch(units.findById(ev.unitId()), ev));
    }

    /** unit event. {@code equipment}에 없는 설비 code면 경고 log를 남기고 비워서 계산한다 (D-28). */
    @Transactional
    public Disposition onUnitDone(Events.UnitDone ev) {
        Events.UnitDone checked = ev;
        if (ev.equipment() != null && !sql.equipmentExists(ev.equipment())) {
            log.warn("unit {}: unknown equipment {}, stored without equipment (no defect row)",
                    ev.unitId(), ev.equipment());
            checked = new Events.UnitDone(ev.ts(), ev.unitId(), null, ev.result());
        }
        lineState.lockLine1();
        return finish(ProductionRules.onUnitDone(units.findById(checked.unitId()), checked));
    }

    /**
     * {@code simulator} online. 새 기동이면 옛 기동의 재공을 실적으로 끝내거나 되돌리고, {@code line_state}에 기동을
     * 기억하고, 열린 비가동을 online 시각으로 닫는다. 모두 한 transaction이다.
     */
    @Transactional
    public Disposition onSimulatorOnline(Events.SimulatorOnline ev) {
        LineState line = lineState.lockLine1();
        String lastBoot = line.getSimBootId();
        boolean newBoot = ev.bootId() != null && !ev.bootId().equals(lastBoot);
        List<VehicleUnit> launched = List.of();
        Map<String, Events.RecordedUnit> recorded = Map.of();
        if (newBoot) {
            launched = units.findByStatus(UnitStatus.LAUNCHED);
            // production_unit은 ingest의 table이라 JPA가 바꾸지 않는다: SQL로 읽어도 flush와 상관없다 (D-29 4번)
            recorded = sql.recordedUnits(launched.stream().map(VehicleUnit::getUnitId).toList());
        }
        Outcome o = ProductionRules.onSimulatorOnline(launched, lastBoot, ev, recorded);
        if (o.newBootId() != null) {
            line.rememberBoot(o.newBootId(), clock.instant());
            List<Downtime> open = downtimes.findByEndedAtIsNullOrderById();
            List<DowntimeRules.Close> closes = DowntimeRules.onSimulatorRestart(
                    open.stream().map(Downtime::asOpen).toList(), ev.ts());
            for (int i = 0; i < open.size(); i++) {
                open.get(i).close(closes.get(i));
            }
            log.info("simulator boot {} (was {}): {} units in line checked, {} downtime closed",
                    o.newBootId(), lastBoot, launched.size(), open.size());
        }
        return finish(o);
    }

    /** status event → 비가동 열기·닫기. {@code equipment}에 없는 설비면 무시한다 (D-28). */
    @Transactional
    public void onStatus(Events.Status ev) {
        if (!sql.equipmentExists(ev.equipment())) {
            log.warn("status of unknown equipment {} ignored", ev.equipment());
            return;
        }
        Optional<Downtime> open = downtimes.findByEquipmentCodeAndEndedAtIsNull(ev.equipment());
        DowntimeRules.Decision d = DowntimeRules.onStatus(open.map(Downtime::asOpen),
                Optional.ofNullable(downtimes.lastClosedEnd(ev.equipment())), ev);
        switch (d) {
            case DowntimeRules.Open o -> {
                downtimes.save(new Downtime(o));
                log.info("downtime opened: {} at {} (work order {})", o.equipment(), o.startedAt(), o.workOrderId());
            }
            case DowntimeRules.Close c -> {
                open.orElseThrow().close(c);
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
        return PlanRecord.of(plans.save(new ProductionPlan(planDate, vehicleModel, quantity, clock.instant())));
    }

    @Transactional
    public WorkOrderRecord createWorkOrder(long planId, int quantity) {
        ProductionPlan plan = plans.findById(planId)
                .orElseThrow(() -> new NotFoundException("plan " + planId + " not found"));
        return WorkOrderRecord.of(workOrders.save(new WorkOrder(plan, quantity, clock.instant())));
    }

    /** 하달: 수량만큼 QUEUED 차를 만들고 dispatch를 다시 발행한다. PLANNED가 아니면 409. */
    @Transactional
    public WorkOrderRecord release(long id) {
        lineState.lockLine1();
        WorkOrder wo = workOrder(id);
        // 새 차는 작업지시를 통해 저장된다 (cascade PERSIST)
        List<VehicleUnit> created = wo.release(units.lastSeqNo(), clock.instant());
        afterCommit();
        log.info("work order {} released: {} units", id, created.size());
        return WorkOrderRecord.of(wo);
    }

    /** 취소: QUEUED 차만 CANCELLED, line 안의 차는 끝까지 간다. 끝 상태면 409. */
    @Transactional
    public WorkOrderRecord cancel(long id) {
        lineState.lockLine1();
        WorkOrder wo = workOrder(id);
        if (wo.cancel(clock.instant())) {
            afterCommit();
        }
        log.info("work order {} cancelled", id);
        return WorkOrderRecord.of(wo);
    }

    // ----- 내부 -----

    private WorkOrder workOrder(long id) {
        return workOrders.findById(id).orElseThrow(() -> new NotFoundException("work order " + id + " not found"));
    }

    private Disposition finish(Outcome o) {
        if (o.warning() != null) {
            log.warn(o.warning());
        }
        defects.saveAll(o.newDefects());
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
