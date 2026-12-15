package com.minisdf.mes.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.Objects;

/** 비가동 구간 ({@code downtime}): 고장 1번 = 1행. 열고 닫는 판단은 {@link DowntimeRules}. */
@Entity
@Table(name = "downtime")
public class Downtime {

    /** DB 기본값과 같다 (D-29). */
    public static final String DEFAULT_REASON = "BREAKDOWN_UNCLASSIFIED";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    private String equipmentCode;
    private Instant startedAt;
    private Instant endedAt;
    private Long workOrderId;
    private String reasonCode = DEFAULT_REASON;
    private boolean endEstimated = false;
    private String note;

    protected Downtime() {
    }

    public Downtime(DowntimeRules.Open open) {
        this.equipmentCode = Objects.requireNonNull(open.equipment(), "equipment");
        this.startedAt = Objects.requireNonNull(open.startedAt(), "startedAt");
        this.workOrderId = open.workOrderId();
    }

    /** 이미 닫혀 있으면 그대로 둔다. */
    public void close(DowntimeRules.Close close) {
        if (endedAt == null) {
            endedAt = close.endedAt();
            endEstimated = close.estimated();
        }
    }

    public DowntimeRules.OpenDowntime asOpen() {
        return new DowntimeRules.OpenDowntime(id, equipmentCode, startedAt);
    }

    public Long getId() {
        return id;
    }

    public String getEquipmentCode() {
        return equipmentCode;
    }

    public Instant getStartedAt() {
        return startedAt;
    }

    public Instant getEndedAt() {
        return endedAt;
    }

    public Long getWorkOrderId() {
        return workOrderId;
    }

    public String getReasonCode() {
        return reasonCode;
    }

    public boolean isEndEstimated() {
        return endEstimated;
    }

    public String getNote() {
        return note;
    }
}
