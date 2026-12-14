package com.minisdf.mes.domain;

import java.time.Instant;
import java.util.Objects;

/** 차 1대 ({@code vehicle_unit} 1행). 값이 바뀌면 새 record를 만든다. */
public record VehicleUnit(
        String unitId,
        long seqNo,
        long workOrderId,
        String vehicleModel,
        UnitStatus status,
        Instant launchedAt,
        String launchedBootId,
        Instant completedAt,
        String completedEquipment,
        int relaunchCount) {

    /** {@code unit_id}가 될 수 있는 가장 큰 순서 번호 ("U" + 9자리). */
    public static final long MAX_SEQ_NO = 999_999_999L;

    public VehicleUnit {
        Objects.requireNonNull(unitId, "unitId");
        Objects.requireNonNull(status, "status");
        if (relaunchCount < 0) {
            throw new IllegalArgumentException("relaunchCount < 0");
        }
    }

    /** 작업지시 하달로 새로 만든 투입 대기 차. */
    public static VehicleUnit queued(long seqNo, long workOrderId, String vehicleModel) {
        return new VehicleUnit(unitIdOf(seqNo), seqNo, workOrderId, vehicleModel,
                UnitStatus.QUEUED, null, null, null, null, 0);
    }

    /** {@code "U" + seq_no 9자리}. 범위를 벗어나면 예외. */
    public static String unitIdOf(long seqNo) {
        if (seqNo < 1 || seqNo > MAX_SEQ_NO) {
            throw new IllegalArgumentException("seq_no out of range: " + seqNo);
        }
        return String.format("U%09d", seqNo);
    }

    VehicleUnit launched(Instant ts, String bootId) {
        return new VehicleUnit(unitId, seqNo, workOrderId, vehicleModel, UnitStatus.LAUNCHED,
                ts, bootId, completedAt, completedEquipment, relaunchCount);
    }

    VehicleUnit finished(UnitStatus result, Instant ts, String equipment) {
        return new VehicleUnit(unitId, seqNo, workOrderId, vehicleModel, result,
                launchedAt, launchedBootId, ts, equipment, relaunchCount);
    }

    /** simulator 재시작으로 사라진 재공을 투입 대기로 되돌린다. 투입 기록은 다시 투입할 때 새로 쓴다. */
    VehicleUnit requeued() {
        return new VehicleUnit(unitId, seqNo, workOrderId, vehicleModel, UnitStatus.QUEUED,
                null, null, null, null, relaunchCount + 1);
    }

    VehicleUnit cancelled() {
        return new VehicleUnit(unitId, seqNo, workOrderId, vehicleModel, UnitStatus.CANCELLED,
                null, null, completedAt, completedEquipment, relaunchCount);
    }
}
