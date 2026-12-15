package com.minisdf.mes.domain;

import java.time.Instant;
import java.util.Objects;

/** MQTT로 받은 event 중 상태 계산에 쓰는 값 (payload 형식은 spec §2). */
public final class Events {

    private Events() {
    }

    /** launch payload. */
    public record Launch(Instant ts, String unitId, String bootId) {
        public Launch {
            Objects.requireNonNull(ts, "ts");
            Objects.requireNonNull(unitId, "unitId");
        }
    }

    /** unit payload. {@code result}는 GOOD 또는 NG, {@code equipment}는 차가 떠난 설비 (`equipment`에 없는 code면 null). */
    public record UnitDone(Instant ts, String unitId, String equipment, UnitStatus result) {
        public UnitDone {
            Objects.requireNonNull(ts, "ts");
            Objects.requireNonNull(unitId, "unitId");
            if (result == null || !result.isFinished()) {
                throw new IllegalArgumentException("result must be GOOD or NG: " + result);
            }
        }
    }

    /** {@code sys/connection/simulator}의 {@code online: true}. */
    public record SimulatorOnline(Instant ts, String bootId) {
        public SimulatorOnline {
            Objects.requireNonNull(ts, "ts");
        }
    }

    /** status payload. {@code workOrderId}는 그 순간 설비에 있는 차의 작업지시 (없으면 null). */
    public record Status(Instant ts, String equipment, EquipmentStatus status, Long workOrderId) {
        public Status {
            Objects.requireNonNull(ts, "ts");
            Objects.requireNonNull(equipment, "equipment");
            Objects.requireNonNull(status, "status");
        }
    }

    /** ingest의 {@code production_unit} 1행 (재시작 때 MES가 놓친 unit event를 메우는 데 쓴다). */
    public record RecordedUnit(Instant ts, String unitId, String equipment, UnitStatus result) {
        public RecordedUnit {
            if (result == null || !result.isFinished()) {
                throw new IllegalArgumentException("result must be GOOD or NG: " + result);
            }
        }

        public UnitDone asEvent() {
            return new UnitDone(ts, unitId, equipment, result);
        }
    }
}
