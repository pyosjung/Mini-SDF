package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.NEW_BOOT;
import static com.minisdf.mes.domain.Fixtures.OLD_BOOT;
import static com.minisdf.mes.domain.Fixtures.T0;
import static com.minisdf.mes.domain.Fixtures.cancelled;
import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.id;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.t;
import static com.minisdf.mes.domain.Fixtures.wo;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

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
        VehicleUnit u = queued(1, w);
        queued(2, w);

        Outcome o = ProductionRules.onLaunch(Optional.of(u), launch(1, 3));

        assertThat(o.disposition()).isEqualTo(Disposition.APPLIED);
        assertThat(u.getStatus()).isEqualTo(UnitStatus.LAUNCHED);
        assertThat(u.getLaunchedAt()).isEqualTo(t(3));
        assertThat(u.getLaunchedBootId()).isEqualTo(NEW_BOOT);
        assertThat(w.getUnits().get(1).getStatus()).isEqualTo(UnitStatus.QUEUED);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.IN_PROGRESS);
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void laterLaunchKeepsInProgressWorkOrderUnchanged() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        launched(1, w, NEW_BOOT);
        VehicleUnit u = queued(2, w);

        ProductionRules.onLaunch(Optional.of(u), launch(2, 3));

        assertThat(u.getStatus()).isEqualTo(UnitStatus.LAUNCHED);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.IN_PROGRESS);
    }

    @Test
    void duplicateLaunchChangesNothing() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, NEW_BOOT);

        Outcome o = ProductionRules.onLaunch(Optional.of(u), launch(1, 9));

        assertThat(o.disposition()).isEqualTo(Disposition.DUPLICATE);
        assertThat(u.getLaunchedAt()).as("처음 투입 시각 그대로").isEqualTo(T0);
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void launchOfFinishedUnitIsIgnoredWithWarning() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.DONE);
        VehicleUnit u = finished(1, w, UnitStatus.GOOD);

        Outcome o = ProductionRules.onLaunch(Optional.of(u), launch(1, 9));

        assertThat(o.disposition()).isEqualTo(Disposition.FINISHED_UNIT);
        assertThat(o.warning()).contains("U000000001");
        assertThat(u.getStatus()).isEqualTo(UnitStatus.GOOD);
    }

    @Test
    void launchOfUnknownUnitIsIgnored() {
        Outcome o = ProductionRules.onLaunch(Optional.empty(), new Events.Launch(t(1), "20261214090000-7", NEW_BOOT));
        assertThat(o.disposition()).isEqualTo(Disposition.UNKNOWN_UNIT);
        assertThat(o.warning()).isNull();
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void launchCrossingCancelStillLaunchesButKeepsWorkOrderCancelled() {
        // 취소 처리 전에 simulator가 이미 투입한 차: 실제로 line 안에 있으므로 LAUNCHED로 기록한다
        WorkOrder w = wo(17, 1, WorkOrderStatus.CANCELLED);
        VehicleUnit u = cancelled(1, w);

        Outcome o = ProductionRules.onLaunch(Optional.of(u), launch(1, 2));

        assertThat(u.getStatus()).isEqualTo(UnitStatus.LAUNCHED);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.CANCELLED);
        assertThat(o.publishDispatch()).as("CANCELLED 차는 목록에 없었으므로 목록이 바뀌지 않는다").isFalse();
    }

    // ---- unit ----

    @Test
    void goodUnitFinishesAndWorkOrderStaysInProgressWhileOthersRemain() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, NEW_BOOT);
        queued(2, w);

        Outcome o = ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.GOOD, "ASSY-03", 50));

        assertThat(u.getStatus()).isEqualTo(UnitStatus.GOOD);
        assertThat(u.getCompletedAt()).isEqualTo(t(50));
        assertThat(u.getCompletedEquipment()).isEqualTo("ASSY-03");
        assertThat(u.getLaunchedAt()).as("투입 기록은 남는다").isNotNull();
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.IN_PROGRESS);
        assertThat(w.getCompletedAt()).isNull();
        assertThat(o.newDefects()).isEmpty();
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void ngUnitCreatesOneDefectAtJudgingEquipment() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, NEW_BOOT);
        queued(2, w);

        Outcome o = ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.NG, "PAINT-02", 30));

        assertThat(o.newDefects()).singleElement().satisfies(d -> {
            assertThat(d.getTs()).isEqualTo(t(30));
            assertThat(d.getEquipmentCode()).isEqualTo("PAINT-02");
            assertThat(d.getWorkOrderId()).isEqualTo(17L);
            assertThat(d.getUnitId()).isEqualTo("U000000001");
            assertThat(d.getDefectCode()).isEqualTo(Defect.UNCLASSIFIED);
        });
    }

    @Test
    void ngUnitFromUnknownEquipmentFinishesUnitWithoutDefect() {
        // 호출하는 쪽이 equipment에 없는 설비 code를 null로 비워 넘긴다 (D-28)
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, NEW_BOOT);
        queued(2, w);

        Outcome o = ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.NG, null, 30));

        assertThat(u.getStatus()).isEqualTo(UnitStatus.NG);
        assertThat(u.getCompletedEquipment()).isNull();
        assertThat(o.newDefects()).isEmpty();
    }

    @Test
    void lastUnitCompletesWorkOrder() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        finished(1, w, UnitStatus.NG);
        VehicleUnit u = launched(2, w, NEW_BOOT);

        ProductionRules.onUnitDone(Optional.of(u), done(2, UnitStatus.GOOD, "ASSY-03", 99));

        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.DONE);
        assertThat(w.getCompletedAt()).isEqualTo(t(99));
    }

    @Test
    void unitWithoutLaunchIsCountedAndCompletesWorkOrder() {
        // launch를 놓치고 unit만 온 경우: 실적으로 받고, 목록에서 빠지므로 dispatch 재발행 (Codex review PR #44)
        WorkOrder w = wo(17, 1, WorkOrderStatus.RELEASED);
        VehicleUnit u = queued(1, w);

        Outcome o = ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.GOOD, "ASSY-03", 60));

        assertThat(u.getStatus()).isEqualTo(UnitStatus.GOOD);
        assertThat(u.getLaunchedAt()).isNull();
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.DONE);
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void unitWithoutLaunchMovesReleasedToInProgress() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.RELEASED);
        VehicleUnit u = queued(1, w);
        queued(2, w);

        Outcome o = ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.NG, "BODY-01", 10));

        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.IN_PROGRESS);
        assertThat(o.newDefects()).hasSize(1);
    }

    @Test
    void duplicateUnitIsIgnoredWithoutSecondDefect() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.DONE);
        VehicleUnit u = finished(1, w, UnitStatus.NG);

        Outcome o = ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.NG, "PAINT-02", 70));

        assertThat(o.disposition()).isEqualTo(Disposition.DUPLICATE);
        assertThat(o.newDefects()).isEmpty();
        assertThat(u.getCompletedAt()).as("처음 실적 그대로").isEqualTo(T0);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.DONE);
        assertThat(o.warning()).contains("U000000001");
    }

    @Test
    void lateUnitOfCancelledWorkOrderCountsButKeepsCancelled() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.CANCELLED);
        VehicleUnit inLine = launched(1, w, NEW_BOOT);
        cancelled(2, w);

        ProductionRules.onUnitDone(Optional.of(inLine), done(1, UnitStatus.GOOD, "ASSY-03", 5));

        assertThat(inLine.getStatus()).isEqualTo(UnitStatus.GOOD);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.CANCELLED);
        assertThat(w.getCompletedAt()).as("취소 시각 그대로").isNull();
    }

    @Test
    void unitOfCancelledUnitWhoseLaunchWasMissedIsCounted() {
        // 취소와 투입이 엇갈렸고 launch도 놓쳤다: 실제로 만들어진 차이므로 실적으로 받는다
        WorkOrder w = wo(17, 1, WorkOrderStatus.CANCELLED);
        VehicleUnit u = cancelled(1, w);

        Outcome o = ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.NG, "ASSY-01", 5));

        assertThat(u.getStatus()).isEqualTo(UnitStatus.NG);
        assertThat(o.newDefects()).hasSize(1);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.CANCELLED);
        assertThat(o.publishDispatch()).isFalse();
    }

    @Test
    void unknownUnitIsIgnored() {
        Outcome o = ProductionRules.onUnitDone(Optional.empty(),
                new Events.UnitDone(t(1), "20261214090000-7", "ASSY-03", UnitStatus.GOOD));
        assertThat(o.disposition()).isEqualTo(Disposition.UNKNOWN_UNIT);
    }

    @Test
    void workOrderWithoutAllUnitsIsRejected() {
        // 작업지시 완료 판단에는 그 작업지시의 차 전부가 필요하다 (빠지면 잘못 DONE이 될 수 있다)
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, NEW_BOOT);
        assertThatThrownBy(() -> ProductionRules.onUnitDone(Optional.of(u), done(1, UnitStatus.GOOD, "ASSY-03", 1)))
                .isInstanceOf(IllegalStateException.class);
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
        VehicleUnit u = queued(1, w);

        DowntimeRules.Decision d = DowntimeRules.onStatus(Optional.empty(), Optional.empty(),
                new Events.Status(t(1), "BODY-01", EquipmentStatus.DOWN, 17L));
        ProductionRules.onLaunch(Optional.of(u), new Events.Launch(t(0), id(1), OLD_BOOT));

        assertThat(d).isEqualTo(new DowntimeRules.Open("BODY-01", t(1), 17L));
        assertThat(u.getStatus()).isEqualTo(UnitStatus.LAUNCHED);
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.IN_PROGRESS);
    }
}
