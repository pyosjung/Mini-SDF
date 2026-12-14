package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.T0;
import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.t;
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
        WorkOrder w = wo(17, 3, WorkOrderStatus.PLANNED);

        List<VehicleUnit> created = w.release(152, t(5));

        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.RELEASED);
        assertThat(w.getReleasedAt()).isEqualTo(t(5));
        assertThat(created).extracting(VehicleUnit::getUnitId)
                .containsExactly("U000000153", "U000000154", "U000000155");
        assertThat(created).allSatisfy(u -> {
            assertThat(u.getStatus()).isEqualTo(UnitStatus.QUEUED);
            assertThat(u.getWorkOrder()).isSameAs(w);
            assertThat(u.getVehicleModel()).as("계획의 차종").isEqualTo("AVANTE");
            assertThat(u.getRelaunchCount()).isZero();
            assertThat(u.getLaunchedAt()).isNull();
        });
        assertThat(w.getUnits()).containsExactlyElementsOf(created);
    }

    @Test
    void firstReleaseStartsAtSeqNoOne() {
        assertThat(wo(1, 1, WorkOrderStatus.PLANNED).release(0, T0)).extracting(VehicleUnit::getUnitId)
                .containsExactly("U000000001");
    }

    @Test
    void seqNoUpToNineDigitsIsAllowedButNotBeyond() {
        long max = VehicleUnit.MAX_SEQ_NO;
        assertThat(wo(1, 2, WorkOrderStatus.PLANNED).release(max - 2, T0).get(1).getUnitId()).isEqualTo("U999999999");
        WorkOrder over = wo(1, 2, WorkOrderStatus.PLANNED);
        assertThatThrownBy(() -> over.release(max - 1, T0)).isInstanceOf(IllegalStateException.class);
        assertThat(over.getStatus()).as("거절되면 바뀌지 않는다").isEqualTo(WorkOrderStatus.PLANNED);
        assertThat(over.getUnits()).isEmpty();
        assertThatThrownBy(() -> VehicleUnit.unitIdOf(0)).isInstanceOf(IllegalArgumentException.class);
    }

    @ParameterizedTest
    @EnumSource(value = WorkOrderStatus.class, names = "PLANNED", mode = EnumSource.Mode.EXCLUDE)
    void onlyPlannedCanBeReleased(WorkOrderStatus status) {
        assertThatThrownBy(() -> wo(1, 1, status).release(0, T0)).isInstanceOf(IllegalTransitionException.class);
    }

    @Test
    void cancelReleasedCancelsAllQueuedUnitsAndRepublishes() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.RELEASED);
        queued(1, w);
        queued(2, w);

        assertThat(w.cancel(t(9))).as("투입 대기 목록이 바뀜").isTrue();

        assertThat(w.getUnits()).extracting(VehicleUnit::getStatus)
                .containsExactly(UnitStatus.CANCELLED, UnitStatus.CANCELLED);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.CANCELLED);
        assertThat(w.getCompletedAt()).isEqualTo(t(9));
    }

    @Test
    void cancelInProgressLeavesUnitsInLineAndFinishedUntouched() {
        WorkOrder w = wo(17, 3, WorkOrderStatus.IN_PROGRESS);
        finished(1, w, UnitStatus.GOOD);
        launched(2, w, "b");
        queued(3, w);

        w.cancel(T0);

        assertThat(w.getUnits()).extracting(VehicleUnit::getStatus)
                .containsExactly(UnitStatus.GOOD, UnitStatus.LAUNCHED, UnitStatus.CANCELLED);
    }

    @Test
    void cancelWithNothingQueuedDoesNotRepublish() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        launched(1, w, "b");

        assertThat(w.cancel(T0)).isFalse();
        assertThat(w.getUnits().get(0).getStatus()).isEqualTo(UnitStatus.LAUNCHED);
    }

    @Test
    void cancelPlannedHasNoUnits() {
        WorkOrder w = wo(17, 5, WorkOrderStatus.PLANNED);

        assertThat(w.cancel(T0)).isFalse();
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.CANCELLED);
    }

    @ParameterizedTest
    @EnumSource(value = WorkOrderStatus.class, names = {"DONE", "CANCELLED"})
    void terminalWorkOrderCannotBeCancelled(WorkOrderStatus status) {
        WorkOrder w = wo(17, 1, status);
        finished(1, w, UnitStatus.GOOD);
        assertThatThrownBy(() -> w.cancel(T0)).isInstanceOf(IllegalTransitionException.class);
    }
}
