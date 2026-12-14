package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.NEW_BOOT;
import static com.minisdf.mes.domain.Fixtures.OLD_BOOT;
import static com.minisdf.mes.domain.Fixtures.finished;
import static com.minisdf.mes.domain.Fixtures.id;
import static com.minisdf.mes.domain.Fixtures.launched;
import static com.minisdf.mes.domain.Fixtures.queued;
import static com.minisdf.mes.domain.Fixtures.t;
import static com.minisdf.mes.domain.Fixtures.view;
import static com.minisdf.mes.domain.Fixtures.withRelaunch;
import static com.minisdf.mes.domain.Fixtures.wo;
import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

/** simulator 재시작 때 재공 정리 (spec §6 상태 표 {@code simulator} online 행, 장애·재시작). */
class SimulatorOnlineTest {

    private static final Events.SimulatorOnline ONLINE = new Events.SimulatorOnline(t(100), NEW_BOOT);

    private static Map<String, VehicleUnit> byId(List<VehicleUnit> units) {
        return units.stream().collect(Collectors.toMap(VehicleUnit::unitId, Function.identity()));
    }

    @Test
    void sameBootOnlyRepublishes() {
        // gateway·MQTT 재연결: 같은 기동이므로 line 안의 차는 그대로 있다
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onSimulatorOnline(view(List.of(w), launched(1, 17, NEW_BOOT)),
                NEW_BOOT, ONLINE, Map.of());

        assertThat(o.changedUnits()).isEmpty();
        assertThat(o.newBootId()).isNull();
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void onlineWithoutBootIdOnlyRepublishesWithWarning() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onSimulatorOnline(view(List.of(w), launched(1, 17, OLD_BOOT)),
                OLD_BOOT, new Events.SimulatorOnline(t(1), null), Map.of());

        assertThat(o.changedUnits()).isEmpty();
        assertThat(o.newBootId()).isNull();
        assertThat(o.publishDispatch()).isTrue();
        assertThat(o.warning()).isNotNull();
    }

