package com.minisdf.mes.domain;

/** 차 1대의 상태 ({@code vehicle_unit.status}). */
public enum UnitStatus {
    QUEUED,
    LAUNCHED,
    GOOD,
    NG,
    CANCELLED;

    /** line을 떠나 실적이 정해졌다 (GOOD 또는 NG). 이후 event로 바뀌지 않는다. */
    public boolean isFinished() {
        return this == GOOD || this == NG;
    }

    /** 작업지시 완료 판단에서 더 기다릴 것이 없는 상태 (GOOD, NG, CANCELLED). */
    public boolean isClosed() {
        return isFinished() || this == CANCELLED;
    }
}
