package com.minisdf.mes.domain;

import java.time.Instant;

/** NG 차 1대마다 만들 {@code defect} 행 ({@code defect_code}는 DB 기본값 UNCLASSIFIED). */
public record NewDefect(Instant ts, String equipment, long workOrderId, String unitId) {
}
