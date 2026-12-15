package com.minisdf.mes.domain;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Objects;

/**
 * 작업지시 ({@code work_order}). line 단위이고 차종은 계획을 따른다 (D-14). 수량 = 투입 대수 (D-25).
 *
 * <p>상태: PLANNED → RELEASED(하달) → IN_PROGRESS(첫 투입 또는 첫 실적) → DONE(모든 차가 GOOD/NG/CANCELLED).
 * PLANNED·RELEASED·IN_PROGRESS에서 CANCELLED. DONE·CANCELLED는 끝 상태라 늦게 온 event가 바꾸지 않는다 (spec §6).
 */
@Entity
@Table(name = "work_order")
public class WorkOrder {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "plan_id")
    private ProductionPlan plan;
    private int quantity;
    @Enumerated(EnumType.STRING)
    private WorkOrderStatus status;
    private Instant createdAt;
    private Instant releasedAt;
    private Instant completedAt;
    /** 이 작업지시의 차 전부. 하달 때 만든 차는 작업지시를 저장할 때 함께 INSERT된다. */
    @OneToMany(mappedBy = "workOrder", cascade = CascadeType.PERSIST)
    @OrderBy("seqNo")
    private List<VehicleUnit> units = new ArrayList<>();

    protected WorkOrder() {
    }

    /** 새 작업지시 (PLANNED). */
    public WorkOrder(ProductionPlan plan, int quantity, Instant createdAt) {
        this.plan = Objects.requireNonNull(plan, "plan");
        if (quantity < 1) {
            throw new IllegalArgumentException("quantity < 1");
        }
        this.quantity = quantity;
        this.status = WorkOrderStatus.PLANNED;
        this.createdAt = Objects.requireNonNull(createdAt, "createdAt");
    }

    // ----- 운영자 명령 (API) -----

    /**
     * 하달: 수량만큼 QUEUED 차를 만든다. {@code seq_no}는 전역 마지막 번호 다음부터 붙인다.
     * PLANNED가 아니면 {@link IllegalTransitionException} (API 409).
     *
     * @param lastSeqNo 지금까지 만든 가장 큰 {@code seq_no} (없으면 0)
     * @return 새로 만든 차 (seq_no 순)
     */
    public List<VehicleUnit> release(long lastSeqNo, Instant now) {
        if (status != WorkOrderStatus.PLANNED) {
            throw new IllegalTransitionException(
                    "work order " + id + " is " + status + ", only PLANNED can be released");
        }
        if (lastSeqNo < 0) {
            throw new IllegalArgumentException("lastSeqNo < 0");
        }
        if (lastSeqNo + quantity > VehicleUnit.MAX_SEQ_NO) {
            throw new IllegalStateException("seq_no would exceed " + VehicleUnit.MAX_SEQ_NO);
        }
        List<VehicleUnit> created = new ArrayList<>(quantity);
        for (int i = 1; i <= quantity; i++) {
            created.add(new VehicleUnit(lastSeqNo + i, this, plan.getVehicleModel()));
        }
        units.addAll(created);
        status = WorkOrderStatus.RELEASED;
        releasedAt = now;
        return created;
    }

    /**
     * 취소: 투입 대기(QUEUED) 차만 CANCELLED가 되고 line 안의 차는 끝까지 간다.
     * 끝 상태면 {@link IllegalTransitionException}.
     *
     * @return 투입 대기 차 목록이 바뀌었으면 true (dispatch 다시 발행)
     */
    public boolean cancel(Instant now) {
        if (!status.isCancellable()) {
            throw new IllegalTransitionException(
                    "work order " + id + " is " + status + ", cannot be cancelled");
        }
        boolean queueChanged = false;
        for (VehicleUnit u : units) {
            if (u.getStatus() == UnitStatus.QUEUED) {
                u.cancel();
                queueChanged = true;
            }
        }
        status = WorkOrderStatus.CANCELLED;
        completedAt = now;
        return queueChanged;
    }

    // ----- event에 따른 상태 (ProductionRules가 부른다) -----

    /** 차 하나가 투입됐다. RELEASED면 IN_PROGRESS로 (끝 상태는 그대로). */
    void unitLaunched() {
        if (status == WorkOrderStatus.RELEASED) {
            status = WorkOrderStatus.IN_PROGRESS;
        }
    }

    /**
     * 차 하나가 끝났다. 끝 상태가 아니면, 차가 모두 끝났으면 DONE, 아니면 IN_PROGRESS.
     * DONE의 {@code completed_at}은 받은 순서가 아니라 실제로 가장 늦게 끝난 차의 시각이다 (D-27).
     */
    void unitFinished() {
        if (status.isTerminal()) {
            return;
        }
        if (units.size() != quantity) {
            // 완료 판단에는 차 전부가 필요하다 (빠지면 잘못 DONE이 될 수 있다)
            throw new IllegalStateException("work order " + id + " has " + units.size()
                    + " units, expected " + quantity);
        }
        if (units.stream().allMatch(u -> u.getStatus().isClosed())) {
            status = WorkOrderStatus.DONE;
            completedAt = units.stream().map(VehicleUnit::getCompletedAt).filter(Objects::nonNull)
                    .max(Instant::compareTo).orElseThrow();
        } else {
            status = WorkOrderStatus.IN_PROGRESS;
        }
    }

    // ----- 조회 -----

    public Long getId() {
        return id;
    }

    public ProductionPlan getPlan() {
        return plan;
    }

    public int getQuantity() {
        return quantity;
    }

    public WorkOrderStatus getStatus() {
        return status;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }

    public Instant getReleasedAt() {
        return releasedAt;
    }

    public Instant getCompletedAt() {
        return completedAt;
    }

    /** seq_no 순. 바꿀 수 없는 목록. */
    public List<VehicleUnit> getUnits() {
        return Collections.unmodifiableList(units);
    }

    /** test용: 저장된 행을 읽어 온 것처럼 만든다. 차는 {@link #addRestoredUnit}으로 붙인다. */
    static WorkOrder restore(long id, ProductionPlan plan, int quantity, WorkOrderStatus status,
            Instant releasedAt, Instant completedAt) {
        WorkOrder w = new WorkOrder(plan, quantity, Instant.EPOCH);
        w.id = id;
        w.status = status;
        w.releasedAt = releasedAt;
        w.completedAt = completedAt;
        return w;
    }

    void addRestoredUnit(VehicleUnit unit) {
        units.add(unit);
        units.sort((a, b) -> Long.compare(a.getSeqNo(), b.getSeqNo()));
    }
}
