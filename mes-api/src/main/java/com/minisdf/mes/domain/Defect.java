package com.minisdf.mes.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.Objects;

/** 불량 ({@code defect}): NG 차 1대 = 1행 (spec §6 실적·불량 집계). 사유는 운영자가 API로 분류한다. */
@Entity
@Table(name = "defect")
public class Defect {

    /** DB 기본값과 같다 (JPA INSERT는 DB 기본값을 쓰지 않는다, D-29). */
    public static final String UNCLASSIFIED = "UNCLASSIFIED";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    private Instant ts;
    private String equipmentCode;
    private Long workOrderId;
    private String unitId;
    private String defectCode = UNCLASSIFIED;
    private int quantity = 1;
    private String note;

    protected Defect() {
    }

    public Defect(Instant ts, String equipmentCode, long workOrderId, String unitId) {
        this.ts = Objects.requireNonNull(ts, "ts");
        this.equipmentCode = Objects.requireNonNull(equipmentCode, "equipmentCode");
        this.workOrderId = workOrderId;
        this.unitId = Objects.requireNonNull(unitId, "unitId");
    }

    public Long getId() {
        return id;
    }

    public Instant getTs() {
        return ts;
    }

    public String getEquipmentCode() {
        return equipmentCode;
    }

    public Long getWorkOrderId() {
        return workOrderId;
    }

    public String getUnitId() {
        return unitId;
    }

    public String getDefectCode() {
        return defectCode;
    }

    public int getQuantity() {
        return quantity;
    }

    public String getNote() {
        return note;
    }
}
