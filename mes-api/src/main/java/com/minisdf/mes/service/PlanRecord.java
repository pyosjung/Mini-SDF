package com.minisdf.mes.service;

import com.minisdf.mes.domain.ProductionPlan;
import java.time.Instant;
import java.time.LocalDate;

/** 생산 계획 API 응답. */
public record PlanRecord(long id, LocalDate planDate, String vehicleModel, int quantity, Instant createdAt) {

    static PlanRecord of(ProductionPlan p) {
        return new PlanRecord(p.getId(), p.getPlanDate(), p.getVehicleModel(), p.getQuantity(), p.getCreatedAt());
    }
}
