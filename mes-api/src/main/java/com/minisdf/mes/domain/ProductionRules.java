package com.minisdf.mes.domain;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * event에 따른 차·작업지시 상태 전이 (spec §6 "투입 순서와 차 상태", "작업지시 상태").
 * entity를 받아 그 method로 상태를 바꾼다. DB·MQTT는 모른다 (D-29): 호출하는 쪽이 entity를 읽어 넘기고,
 * 바뀐 entity는 Hibernate가 commit 때 저장한다.
 *
 * <p>하달·취소(운영자 명령)는 {@link WorkOrder#release}, {@link WorkOrder#cancel}.
 */
public final class ProductionRules {

    private ProductionRules() {
    }

    /** launch event. {@code unit}은 event의 차 (MES에 없으면 empty). */
    public static Outcome onLaunch(Optional<VehicleUnit> found, Events.Launch ev) {
        if (found.isEmpty()) {
            return Outcome.ignored(Disposition.UNKNOWN_UNIT, null);
        }
        VehicleUnit unit = found.get();
        switch (unit.getStatus()) {
            case GOOD, NG -> {
                return Outcome.ignored(Disposition.FINISHED_UNIT, "launch for finished unit "
                        + unit.getUnitId() + " (" + unit.getStatus() + "), ignored");
            }
            case LAUNCHED -> {
                return Outcome.ignored(Disposition.DUPLICATE, null);
            }
            default -> {
                // QUEUED, 또는 취소됐지만 그 전에 이미 투입된 CANCELLED 차 (실제로 line 안에 있다)
            }
        }
        boolean wasQueued = unit.getStatus() == UnitStatus.QUEUED;
        unit.launch(ev.ts(), ev.bootId());
        unit.getWorkOrder().unitLaunched();
        // CANCELLED 차는 목록에 없었으므로 목록이 바뀌지 않는다
        return Outcome.applied(List.of(), wasQueued, null, null);
    }

    /** unit event (차가 line을 떠남). {@code ev.equipment()}가 null이면 모르는 설비 (D-28): 불량 행을 만들지 않는다. */
    public static Outcome onUnitDone(Optional<VehicleUnit> found, Events.UnitDone ev) {
        if (found.isEmpty()) {
            return Outcome.ignored(Disposition.UNKNOWN_UNIT, null);
        }
        VehicleUnit unit = found.get();
        if (unit.getStatus().isFinished()) {
            // QoS 1 재전송이거나, 재시작 뒤 다시 투입한 차가 한 번 더 완성된 경우 (spec §6 장애 한계)
            return Outcome.ignored(Disposition.DUPLICATE, "unit " + unit.getUnitId() + " already "
                    + unit.getStatus() + ", ignored " + ev.result() + " from " + ev.equipment());
        }
        List<Defect> defects = new ArrayList<>();
        boolean wasQueued = finish(unit, ev, defects);
        // launch를 놓친 QUEUED 차가 끝나면 목록에서 빠진다 (Codex review PR #44)
        return Outcome.applied(defects, wasQueued, null, null);
    }

    /**
     * {@code simulator}의 {@code online: true}. 새 기동이면 옛 기동에서 line 안에 있던 차를 정리한다:
     * ingest가 실적을 저장한 차는 그 실적으로 끝내고, 없으면 투입 대기로 되돌린다 (취소된 작업지시의 차는 CANCELLED, D-27).
     * 열린 비가동은 {@link DowntimeRules#onSimulatorRestart}로 따로 닫는다 ({@code newBootId}가 있을 때).
     *
     * @param launched   LAUNCHED인 차 전부 (작업지시와 그 차들을 따라갈 수 있어야 한다)
     * @param lastBootId mes-api가 마지막으로 처리한 기동 ({@code line_state.sim_boot_id})
     * @param recorded   ingest {@code production_unit}에 있는 실적 ({@code unit_id} → 행)
     */
    public static Outcome onSimulatorOnline(List<VehicleUnit> launched, String lastBootId,
            Events.SimulatorOnline ev, Map<String, Events.RecordedUnit> recorded) {
        if (ev.bootId() == null) {
            return Outcome.applied(List.of(), true, null,
                    "simulator online without boot_id, work in progress not checked");
        }
        if (ev.bootId().equals(lastBootId)) {
            // 같은 기동 (gateway·MQTT 재연결): 재공은 그대로, 목록만 다시 보낸다
            return Outcome.applied(List.of(), true, null, null);
        }
        List<Defect> defects = new ArrayList<>();
        // seq_no 순으로 처리한다 (작업지시 완료 시각은 처리 순서와 상관없이 가장 늦은 차, D-27)
        List<VehicleUnit> ordered = launched.stream()
                .sorted(Comparator.comparingLong(VehicleUnit::getSeqNo)).toList();
        for (VehicleUnit unit : ordered) {
            if (unit.getStatus() != UnitStatus.LAUNCHED || ev.bootId().equals(unit.getLaunchedBootId())) {
                continue;
            }
            Events.RecordedUnit rec = recorded.get(unit.getUnitId());
            if (rec != null) {
                finish(unit, rec.asEvent(), defects);
            } else if (unit.getWorkOrder().getStatus() == WorkOrderStatus.CANCELLED) {
                unit.cancel();
            } else {
                unit.requeue();
            }
        }
        return Outcome.applied(defects, true, ev.bootId(), null);
    }

    /** 차를 GOOD/NG로 끝내고 작업지시 상태를 맞춘다. 끝내기 전에 QUEUED였으면 true. */
    private static boolean finish(VehicleUnit unit, Events.UnitDone ev, List<Defect> defects) {
        boolean wasQueued = unit.getStatus() == UnitStatus.QUEUED;
        unit.finish(ev.result(), ev.ts(), ev.equipment());
        if (ev.result() == UnitStatus.NG && ev.equipment() != null) {
            defects.add(new Defect(ev.ts(), ev.equipment(), unit.getWorkOrderId(), unit.getUnitId()));
        }
        unit.getWorkOrder().unitFinished();
        return wasQueued;
    }
}
