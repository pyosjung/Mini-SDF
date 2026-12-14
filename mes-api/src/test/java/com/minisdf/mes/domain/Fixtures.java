package com.minisdf.mes.domain;

import java.time.Instant;
import java.time.LocalDate;

/** test용 작업지시·차 entity (DB 없이 저장된 행을 읽어 온 것처럼 만든다). */
final class Fixtures {

    static final Instant T0 = Instant.parse("2026-12-14T09:00:00Z");
    static final String OLD_BOOT = "20261214080000";
    static final String NEW_BOOT = "20261214090000";

    private Fixtures() {
    }

    static Instant t(int seconds) {
        return T0.plusSeconds(seconds);
    }

    static ProductionPlan plan() {
        return new ProductionPlan(LocalDate.of(2026, 12, 14), "AVANTE", 100, T0);
    }

    /** 차가 아직 붙지 않은 작업지시. 차는 아래 함수로 붙인다. */
    static WorkOrder wo(long id, int quantity, WorkOrderStatus status) {
        return WorkOrder.restore(id, plan(), quantity, status, status == WorkOrderStatus.PLANNED ? null : T0, null);
    }

    static VehicleUnit unit(long seq, WorkOrder w, UnitStatus status, String bootId, int relaunchCount) {
        Instant launchedAt = status == UnitStatus.QUEUED || status == UnitStatus.CANCELLED ? null : T0;
        Instant completedAt = status.isFinished() ? T0 : null;
        String equipment = status.isFinished() ? "ASSY-03" : null;
        VehicleUnit u = VehicleUnit.restore(seq, w, "AVANTE", status, launchedAt, bootId, completedAt, equipment,
                relaunchCount);
        w.addRestoredUnit(u);
        return u;
    }

    static VehicleUnit queued(long seq, WorkOrder w) {
        return unit(seq, w, UnitStatus.QUEUED, null, 0);
    }

    static VehicleUnit launched(long seq, WorkOrder w, String bootId) {
        return unit(seq, w, UnitStatus.LAUNCHED, bootId, 0);
    }

    static VehicleUnit finished(long seq, WorkOrder w, UnitStatus result) {
        return unit(seq, w, result, OLD_BOOT, 0);
    }

    static VehicleUnit cancelled(long seq, WorkOrder w) {
        return unit(seq, w, UnitStatus.CANCELLED, null, 0);
    }

    static String id(long seq) {
        return VehicleUnit.unitIdOf(seq);
    }
}
