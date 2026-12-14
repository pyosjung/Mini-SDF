package com.minisdf.mes.domain;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;

/**
 * 차·작업지시 상태 전이 (spec §6 "투입 순서와 차 상태", "작업지시 상태"). I/O 없는 계산만 한다.
 */
public final class ProductionRules {

    private ProductionRules() {
    }

    /** 작업지시 하달 결과: RELEASED가 된 작업지시와 새로 만들 QUEUED 차. */
    public record Release(WorkOrder workOrder, List<VehicleUnit> newUnits) {
        public Release {
            newUnits = List.copyOf(newUnits);
        }
    }

    /**
     * 작업지시 하달 (API {@code release}). 수량만큼 차를 만들고 {@code seq_no}는 전역 마지막 번호 다음부터 붙인다.
     * 하달 뒤 dispatch를 다시 발행한다.
     *
     * @param lastSeqNo 지금까지 만든 가장 큰 {@code seq_no} (없으면 0)
     */
    public static Release release(WorkOrder wo, String vehicleModel, long lastSeqNo, Instant now) {
        if (wo.status() != WorkOrderStatus.PLANNED) {
            throw new IllegalTransitionException(
                    "work order " + wo.id() + " is " + wo.status() + ", only PLANNED can be released");
        }
        Objects.requireNonNull(vehicleModel, "vehicleModel");
        if (lastSeqNo < 0) {
            throw new IllegalArgumentException("lastSeqNo < 0");
        }
        if (lastSeqNo + wo.quantity() > VehicleUnit.MAX_SEQ_NO) {
            throw new IllegalStateException("seq_no would exceed " + VehicleUnit.MAX_SEQ_NO);
        }
        List<VehicleUnit> units = new ArrayList<>(wo.quantity());
        for (int i = 1; i <= wo.quantity(); i++) {
            units.add(VehicleUnit.queued(lastSeqNo + i, wo.id(), vehicleModel));
        }
        return new Release(wo.released(now), units);
    }

    /**
     * 작업지시 취소 (API {@code cancel}). 투입 대기(QUEUED) 차만 CANCELLED가 되고 line 안의 차는 끝까지 간다.
     * view에는 그 작업지시와 차 전부를 담는다.
     */
    public static Outcome cancel(ProductionView view, WorkOrder wo, Instant now) {
        if (!wo.status().isCancellable()) {
            throw new IllegalTransitionException(
                    "work order " + wo.id() + " is " + wo.status() + ", cannot be cancelled");
        }
        view.put(wo.ended(WorkOrderStatus.CANCELLED, now));
        boolean queueChanged = false;
        if (wo.status() != WorkOrderStatus.PLANNED) {
            for (VehicleUnit u : view.unitsOf(wo)) {
                if (u.status() == UnitStatus.QUEUED) {
                    view.put(u.cancelled());
                    queueChanged = true;
                }
            }
        }
        return applied(view, List.of(), queueChanged, null, null);
    }

    /** launch event. */
    public static Outcome onLaunch(ProductionView view, Events.Launch ev) {
        Optional<VehicleUnit> found = view.unit(ev.unitId());
        if (found.isEmpty()) {
            return Outcome.ignored(Disposition.UNKNOWN_UNIT, null);
        }
        VehicleUnit unit = found.get();
        switch (unit.status()) {
            case GOOD, NG -> {
                return Outcome.ignored(Disposition.FINISHED_UNIT,
                        "launch for finished unit " + unit.unitId() + " (" + unit.status() + "), ignored");
            }
            case LAUNCHED -> {
                return Outcome.ignored(Disposition.DUPLICATE, null);
            }
            default -> {
                // QUEUED, 또는 취소됐지만 그 전에 이미 투입된 CANCELLED 차
            }
        }
        boolean wasQueued = unit.status() == UnitStatus.QUEUED;
        view.put(unit.launched(ev.ts(), ev.bootId()));
        WorkOrder wo = view.workOrderOf(unit);
        if (wo.status() == WorkOrderStatus.RELEASED) {
            view.put(wo.inProgress());
        }
        return applied(view, List.of(), wasQueued, null, null);
    }

