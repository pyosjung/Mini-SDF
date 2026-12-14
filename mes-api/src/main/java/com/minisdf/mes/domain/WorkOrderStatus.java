package com.minisdf.mes.domain;

/** 작업지시 상태 ({@code work_order.status}). */
public enum WorkOrderStatus {
    PLANNED,
    RELEASED,
    IN_PROGRESS,
    DONE,
    CANCELLED;

    /** 끝 상태. 늦게 온 event는 차 상태만 바꾸고 작업지시 상태는 바꾸지 않는다. */
    public boolean isTerminal() {
        return this == DONE || this == CANCELLED;
    }

    public boolean isCancellable() {
        return this == PLANNED || this == RELEASED || this == IN_PROGRESS;
    }
}
