package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.NEW_BOOT;
import static com.minisdf.mes.domain.Fixtures.OLD_BOOT;
import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.id;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.t;
import static com.minisdf.mes.domain.Fixtures.view;
import static com.minisdf.mes.domain.Fixtures.withStatus;
import static com.minisdf.mes.domain.Fixtures.wo;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;

/** launch·unit event (spec §6 상태 표 launch·unit·MES에 없는 차 행, 작업지시 상태의 늦은 event). */
class LaunchAndUnitTest {

    private static Events.Launch launch(long seq, int at) {
        return new Events.Launch(t(at), id(seq), NEW_BOOT);
    }

    private static Events.UnitDone done(long seq, UnitStatus result, String equipment, int at) {
        return new Events.UnitDone(t(at), id(seq), equipment, result);
    }

    // ---- launch ----

    @Test
    void firstLaunchMovesUnitAndWorkOrderAndRepublishes() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.RELEASED);
        Outcome o = ProductionRules.onLaunch(view(List.of(w), queued(1, 17), queued(2, 17)), launch(1, 3));

        assertThat(o.disposition()).isEqualTo(Disposition.APPLIED);
        assertThat(o.changedUnits()).singleElement().satisfies(u -> {
            assertThat(u.status()).isEqualTo(UnitStatus.LAUNCHED);
            assertThat(u.launchedAt()).isEqualTo(t(3));
            assertThat(u.launchedBootId()).isEqualTo(NEW_BOOT);
        });
        assertThat(o.changedWorkOrders()).extracting(WorkOrder::status).containsExactly(WorkOrderStatus.IN_PROGRESS);
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void laterLaunchKeepsInProgressWorkOrderUnchanged() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onLaunch(view(List.of(w), launched(1, 17, NEW_BOOT), queued(2, 17)), launch(2, 3));

        assertThat(o.changedUnits()).hasSize(1);
        assertThat(o.changedWorkOrders()).isEmpty();
    }

    @Test
    void duplicateLaunchChangesNothing() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onLaunch(view(List.of(w), launched(1, 17, NEW_BOOT)), launch(1, 9));

        assertThat(o.disposition()).isEqualTo(Disposition.DUPLICATE);
        assertThat(o.changedUnits()).isEmpty();
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void launchOfFinishedUnitIsIgnoredWithWarning() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.DONE);
        Outcome o = ProductionRules.onLaunch(view(List.of(w), finished(1, 17, UnitStatus.GOOD)), launch(1, 9));

        assertThat(o.disposition()).isEqualTo(Disposition.FINISHED_UNIT);
        assertThat(o.warning()).contains("U000000001");
        assertThat(o.changedUnits()).isEmpty();
    }

    @Test
    void launchOfUnknownUnitIsIgnored() {
        Outcome o = ProductionRules.onLaunch(view(List.of()), new Events.Launch(t(1), "20261214090000-7", NEW_BOOT));

        assertThat(o.disposition()).isEqualTo(Disposition.UNKNOWN_UNIT);
        assertThat(o.warning()).isNull();
    }

    @Test
    void launchCrossingCancelStillLaunchesButKeepsWorkOrderCancelled() {
        // 취소 처리 전에 simulator가 이미 투입한 차: 실제로 line 안에 있으므로 LAUNCHED로 기록한다
        WorkOrder w = wo(17, 1, WorkOrderStatus.CANCELLED);
        VehicleUnit cancelled = withStatus(queued(1, 17), UnitStatus.CANCELLED);
        Outcome o = ProductionRules.onLaunch(view(List.of(w), cancelled), launch(1, 2));

        assertThat(o.changedUnits()).extracting(VehicleUnit::status).containsExactly(UnitStatus.LAUNCHED);
        assertThat(o.changedWorkOrders()).isEmpty();
        assertThat(o.publishDispatch()).as("CANCELLED 차는 목록에 없었으므로 목록이 바뀌지 않는다").isFalse();
    }

    // ---- unit ----

    @Test
    void goodUnitFinishesAndWorkOrderStaysInProgressWhileOthersRemain() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), launched(1, 17, NEW_BOOT), queued(2, 17)),
                done(1, UnitStatus.GOOD, "ASSY-03", 50));

        assertThat(o.changedUnits()).singleElement().satisfies(u -> {
            assertThat(u.status()).isEqualTo(UnitStatus.GOOD);
            assertThat(u.completedAt()).isEqualTo(t(50));
            assertThat(u.completedEquipment()).isEqualTo("ASSY-03");
            assertThat(u.launchedAt()).as("투입 기록은 남는다").isNotNull();
        });
        assertThat(o.changedWorkOrders()).isEmpty();
        assertThat(o.newDefects()).isEmpty();
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void ngUnitCreatesOneDefectAtJudgingEquipment() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), launched(1, 17, NEW_BOOT), queued(2, 17)),
                done(1, UnitStatus.NG, "PAINT-02", 30));

        assertThat(o.newDefects()).containsExactly(new NewDefect(t(30), "PAINT-02", 17, "U000000001"));
    }

    @Test
    void ngUnitFromUnknownEquipmentFinishesUnitWithoutDefect() {
        // 호출하는 쪽이 equipment에 없는 설비 code를 null로 비워 넘긴다 (D-28)
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), launched(1, 17, NEW_BOOT), queued(2, 17)),
                done(1, UnitStatus.NG, null, 30));

        assertThat(o.changedUnits()).singleElement().satisfies(u -> {
            assertThat(u.status()).isEqualTo(UnitStatus.NG);
            assertThat(u.completedEquipment()).isNull();
        });
        assertThat(o.newDefects()).isEmpty();
    }

    @Test
    void lastUnitCompletesWorkOrder() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onUnitDone(
                view(List.of(w), finished(1, 17, UnitStatus.NG), launched(2, 17, NEW_BOOT)),
                done(2, UnitStatus.GOOD, "ASSY-03", 99));

        assertThat(o.changedWorkOrders()).singleElement().satisfies(x -> {
            assertThat(x.status()).isEqualTo(WorkOrderStatus.DONE);
            assertThat(x.completedAt()).isEqualTo(t(99));
        });
    }

    @Test
    void unitWithoutLaunchIsCountedAndCompletesWorkOrder() {
        // launch를 놓치고 unit만 온 경우: 실적으로 받고, 목록에서 빠지므로 dispatch 재발행 (Codex review PR #44)
        WorkOrder w = wo(17, 1, WorkOrderStatus.RELEASED);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), queued(1, 17)), done(1, UnitStatus.GOOD, "ASSY-03", 60));

        assertThat(o.changedUnits()).singleElement().satisfies(u -> {
            assertThat(u.status()).isEqualTo(UnitStatus.GOOD);
            assertThat(u.launchedAt()).isNull();
        });
        assertThat(o.changedWorkOrders()).extracting(WorkOrder::status).containsExactly(WorkOrderStatus.DONE);
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void unitWithoutLaunchMovesReleasedToInProgress() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.RELEASED);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), queued(1, 17), queued(2, 17)),
                done(1, UnitStatus.NG, "BODY-01", 10));

        assertThat(o.changedWorkOrders()).extracting(WorkOrder::status).containsExactly(WorkOrderStatus.IN_PROGRESS);
        assertThat(o.newDefects()).hasSize(1);
    }

    @Test
    void duplicateUnitIsIgnoredWithoutSecondDefect() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.DONE);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), finished(1, 17, UnitStatus.NG)),
                done(1, UnitStatus.NG, "PAINT-02", 70));

        assertThat(o.disposition()).isEqualTo(Disposition.DUPLICATE);
        assertThat(o.newDefects()).isEmpty();
        assertThat(o.changedUnits()).isEmpty();
        assertThat(o.changedWorkOrders()).isEmpty();
        assertThat(o.warning()).contains("U000000001");
    }

    @Test
    void lateUnitOfCancelledWorkOrderCountsButKeepsCancelled() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.CANCELLED);
        VehicleUnit inLine = launched(1, 17, NEW_BOOT);
        VehicleUnit cancelled = withStatus(queued(2, 17), UnitStatus.CANCELLED);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), inLine, cancelled), done(1, UnitStatus.GOOD, "ASSY-03", 5));

        assertThat(o.changedUnits()).extracting(VehicleUnit::status).containsExactly(UnitStatus.GOOD);
        assertThat(o.changedWorkOrders()).isEmpty();
    }

    @Test
    void unitOfCancelledUnitWhoseLaunchWasMissedIsCounted() {
        // 취소와 투입이 엇갈렸고 launch도 놓쳤다: 실제로 만들어진 차이므로 실적으로 받는다
        WorkOrder w = wo(17, 1, WorkOrderStatus.CANCELLED);
        VehicleUnit cancelled = withStatus(queued(1, 17), UnitStatus.CANCELLED);
        Outcome o = ProductionRules.onUnitDone(view(List.of(w), cancelled), done(1, UnitStatus.NG, "ASSY-01", 5));

        assertThat(o.changedUnits()).extracting(VehicleUnit::status).containsExactly(UnitStatus.NG);
        assertThat(o.newDefects()).hasSize(1);
        assertThat(o.changedWorkOrders()).isEmpty();
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void unknownUnitIsIgnored() {
        Outcome o = ProductionRules.onUnitDone(view(List.of()),
                new Events.UnitDone(t(1), "20261214090000-7", "ASSY-03", UnitStatus.GOOD));

        assertThat(o.disposition()).isEqualTo(Disposition.UNKNOWN_UNIT);
    }

    @Test
    void viewWithoutAllUnitsOfWorkOrderIsRejected() {
        // 작업지시 완료 판단에는 그 작업지시의 차 전부가 필요하다 (빠지면 잘못 DONE이 될 수 있다)
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        assertThatThrownBy(() -> ProductionRules.onUnitDone(view(List.of(w), launched(1, 17, NEW_BOOT)),
                done(1, UnitStatus.GOOD, "ASSY-03", 1)))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void unitEventRejectsNonFinalResult() {
        assertThatThrownBy(() -> new Events.UnitDone(t(1), id(1), "ASSY-03", UnitStatus.LAUNCHED))
                .isInstanceOf(IllegalArgumentException.class);
    }

    // ---- 순서가 엇갈린 흐름 ----

    @Test
    void statusBeforeLaunchOpensDowntimeAndLaunchStillApplies() {
        // PR #47 Docker 확인에서 본 순서: 같은 차의 status(work_order_id 포함)가 launch보다 먼저 온다
        WorkOrder w = wo(17, 1, WorkOrderStatus.RELEASED);
        ProductionView v = view(List.of(w), queued(1, 17));

        DowntimeRules.Decision d = DowntimeRules.onStatus(Optional.empty(), Optional.empty(),
                new Events.Status(t(1), "BODY-01", EquipmentStatus.DOWN, 17L));
        Outcome o = ProductionRules.onLaunch(v, new Events.Launch(t(0), id(1), OLD_BOOT));

        assertThat(d).isEqualTo(new DowntimeRules.Open("BODY-01", t(1), 17L));
        assertThat(o.changedUnits()).extracting(VehicleUnit::status).containsExactly(UnitStatus.LAUNCHED);
        assertThat(o.changedWorkOrders()).extracting(WorkOrder::status).containsExactly(WorkOrderStatus.IN_PROGRESS);
    }
}
