package com.minisdf.mes.domain;

import java.time.Instant;
import java.util.List;

/** test용 차·작업지시. */
final class Fixtures {

    static final Instant T0 = Instant.parse("2026-12-14T09:00:00Z");
    static final String OLD_BOOT = "20261214080000";
    static final String NEW_BOOT = "20261214090000";

    private Fixtures() {
    }

    static Instant t(int seconds) {
        return T0.plusSeconds(seconds);
    }

    static WorkOrder wo(long id, int quantity, WorkOrderStatus status) {
        return new WorkOrder(id, quantity, status, status == WorkOrderStatus.PLANNED ? null : T0, null);
    }

    static VehicleUnit queued(long seq, long woId) {
        return VehicleUnit.queued(seq, woId, "AVANTE");
    }

    static VehicleUnit launched(long seq, long woId, String bootId) {
        return queued(seq, woId).launched(T0, bootId);
    }

    static VehicleUnit finished(long seq, long woId, UnitStatus result) {
        return launched(seq, woId, OLD_BOOT).finished(result, T0, "ASSY-03");
    }

    static VehicleUnit withStatus(VehicleUnit u, UnitStatus status) {
        return new VehicleUnit(u.unitId(), u.seqNo(), u.workOrderId(), u.vehicleModel(), status,
                u.launchedAt(), u.launchedBootId(), u.completedAt(), u.completedEquipment(), u.relaunchCount());
    }

    static VehicleUnit withRelaunch(VehicleUnit u, int relaunchCount) {
        return new VehicleUnit(u.unitId(), u.seqNo(), u.workOrderId(), u.vehicleModel(), u.status(),
                u.launchedAt(), u.launchedBootId(), u.completedAt(), u.completedEquipment(), relaunchCount);
    }

    static ProductionView view(List<WorkOrder> wos, VehicleUnit... units) {
        return new ProductionView(List.of(units), wos);
    }

    static String id(long seq) {
        return VehicleUnit.unitIdOf(seq);
    }
}