    @Test
    void firstOnlineEverRemembersBoot() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.RELEASED);
        Outcome o = ProductionRules.onSimulatorOnline(view(List.of(w), queued(1, 17)), null, ONLINE, Map.of());

        assertThat(o.newBootId()).isEqualTo(NEW_BOOT);
        assertThat(o.changedUnits()).isEmpty();
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void newBootSettlesOldWorkInProgress() {
        // 1: ingest에 GOOD 기록 있음, 2: NG 기록 있음, 3: 기록 없음(사라진 재공), 4: 아직 투입 대기
        WorkOrder w = wo(17, 4, WorkOrderStatus.IN_PROGRESS);
        ProductionView v = view(List.of(w),
                launched(1, 17, OLD_BOOT), launched(2, 17, OLD_BOOT), launched(3, 17, OLD_BOOT), queued(4, 17));
        Map<String, Events.RecordedUnit> recorded = Map.of(
                id(1), new Events.RecordedUnit(t(90), id(1), "ASSY-03", UnitStatus.GOOD),
                id(2), new Events.RecordedUnit(t(80), id(2), "PAINT-01", UnitStatus.NG));

        Outcome o = ProductionRules.onSimulatorOnline(v, OLD_BOOT, ONLINE, recorded);
        Map<String, VehicleUnit> changed = byId(o.changedUnits());

        assertThat(changed).containsOnlyKeys(id(1), id(2), id(3));
        assertThat(changed.get(id(1)).status()).isEqualTo(UnitStatus.GOOD);
        assertThat(changed.get(id(1)).completedAt()).as("ingest가 받은 시각").isEqualTo(t(90));
        assertThat(changed.get(id(2)).status()).isEqualTo(UnitStatus.NG);
        assertThat(changed.get(id(2)).completedEquipment()).isEqualTo("PAINT-01");
        VehicleUnit back = changed.get(id(3));
        assertThat(back.status()).isEqualTo(UnitStatus.QUEUED);
        assertThat(back.relaunchCount()).isEqualTo(1);
        assertThat(back.launchedAt()).isNull();
        assertThat(back.launchedBootId()).isNull();
        assertThat(o.newDefects()).containsExactly(new NewDefect(t(80), "PAINT-01", 17, id(2)));
        assertThat(o.changedWorkOrders()).isEmpty();
        assertThat(o.newBootId()).isEqualTo(NEW_BOOT);
        assertThat(o.publishDispatch()).isTrue();
    }

    @Test
    void recordedResultCanCompleteWorkOrder() {
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        ProductionView v = view(List.of(w), finished(1, 17, UnitStatus.GOOD), launched(2, 17, OLD_BOOT));

        Outcome o = ProductionRules.onSimulatorOnline(v, OLD_BOOT, ONLINE,
                Map.of(id(2), new Events.RecordedUnit(t(95), id(2), "ASSY-03", UnitStatus.GOOD)));

        assertThat(o.changedWorkOrders()).singleElement().satisfies(x -> {
            assertThat(x.status()).isEqualTo(WorkOrderStatus.DONE);
            assertThat(x.completedAt()).isEqualTo(t(95));
        });
    }

    @Test
    void workOrderCompletedAtIsLatestFinishNotLastProcessed() {
        // Codex review PR #52: 뒤에 투입한 차가 중간 설비에서 먼저 NG로 빠지면 투입 순서와 완성 순서가 다르다 (D-27)
        WorkOrder w = wo(17, 2, WorkOrderStatus.IN_PROGRESS);
        ProductionView v = view(List.of(w), launched(1, 17, OLD_BOOT), launched(2, 17, OLD_BOOT));
        Map<String, Events.RecordedUnit> recorded = Map.of(
                id(1), new Events.RecordedUnit(t(90), id(1), "ASSY-03", UnitStatus.GOOD),
                id(2), new Events.RecordedUnit(t(80), id(2), "PAINT-01", UnitStatus.NG));

        Outcome o = ProductionRules.onSimulatorOnline(v, OLD_BOOT, ONLINE, recorded);

        assertThat(o.changedWorkOrders()).singleElement().satisfies(x -> {
            assertThat(x.status()).isEqualTo(WorkOrderStatus.DONE);
            assertThat(x.completedAt()).isEqualTo(t(90));
        });
    }

    @Test
    void relaunchCountGrowsOnEveryLoss() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        VehicleUnit twice = withRelaunch(launched(1, 17, OLD_BOOT), 1);

        Outcome o = ProductionRules.onSimulatorOnline(view(List.of(w), twice), OLD_BOOT, ONLINE, Map.of());

        assertThat(o.changedUnits()).singleElement().extracting(VehicleUnit::relaunchCount).isEqualTo(2);
    }

    @Test
    void lostUnitOfCancelledWorkOrderIsNotRequeued() {
        // 취소된 작업지시의 차가 재시작으로 사라지면 다시 투입하지 않고 CANCELLED로 둔다
        WorkOrder w = wo(17, 1, WorkOrderStatus.CANCELLED);
        Outcome o = ProductionRules.onSimulatorOnline(view(List.of(w), launched(1, 17, OLD_BOOT)),
                OLD_BOOT, ONLINE, Map.of());

        assertThat(o.changedUnits()).singleElement().satisfies(u -> {
            assertThat(u.status()).isEqualTo(UnitStatus.CANCELLED);
            assertThat(u.relaunchCount()).isZero();
        });
        assertThat(o.changedWorkOrders()).isEmpty();
    }

    @Test
    void unitAlreadyLaunchedInNewBootIsLeftAlone() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onSimulatorOnline(view(List.of(w), launched(1, 17, NEW_BOOT)),
                OLD_BOOT, ONLINE, Map.of());

        assertThat(o.changedUnits()).isEmpty();
    }

    @Test
    void unitWithoutLaunchBootIsTreatedAsOldBoot() {
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        Outcome o = ProductionRules.onSimulatorOnline(view(List.of(w), launched(1, 17, null)),
                OLD_BOOT, ONLINE, Map.of());

        assertThat(o.changedUnits()).extracting(VehicleUnit::status).containsExactly(UnitStatus.QUEUED);
    }

    @Test
    void lateOldBootUnitAfterRelaunchIsCountedOnceThenDuplicate() {
        // spec §6 장애 한계: 되돌린 차의 옛 unit이 늦게 오면 그 실적으로 끝나고, 다시 투입한 차의 unit은 중복으로 무시
        WorkOrder w = wo(17, 1, WorkOrderStatus.IN_PROGRESS);
        ProductionView v = view(List.of(w), launched(1, 17, OLD_BOOT));
        Outcome back = ProductionRules.onSimulatorOnline(v, OLD_BOOT, ONLINE, Map.of());
        VehicleUnit requeued = back.changedUnits().get(0);

        Outcome late = ProductionRules.onUnitDone(view(List.of(w), requeued),
                new Events.UnitDone(t(101), id(1), "ASSY-03", UnitStatus.GOOD));
        VehicleUnit good = late.changedUnits().get(0);
        Outcome second = ProductionRules.onUnitDone(view(List.of(late.changedWorkOrders().get(0)), good),
                new Events.UnitDone(t(200), id(1), "ASSY-03", UnitStatus.GOOD));

        assertThat(good.status()).isEqualTo(UnitStatus.GOOD);
        assertThat(second.disposition()).isEqualTo(Disposition.DUPLICATE);
        assertThat(second.warning()).isNotNull();
    }
}
