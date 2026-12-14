package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.T0;
import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.t;
import static com.minisdf.mes.domain.Fixtures.view;
import static com.minisdf.mes.domain.Fixtures.wo;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;

/** 작업지시 하달·취소 (spec §6 상태 표 첫 행, 작업지시 상태). */
class ReleaseAndCancelTest {

    @Test
    void releaseCreatesQueuedUnitsAfterLastSeqNo() {
        ProductionRules.Release r = ProductionRules.release(wo(17, 3, WorkOrderStatus.PLANNED), "AVANTE", 152, t(5));

        assertThat(r.workOrder().status()).isEqualTo(WorkOrderStatus.RELEASED);
        assertThat(r.workOrder().releasedAt()).isEqualTo(t(5));
        assertThat(r.newUnits()).extracting(VehicleUnit::unitId)
                .containsExactly("U000000153", "U000000154", "U000000155");
        assertThat(r.newUnits()).allSatisfy(u -> {
            assertThat(u.status()).isEqualTo(UnitStatus.QUEUED);
            assertThat(u.workOrderId()).isEqualTo(17);
            assertThat(u.vehicleModel()).isEqualTo("AVANTE");
            assertThat(u.relaunchCount()).isZero();
        });
    }

    @Test
    void firstReleaseStartsAtSeqNoOne() {
        ProductionRules.Release r = ProductionRules.release(wo(1, 1, WorkOrderStatus.PLANNED), "AVANTE", 0, T0);

        assertThat(r.newUnits()).extracting(VehicleUnit::unitId).containsExactly("U000000001");
    }

    @Test
    void seqNoUpToNineDigitsIsAllowedButNotBeyond() {
        long max = VehicleUnit.MAX_SEQ_NO;
        ProductionRules.Release r = ProductionRules.release(wo(1, 2, WorkOrderStatus.PLANNED), "AVANTE", max - 2, T0);
        assertThat(r.newUnits().get(1).unitId()).isEqualTo("U999999999");

        assertThatThrownBy(() -> ProductionRules.release(wo(1, 2, WorkOrderStatus.PLANNED), "AVANTE", max - 1, T0))
                .isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> VehicleUnit.unitIdOf(0)).isInstanceOf(IllegalArgumentException.class);
    }

    @ParameterizedTest
    @EnumSource(value = WorkOrderStatus.class, names = "PLANNED", mode = EnumSource.Mode.EXCLUDE)
    void onlyPlannedCanBeReleased(WorkOrderStatus status) {
        assertThatThrownBy(() -> ProductionRules.release(wo(1, 1, status), "AVANTE", 0, T0))
                .isInstanceOf(IllegalTransitionException.class);
    }

    @Test
    void cancelReleasedCancelsAllQueuedUnitsAndRepublishes() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.RELEASED);
        Outcome o = ProductionRules.cancel(view(List.of(w), queued(1, 17), queued(2, 17)), w, t(9));

        assertThat(o.changedUnits()).extracting(VehicleUnit::status)
                .containsExactly(UnitStatus.CANCELLED, UnitStatus.CANCELLED);
        assertThat(o.changedWorkOrders()).singleElement().satisfies(x -> {
            assertThat(x.status()).isEqualTo(WorkOrderStatus.CANCELLED);
            assertThat(x.completedAt()).isEqualTo(t(9));
        });
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void cancelInProgressLeavesUnitsInLineAndFinishedUntouched() {
        WorkOrder w = wo(17, 3, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.cancel(
                view(List.of(w), finished(1, 17, UnitStatus.GOOD), launched(2, 17, "b"), queued(3, 17)), w, T0);

        assertThat(o.changedUnits()).singleElement().satisfies(u -> {
            assertThat(u.unitId()).isEqualTo("U000000003");
            assertThat(u.status()).isEqualTo(UnitStatus.CANCELLED);
        });
    }

    @Test
    void cancelWithNothingQueuedDoesNotRepublish() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.cancel(view(List.of(w), launched(1, 17, "b")), w, T0);

        assertThat(o.changedUnits()).isEmpty();
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void cancelPlannedHasNoUnits() {
        WorkOrder w = wo(17, 5, WorkOrderStatus.PLANNED);
        Outcome o = ProductionRules.cancel(view(List.of(w)), w, T0);

        assertThat(o.changedWorkOrders()).extracting(WorkOrder::status).containsExactly(WorkOrderStatus.CANCELLED);
        assertThat(o.publishDispatch()).isFalse();
    }

    @ParameterizedTest
    @EnumSource(value = WorkOrderStatus.class, names = {"DONE", "CANCELLED"})
    void terminalWorkOrderCannotBeCancelled(WorkOrderStatus status) {
        WorkOrder w = wo(17, 1, status);
        assertThatThrownBy(() -> ProductionRules.cancel(view(List.of(w), finished(1, 17, UnitStatus.GOOD)), w, T0))
                .isInstanceOf(IllegalTransitionException.class);
    }
}
