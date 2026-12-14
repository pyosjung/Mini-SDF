package com.minisdf.mes.store;

import java.time.Instant;
import java.time.LocalDate;

/** 생산 계획 ({@code production_plan} 1행, API 응답). */
public record PlanRecord(long id, LocalDate planDate, String vehicleModel, int quantity, Instant createdAt) {
}
