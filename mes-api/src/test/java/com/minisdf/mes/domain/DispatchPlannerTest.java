package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.withRelaunch;
import static com.minisdf.mes.domain.Fixtures.withStatus;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.ArrayList;
import java.util.List;
import java.util.stream.LongStream;
import org.junit.jupiter.api.Test;

/** dispatch 목록 순서와 window (spec §2 dispatch, §6, 기본 MES_SEQUENCE_WINDOW 20). */
class DispatchPlannerTest {

    private static final int WINDOW = 20;

    private static List<VehicleUnit> queuedRange(long from, long to) {
        return LongStream.rangeClosed(from, to).mapToObj(s -> queued(s, 1)).toList();
    }

    @Test
    void onlyQueuedUnitsInSeqNoOrder() {
        List<VehicleUnit> units = List.of(queued(3, 1), launched(1, 1, "b"), finished(2, 1, UnitStatus.GOOD),
                withStatus(queued(4, 1), UnitStatus.CANCELLED), queued(5, 1));

        assertThat(DispatchPlanner.plan(units, WINDOW)).extracting(VehicleUnit::seqNo).containsExactly(3L, 5L);
    }

    @Test
    void relaunchedUnitsComeFirstThenBySeqNo() {
        List<VehicleUnit> units = List.of(queued(10, 1), withRelaunch(queued(7, 1), 2), queued(3, 1),
                withRelaunch(queued(5, 1), 1));

        assertThat(DispatchPlanner.plan(units, WINDOW)).extracting(VehicleUnit::seqNo)
                .containsExactly(5L, 7L, 3L, 10L);
    }

    @Test
    void windowLimitsListExactlyAtBoundary() {
        assertThat(DispatchPlanner.plan(queuedRange(1, 19), WINDOW)).hasSize(19);
        assertThat(DispatchPlanner.plan(queuedRange(1, 20), WINDOW)).hasSize(20);
        assertThat(DispatchPlanner.plan(queuedRange(1, 21), WINDOW)).hasSize(20)
                .last().extracting(VehicleUnit::seqNo).isEqualTo(20L);
    }

    @Test
    void relaunchedUnitPushesLastQueuedOutOfWindow() {
        // Codex review PR #48: 상태는 QUEUED 그대로인데 window 밖으로 밀리는 경우
        List<VehicleUnit> units = new ArrayList<>(queuedRange(30, 49));
        units.add(withRelaunch(queued(29, 1), 1));

        List<VehicleUnit> plan = DispatchPlanner.plan(units, WINDOW);

        assertThat(plan.get(0).seqNo()).isEqualTo(29L);
        assertThat(plan).extracting(VehicleUnit::seqNo).doesNotContain(49L);
    }

    @Test
    void emptyWhenNothingQueued() {
        assertThat(DispatchPlanner.plan(List.of(launched(1, 1, "b")), WINDOW)).isEmpty();
    }

    @Test
    void windowMustBePositive() {
        assertThat(DispatchPlanner.plan(queuedRange(1, 3), 1)).hasSize(1);
        assertThatThrownBy(() -> DispatchPlanner.plan(queuedRange(1, 3), 0))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
