package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.cancelled;
import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.unit;
import static com.minisdf.mes.domain.Fixtures.wo;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.ArrayList;
import java.util.List;
import java.util.stream.LongStream;
import org.junit.jupiter.api.Test;

/** dispatch 목록 순서와 window (spec §2 dispatch, §6, 기본 MES_SEQUENCE_WINDOW 20). */
class DispatchPlannerTest {

    private static final int WINDOW = 20;
    private final WorkOrder w = wo(1, 100, WorkOrderStatus.IN_PROGRESS);

    private List<VehicleUnit> queuedRange(long from, long to) {
        return LongStream.rangeClosed(from, to).mapToObj(s -> queued(s, w)).toList();
    }

    private VehicleUnit relaunched(long seq, int count) {
        return unit(seq, w, UnitStatus.QUEUED, null, count);
    }

    @Test
    void onlyQueuedUnitsInSeqNoOrder() {
        List<VehicleUnit> units = List.of(queued(3, w), launched(1, w, "b"), finished(2, w, UnitStatus.GOOD),
                cancelled(4, w), queued(5, w));
        assertThat(DispatchPlanner.plan(units, WINDOW)).extracting(VehicleUnit::getSeqNo).containsExactly(3L, 5L);
    }

    @Test
    void relaunchedUnitsComeFirstThenBySeqNo() {
        List<VehicleUnit> units = List.of(queued(10, w), relaunched(7, 2), queued(3, w), relaunched(5, 1));
        assertThat(DispatchPlanner.plan(units, WINDOW)).extracting(VehicleUnit::getSeqNo)
                .containsExactly(5L, 7L, 3L, 10L);
    }

    @Test
    void windowLimitsListExactlyAtBoundary() {
        assertThat(DispatchPlanner.plan(queuedRange(1, 19), WINDOW)).hasSize(19);
        assertThat(DispatchPlanner.plan(queuedRange(1, 20), WINDOW)).hasSize(20);
        assertThat(DispatchPlanner.plan(queuedRange(1, 21), WINDOW)).hasSize(20)
                .last().extracting(VehicleUnit::getSeqNo).isEqualTo(20L);
    }

    @Test
    void relaunchedUnitPushesLastQueuedOutOfWindow() {
        // Codex review PR #48: 상태는 QUEUED 그대로인데 window 밖으로 밀리는 경우
        List<VehicleUnit> units = new ArrayList<>(queuedRange(30, 49));
        units.add(relaunched(29, 1));
        List<VehicleUnit> plan = DispatchPlanner.plan(units, WINDOW);
        assertThat(plan.get(0).getSeqNo()).isEqualTo(29L);
        assertThat(plan).extracting(VehicleUnit::getSeqNo).doesNotContain(49L);
    }

    @Test
    void emptyWhenNothingQueued() {
        assertThat(DispatchPlanner.plan(List.of(launched(1, w, "b")), WINDOW)).isEmpty();
    }

    @Test
    void windowMustBePositive() {
        assertThat(DispatchPlanner.plan(queuedRange(1, 3), 1)).hasSize(1);
        assertThatThrownBy(() -> DispatchPlanner.plan(queuedRange(1, 3), 0))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
