package com.minisdf.mes.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.Objects;

/**
 * 차 1대 ({@code vehicle_unit} 1행). 상태 전이는 이 class의 method가 자기 field를 바꾸고,
 * 저장은 transaction이 끝날 때 Hibernate가 바뀐 field를 찾아 한다 (D-29).
 */
@Entity
@Table(name = "vehicle_unit")
public class VehicleUnit {

    /** {@code unit_id}가 될 수 있는 가장 큰 순서 번호 ("U" + 9자리). */
    public static final long MAX_SEQ_NO = 999_999_999L;

    @Id
    private String unitId;
    private long seqNo;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "work_order_id")
    private WorkOrder workOrder;
    private String vehicleModel;
    @Enumerated(EnumType.STRING)
    private UnitStatus status;
    private Instant launchedAt;
    private String launchedBootId;
    private Instant completedAt;
    private String completedEquipment;
    private int relaunchCount;

    protected VehicleUnit() {
    }

    /** 작업지시 하달로 새로 만든 투입 대기 차. 초기값은 DB 기본값과 같다 (QUEUED, 재투입 0). */
    VehicleUnit(long seqNo, WorkOrder workOrder, String vehicleModel) {
        this.unitId = unitIdOf(seqNo);
        this.seqNo = seqNo;
        this.workOrder = Objects.requireNonNull(workOrder, "workOrder");
        this.vehicleModel = Objects.requireNonNull(vehicleModel, "vehicleModel");
        this.status = UnitStatus.QUEUED;
        this.relaunchCount = 0;
    }

    /** {@code "U" + seq_no 9자리}. 범위를 벗어나면 예외. */
    public static String unitIdOf(long seqNo) {
        if (seqNo < 1 || seqNo > MAX_SEQ_NO) {
            throw new IllegalArgumentException("seq_no out of range: " + seqNo);
        }
        return String.format("U%09d", seqNo);
    }

    // ----- 상태 전이 (호출 조건은 ProductionRules가 확인한다) -----

    void launch(Instant ts, String bootId) {
        status = UnitStatus.LAUNCHED;
        launchedAt = ts;
        launchedBootId = bootId;
    }

    /** line을 떠남. 투입 기록은 남긴다. {@code equipment}가 null이면 모르는 설비 (D-28). */
    void finish(UnitStatus result, Instant ts, String equipment) {
        if (!result.isFinished()) {
            throw new IllegalArgumentException("result must be GOOD or NG: " + result);
        }
        status = result;
        completedAt = ts;
        completedEquipment = equipment;
    }

    /** simulator 재시작으로 사라진 재공을 투입 대기로 되돌린다. 투입 기록은 다시 투입할 때 새로 쓴다 (D-27). */
    void requeue() {
        status = UnitStatus.QUEUED;
        launchedAt = null;
        launchedBootId = null;
        relaunchCount++;
    }

    void cancel() {
        status = UnitStatus.CANCELLED;
        launchedAt = null;
        launchedBootId = null;
    }

    // ----- 조회 -----

    public String getUnitId() {
        return unitId;
    }

    public long getSeqNo() {
        return seqNo;
    }

    public WorkOrder getWorkOrder() {
        return workOrder;
    }

    /** 작업지시 ID. */
    public long getWorkOrderId() {
        return workOrder.getId();
    }

    public String getVehicleModel() {
        return vehicleModel;
    }

    public UnitStatus getStatus() {
        return status;
    }

    public Instant getLaunchedAt() {
        return launchedAt;
    }

    public String getLaunchedBootId() {
        return launchedBootId;
    }

    public Instant getCompletedAt() {
        return completedAt;
    }

    public String getCompletedEquipment() {
        return completedEquipment;
    }

    public int getRelaunchCount() {
        return relaunchCount;
    }

    /** test용: 저장된 행을 읽어 온 것처럼 만든다. */
    static VehicleUnit restore(long seqNo, WorkOrder workOrder, String vehicleModel, UnitStatus status,
            Instant launchedAt, String launchedBootId, Instant completedAt, String completedEquipment,
            int relaunchCount) {
        VehicleUnit u = new VehicleUnit(seqNo, workOrder, vehicleModel);
        u.status = status;
        u.launchedAt = launchedAt;
        u.launchedBootId = launchedBootId;
        u.completedAt = completedAt;
        u.completedEquipment = completedEquipment;
        u.relaunchCount = relaunchCount;
        return u;
    }
}
