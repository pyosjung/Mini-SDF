package com.minisdf.mes.store;

import com.minisdf.mes.domain.WorkOrderStatus;
import java.time.Instant;

/** 작업지시 ({@code work_order} 1행 + 계획의 차종, API 응답). 실적 집계는 조회 API PR에서 붙인다. */
public record WorkOrderRecord(
        long id,
        long planId,
        String vehicleModel,
        int quantity,
        WorkOrderStatus status,
        Instant createdAt,
        Instant releasedAt,
        Instant completedAt) {
}
