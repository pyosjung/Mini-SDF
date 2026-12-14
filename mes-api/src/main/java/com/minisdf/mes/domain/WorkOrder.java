package com.minisdf.mes.domain;

import java.time.Instant;
import java.util.Objects;

/** 작업지시 ({@code work_order} 1행 중 상태 계산에 필요한 값). */
public record WorkOrder(
        long id,
        int quantity,
        WorkOrderStatus status,
        Instant releasedAt,
        Instant completedAt) {

    public WorkOrder {
        Objects.requireNonNull(status, "status");
        if (quantity < 1) {
            throw new IllegalArgumentException("quantity < 1");
        }
    }

    WorkOrder released(Instant ts) {
        return new WorkOrder(id, quantity, WorkOrderStatus.RELEASED, ts, completedAt);
    }

    WorkOrder inProgress() {
        return new WorkOrder(id, quantity, WorkOrderStatus.IN_PROGRESS, releasedAt, completedAt);
    }

    /** 끝 상태로. {@code completed_at}은 끝 상태가 된 시각이다 (DONE, CANCELLED 모두). */
    WorkOrder ended(WorkOrderStatus end, Instant ts) {
        return new WorkOrder(id, quantity, end, releasedAt, ts);
    }
}
