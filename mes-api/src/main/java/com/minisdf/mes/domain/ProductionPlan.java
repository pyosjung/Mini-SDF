package com.minisdf.mes.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.time.LocalDate;
import java.util.Objects;

/** 생산 계획 ({@code production_plan}). 작업지시의 차종은 계획을 따른다. */
@Entity
@Table(name = "production_plan")
public class ProductionPlan {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    private LocalDate planDate;
    private String vehicleModel;
    private int quantity;
    private Instant createdAt;

    protected ProductionPlan() {
    }

    public ProductionPlan(LocalDate planDate, String vehicleModel, int quantity, Instant createdAt) {
        this.planDate = Objects.requireNonNull(planDate, "planDate");
        this.vehicleModel = Objects.requireNonNull(vehicleModel, "vehicleModel");
        if (quantity < 1) {
            throw new IllegalArgumentException("quantity < 1");
        }
        this.quantity = quantity;
        // DB 기본값(now())은 JPA INSERT에서 쓰이지 않으므로 직접 넣는다 (D-29)
        this.createdAt = Objects.requireNonNull(createdAt, "createdAt");
    }

    public Long getId() {
        return id;
    }

    public LocalDate getPlanDate() {
        return planDate;
    }

    public String getVehicleModel() {
        return vehicleModel;
    }

    public int getQuantity() {
        return quantity;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }
}