    /** unit event (차가 line을 떠남). */
    public static Outcome onUnitDone(ProductionView view, Events.UnitDone ev) {
        Optional<VehicleUnit> found = view.unit(ev.unitId());
        if (found.isEmpty()) {
            return Outcome.ignored(Disposition.UNKNOWN_UNIT, null);
        }
        VehicleUnit unit = found.get();
        if (unit.status().isFinished()) {
            // QoS 1 재전송이거나, 재시작 뒤 다시 투입한 차가 한 번 더 완성된 경우 (spec §6 장애 한계)
            return Outcome.ignored(Disposition.DUPLICATE, "unit " + unit.unitId() + " already "
                    + unit.status() + ", ignored " + ev.result() + " from " + ev.equipment());
        }
        List<NewDefect> defects = new ArrayList<>();
        boolean queueChanged = finish(view, unit, ev, defects);
        return applied(view, defects, queueChanged, null, null);
    }

    /**
     * {@code simulator}의 {@code online: true}. 새 기동이면 옛 기동에서 line 안에 있던 차를 정리한다:
     * ingest가 실적을 저장한 차는 그 실적으로 끝내고, 없으면 투입 대기로 되돌린다.
     * 열린 비가동은 {@link DowntimeRules#onSimulatorRestart}로 따로 닫는다 ({@code newBootId}가 있을 때).
     *
     * @param lastBootId mes-api가 마지막으로 처리한 기동 ({@code line_state.sim_boot_id})
     * @param recorded   view의 LAUNCHED 차 중 ingest {@code production_unit}에 있는 것 ({@code unit_id} → 행)
     */
    public static Outcome onSimulatorOnline(ProductionView view, String lastBootId,
            Events.SimulatorOnline ev, Map<String, Events.RecordedUnit> recorded) {
        if (ev.bootId() == null) {
            return new Outcome(Disposition.APPLIED, List.of(), List.of(), List.of(), true, null,
                    "simulator online without boot_id, work in progress not checked");
        }
        if (ev.bootId().equals(lastBootId)) {
            // 같은 기동 (gateway·MQTT 재연결): 재공은 그대로, 목록만 다시 보낸다
            return new Outcome(Disposition.APPLIED, List.of(), List.of(), List.of(), true, null, null);
        }
        List<NewDefect> defects = new ArrayList<>();
        for (VehicleUnit unit : view.units()) {
            if (unit.status() != UnitStatus.LAUNCHED || ev.bootId().equals(unit.launchedBootId())) {
                continue;
            }
            Events.RecordedUnit rec = recorded.get(unit.unitId());
            if (rec != null) {
                finish(view, unit, rec.asEvent(), defects);
            } else if (view.workOrderOf(unit).status() == WorkOrderStatus.CANCELLED) {
                // 취소된 작업지시의 차는 다시 투입하지 않는다
                view.put(unit.cancelled());
            } else {
                view.put(unit.requeued());
            }
        }
        return applied(view, defects, true, ev.bootId(), null);
    }

    /** 차를 GOOD/NG로 끝내고 작업지시 상태를 맞춘다. 끝내기 전에 QUEUED였으면 true. */
    private static boolean finish(ProductionView view, VehicleUnit unit, Events.UnitDone ev,
            List<NewDefect> defects) {
        boolean wasQueued = unit.status() == UnitStatus.QUEUED;
        view.put(unit.finished(ev.result(), ev.ts(), ev.equipment()));
        // 모르는 설비 code는 호출하는 쪽이 비운다: 불량 행은 설비 없이 만들 수 없다 (spec §6 D-28)
        if (ev.result() == UnitStatus.NG && ev.equipment() != null) {
            defects.add(new NewDefect(ev.ts(), ev.equipment(), unit.workOrderId(), unit.unitId()));
        }
        WorkOrder wo = view.workOrderOf(unit);
        if (!wo.status().isTerminal()) {
            List<VehicleUnit> all = view.unitsOf(wo);
            if (all.stream().allMatch(u -> u.status().isClosed())) {
                // 받은 순서가 아니라 실제로 가장 늦게 끝난 차의 시각 (재시작 복구는 seq_no 순으로 처리한다, D-27)
                Instant last = all.stream().map(VehicleUnit::completedAt).filter(Objects::nonNull)
                        .max(Instant::compareTo).orElse(ev.ts());
                view.put(wo.ended(WorkOrderStatus.DONE, last));
            } else {
                view.put(wo.inProgress());
            }
        }
        return wasQueued;
    }

    private static Outcome applied(ProductionView view, List<NewDefect> defects,
            boolean publishDispatch, String newBootId, String warning) {
        return new Outcome(Disposition.APPLIED, view.changedUnits(), view.changedWorkOrders(),
                defects, publishDispatch, newBootId, warning);
    }
}
