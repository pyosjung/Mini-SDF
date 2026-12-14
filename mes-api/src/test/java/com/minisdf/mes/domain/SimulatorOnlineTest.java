package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.NEW_BOOT;
import static com.minisdf.mes.domain.Fixtures.OLD_BOOT;
import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.id;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.t;
import static com.minisdf.mes.domain.Fixtures.unit;
import static com.minisdf.mes.domain.Fixtures.wo;
import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.junit.jupiter.api.Test;

/** simulator 재시작 때 재공 정리 (spec §6 상태 표 {@code simulator} online 행, 장애·재시작). */
class SimulatorOnlineTest {

    private static final Events.SimulatorOnline ONLINE = new Events.SimulatorOnline(t(100), NEW_BOOT);

    @Test
    void sameBootOnlyRepublishes() {
        // gateway·MQTT 재연결: 같은 기동이므로 line 안의 차는 그대로 있다
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, NEW_BOOT);

        Outcome o = ProductionRules.onSimulatorOnline(List.of(u), NEW_BOOT, ONLINE, Map.of());

        assertThat(u.getStatus()).isEqualTo(UnitStatus.LAUNCHED);
        assertThat(o.newBootId()).isNull();
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void onlineWithoutBootIdOnlyRepublishesWithWarning() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, OLD_BOOT);

        Outcome o = ProductionRules.onSimulatorOnline(List.of(u), OLD_BOOT, new Events.SimulatorOnline(t(1), null),
                Map.of());

        assertThat(u.getStatus()).isEqualTo(UnitStatus.LAUNCHED);
        assertThat(o.newBootId()).isNull();
        assertThat(o.publishDispatch()).isTrue();
        assertThat(o.warning()).isNotNull();
    }

    @Test
    void firstOnlineEverRemembersBoot() {
        Outcome o = ProductionRules.onSimulatorOnline(List.of(), null, ONLINE, Map.of());

        assertThat(o.newBootId()).isEqualTo(NEW_BOOT);
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void newBootSettlesOldWorkInProgress() {
        // 1: ingest에 GOOD 기록 있음, 2: NG 기록 있음, 3: 기록 없음(사라진 재공), 4: 아직 투입 대기
        WorkOrder w = wo(17, 4, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u1 = launched(1, w, OLD_BOOT);
        VehicleUnit u2 = launched(2, w, OLD_BOOT);
        VehicleUnit u3 = launched(3, w, OLD_BOOT);
        VehicleUnit u4 = queued(4, w);
        Map<String, Events.RecordedUnit> recorded = Map.of(
                id(1), new Events.RecordedUnit(t(90), id(1), "ASSY-03", UnitStatus.GOOD),
                id(2), new Events.RecordedUnit(t(80), id(2), "PAINT-01", UnitStatus.NG));

        Outcome o = ProductionRules.onSimulatorOnline(List.of(u3, u1, u2), OLD_BOOT, ONLINE, recorded);

        assertThat(u1.getStatus()).isEqualTo(UnitStatus.GOOD);
        assertThat(u1.getCompletedAt()).as("ingest가 받은 시각").isEqualTo(t(90));
        assertThat(u2.getStatus()).isEqualTo(UnitStatus.NG);
        assertThat(u2.getCompletedEquipment()).isEqualTo("PAINT-01");
        assertThat(u3.getStatus()).isEqualTo(UnitStatus.QUEUED);
        assertThat(u3.getRelaunchCount()).isEqualTo(1);
        assertThat(u3.getLaunchedAt()).isNull();
        assertThat(u3.getLaunchedBootId()).isNull();
        assertThat(u4.getStatus()).isEqualTo(UnitStatus.QUEUED);
        assertThat(u4.getRelaunchCount()).isZero();
        assertThat(o.newDefects()).singleElement().satisfies(d -> {
            assertThat(d.getUnitId()).isEqualTo(id(2));
            assertThat(d.getEquipmentCode()).isEqualTo("PAINT-01");
            assertThat(d.getTs()).isEqualTo(t(80));
        });
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.IN_PROGRESS);
        assertThat(o.newBootId()).isEqualTo(NEW_BOOT);
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void recordedResultCanCompleteWorkOrder() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        finished(1, w, UnitStatus.GOOD);
        VehicleUnit u = launched(2, w, OLD_BOOT);

        ProductionRules.onSimulatorOnline(List.of(u), OLD_BOOT, ONLINE,
                Map.of(id(2), new Events.RecordedUnit(t(95), id(2), "ASSY-03", UnitStatus.GOOD)));

        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.DONE);
        assertThat(w.getCompletedAt()).isEqualTo(t(95));
    }

    @Test
    void workOrderCompletedAtIsLatestFinishNotLastProcessed() {
        // Codex review PR #52: 뒤에 투입한 차가 중간 설비에서 먼저 NG로 빠지면 투입 순서와 완성 순서가 다르다 (D-27)
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u1 = launched(1, w, OLD_BOOT);
        VehicleUnit u2 = launched(2, w, OLD_BOOT);
        Map<String, Events.RecordedUnit> recorded = Map.of(
                id(1), new Events.RecordedUnit(t(90), id(1), "ASSY-03", UnitStatus.GOOD),
                id(2), new Events.RecordedUnit(t(80), id(2), "PAINT-01", UnitStatus.NG));

        ProductionRules.onSimulatorOnline(List.of(u1, u2), OLD_BOOT, ONLINE, recorded);

        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.DONE);
        assertThat(w.getCompletedAt()).isEqualTo(t(90));
    }

    @Test
    void relaunchCountGrowsOnEveryLoss() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit twice = unit(1, w, UnitStatus.LAUNCHED, OLD_BOOT, 1);

        ProductionRules.onSimulatorOnline(List.of(twice), OLD_BOOT, ONLINE, Map.of());

        assertThat(twice.getRelaunchCount()).isEqualTo(2);
    }

    @Test
    void lostUnitOfCancelledWorkOrderIsNotRequeued() {
        // 취소된 작업지시의 차가 재시작으로 사라지면 다시 투입하지 않고 CANCELLED로 둔다 (D-27)
        WorkOrder w = wo(17, 1, WorkOrderStatus.CANCELLED);
        VehicleUnit u = launched(1, w, OLD_BOOT);

        ProductionRules.onSimulatorOnline(List.of(u), OLD_BOOT, ONLINE, Map.of());

        assertThat(u.getStatus()).isEqualTo(UnitStatus.CANCELLED);
        assertThat(u.getRelaunchCount()).isZero();
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.CANCELLED);
    }

    @Test
    void unitAlreadyLaunchedInNewBootIsLeftAlone() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, NEW_BOOT);

        ProductionRules.onSimulatorOnline(List.of(u), OLD_BOOT, ONLINE, Map.of());

        assertThat(u.getStatus()).isEqualTo(UnitStatus.LAUNCHED);
        assertThat(u.getRelaunchCount()).isZero();
    }

    @Test
    void unitWithoutLaunchBootIsTreatedAsOldBoot() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, null);

        ProductionRules.onSimulatorOnline(List.of(u), OLD_BOOT, ONLINE, Map.of());

        assertThat(u.getStatus()).isEqualTo(UnitStatus.QUEUED);
    }

    @Test
    void lateOldBootUnitAfterRelaunchIsCountedOnceThenDuplicate() {
        // spec §6 장애 한계: 되돌린 차의 옛 unit이 늦게 오면 그 실적으로 끝나고, 다시 투입한 차의 unit은 중복으로 무시
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit u = launched(1, w, OLD_BOOT);

        ProductionRules.onSimulatorOnline(List.of(u), OLD_BOOT, ONLINE, Map.of());
        assertThat(u.getStatus()).isEqualTo(UnitStatus.QUEUED);
        ProductionRules.onUnitDone(Optional.of(u), new Events.UnitDone(t(101), id(1), "ASSY-03", UnitStatus.GOOD));
        Outcome second = ProductionRules.onUnitDone(Optional.of(u),
                new Events.UnitDone(t(200), id(1), "ASSY-03", UnitStatus.GOOD));

        assertThat(u.getStatus()).isEqualTo(UnitStatus.GOOD);
        assertThat(u.getCompletedAt()).isEqualTo(t(101));
        assertThat(w.getStatus()).isEqualTo(WorkOrderStatus.DONE);
        assertThat(second.disposition()).isEqualTo(Disposition.DUPLICATE);
        assertThat(second.warning()).isNotNull();
    }
}
