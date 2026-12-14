package com.minisdf.mes.service;

import com.minisdf.mes.domain.WorkOrder;
import com.minisdf.mes.domain.WorkOrderStatus;
import java.time.Instant;

/** 작업지시 API 응답 (계획의 차종 포함). 실적 집계는 조회 API PR에서 붙인다. */
public record WorkOrderRecord(
        long id,
        long planId,
        String vehicleModel,
        int quantity,
        WorkOrderStatus status,
        Instant createdAt,
        Instant releasedAt,
        Instant completedAt) {

    /** transaction 안에서 부른다 (계획은 lazy). */
    static WorkOrderRecord of(WorkOrder w) {
        return new WorkOrderRecord(w.getId(), w.getPlan().getId(), w.getPlan().getVehicleModel(), w.getQuantity(),
                w.getStatus(), w.getCreatedAt(), w.getReleasedAt(), w.getCompletedAt());
    }
}
