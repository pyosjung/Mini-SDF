package com.minisdf.mes.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.clearInvocations;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

import com.minisdf.mes.DbTestSupport;
import com.minisdf.mes.domain.Disposition;
import com.minisdf.mes.domain.EquipmentStatus;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.domain.IllegalTransitionException;
import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.domain.WorkOrderStatus;
import com.minisdf.mes.store.WorkOrderRecord;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

/**
 * event·API 처리를 실제 schema(db/init)에 저장까지 확인한다 (spec §6 상태 표, 비가동, D-28).
 * 각 test는 commit까지 하므로(dispatch 표시는 commit 뒤에만) 시작할 때 table을 비운다.
 */
@SpringBootTest
class ProductionServiceTest extends DbTestSupport {

    static final Instant T0 = Instant.parse("2026-12-14T09:00:00Z");
    static final String OLD_BOOT = "20261214080000";
    static final String NEW_BOOT = "20261214090000";

    @Autowired
    ProductionService service;
    @Autowired
    DispatchQuery dispatchQuery;
    @Autowired
    JdbcClient jdbc;
    @MockitoBean
    DispatchSignal signal;

    @BeforeEach
    @AfterEach
    void clean() {
        clearMesData(jdbc);
    }

    static Instant t(int s) {
        return T0.plusSeconds(s);
    }

    long releasedOrder(int quantity) {
        long plan = service.createPlan(LocalDate.of(2026, 12, 14), "AVANTE", 100).id();
        long wo = service.createWorkOrder(plan, quantity).id();
        service.release(wo);
        clearInvocations(signal);
        return wo;
    }

    String status(String unitId) {
        return jdbc.sql("SELECT status FROM vehicle_unit WHERE unit_id = :id").param("id", unitId)
                .query(String.class).single();
    }

    String woStatus(long id) {
        return jdbc.sql("SELECT status FROM work_order WHERE id = :id").param("id", id).query(String.class).single();
    }

    long count(String sql) {
        return jdbc.sql(sql).query(Long.class).single();
    }

    // ----- 하달 -----

    @Test
    void releaseCreatesQueuedUnitsWithGlobalSequenceAndSignalsAfterCommit() {
        long plan = service.createPlan(LocalDate.of(2026, 12, 14), "AVANTE", 100).id();
        long a = service.createWorkOrder(plan, 2).id();
        long b = service.createWorkOrder(plan, 3).id();

        WorkOrderRecord ra = service.release(a);
        service.release(b);

        assertThat(ra.status()).isEqualTo(WorkOrderStatus.RELEASED);
        assertThat(ra.releasedAt()).isNotNull();
        assertThat(jdbc.sql("SELECT unit_id || ' ' || work_order_id || ' ' || status FROM vehicle_unit ORDER BY seq_no")
                .query(String.class).list())
                .containsExactly("U000000001 " + a + " QUEUED", "U000000002 " + a + " QUEUED",
                        "U000000003 " + b + " QUEUED", "U000000004 " + b + " QUEUED", "U000000005 " + b + " QUEUED");
        verify(signal, times(2)).request();
    }

    @Test
    void releasingTwiceIs409AndChangesNothing() {
        long wo = releasedOrder(2);

        assertThatThrownBy(() -> service.release(wo)).isInstanceOf(IllegalTransitionException.class);
        assertThat(count("SELECT count(*) FROM vehicle_unit")).isEqualTo(2);
        verify(signal, never()).request();
    }

    @Test
    void unknownWorkOrderOrPlanIsNotFound() {
        assertThatThrownBy(() -> service.release(999)).isInstanceOf(NotFoundException.class);
        assertThatThrownBy(() -> service.cancel(999)).isInstanceOf(NotFoundException.class);
        assertThatThrownBy(() -> service.createWorkOrder(999, 1)).isInstanceOf(NotFoundException.class);
    }

    @Test
    void concurrentReleasesGetDistinctSequenceNumbers() throws Exception {
        // line_state 행 잠금이 없으면 둘 다 같은 "마지막 seq_no"를 읽어 고유 제약에 걸린다 (D-28)
        long plan = service.createPlan(LocalDate.of(2026, 12, 14), "AVANTE", 100).id();
        List<Long> orders = new java.util.ArrayList<>();
        for (int i = 0; i < 6; i++) {
            orders.add(service.createWorkOrder(plan, 5).id());
        }
        ExecutorService pool = Executors.newFixedThreadPool(orders.size());
        CountDownLatch go = new CountDownLatch(1);
        try {
            List<Future<WorkOrderRecord>> results = new java.util.ArrayList<>();
            for (long id : orders) {
                Callable<WorkOrderRecord> task = () -> {
                    go.await();
                    return service.release(id);
                };
                results.add(pool.submit(task));
            }
            go.countDown();
            for (Future<WorkOrderRecord> f : results) {
                assertThat(f.get().status()).isEqualTo(WorkOrderStatus.RELEASED);
            }
        } finally {
            pool.shutdownNow();
        }
        assertThat(count("SELECT count(DISTINCT seq_no) FROM vehicle_unit")).isEqualTo(30);
        assertThat(count("SELECT max(seq_no) FROM vehicle_unit")).isEqualTo(30);
    }

    // ----- launch·unit -----

    @Test
    void launchThenUnitsCompleteWorkOrderWithLatestTime() {
        long wo = releasedOrder(2);

        assertThat(service.onLaunch(new Events.Launch(t(1), "U000000001", NEW_BOOT))).isEqualTo(Disposition.APPLIED);
        assertThat(status("U000000001")).isEqualTo("LAUNCHED");
        assertThat(woStatus(wo)).isEqualTo("IN_PROGRESS");
        verify(signal, times(1)).request();

        service.onLaunch(new Events.Launch(t(2), "U000000002", NEW_BOOT));
        // 뒤에 투입한 차가 먼저 NG로 빠진다
        service.onUnitDone(new Events.UnitDone(t(50), "U000000002", "PAINT-02", UnitStatus.NG));
        service.onUnitDone(new Events.UnitDone(t(40), "U000000001", "ASSY-03", UnitStatus.GOOD));

        assertThat(status("U000000001")).isEqualTo("GOOD");
        assertThat(status("U000000002")).isEqualTo("NG");
        assertThat(woStatus(wo)).isEqualTo("DONE");
        assertThat(jdbc.sql("SELECT completed_at FROM work_order WHERE id = :id").param("id", wo)
                .query(OffsetDateTime.class).single().toInstant()).isEqualTo(t(50));
        assertThat(jdbc.sql("SELECT equipment_code || ' ' || unit_id || ' ' || defect_code FROM defect")
                .query(String.class).list()).containsExactly("PAINT-02 U000000002 UNCLASSIFIED");
        // launch 두 번만 QUEUED 목록을 바꿨다 (LAUNCHED 차의 unit은 목록과 상관없다)
        verify(signal, times(2)).request();
    }

    @Test
    void duplicateUnitChangesNothing() {
        releasedOrder(1);
        service.onLaunch(new Events.Launch(t(1), "U000000001", NEW_BOOT));
        service.onUnitDone(new Events.UnitDone(t(40), "U000000001", "PAINT-02", UnitStatus.NG));

        assertThat(service.onUnitDone(new Events.UnitDone(t(41), "U000000001", "ASSY-03", UnitStatus.GOOD)))
                .isEqualTo(Disposition.DUPLICATE);
        assertThat(status("U000000001")).isEqualTo("NG");
        assertThat(count("SELECT count(*) FROM defect")).isEqualTo(1);
    }

    @Test
    void unitWithoutLaunchStillCountsAndRefreshesDispatch() {
        long wo = releasedOrder(1);

        service.onUnitDone(new Events.UnitDone(t(40), "U000000001", "ASSY-03", UnitStatus.GOOD));

        assertThat(status("U000000001")).isEqualTo("GOOD");
        assertThat(woStatus(wo)).isEqualTo("DONE");
        verify(signal).request();
    }

    @Test
    void unknownUnitIsIgnored() {
        assertThat(service.onLaunch(new Events.Launch(t(1), "20261214-7", NEW_BOOT)))
                .isEqualTo(Disposition.UNKNOWN_UNIT);
        assertThat(service.onUnitDone(new Events.UnitDone(t(1), "20261214-7", "ASSY-03", UnitStatus.GOOD)))
                .isEqualTo(Disposition.UNKNOWN_UNIT);
        verify(signal, never()).request();
    }

    @Test
    void ngFromUnknownEquipmentIsCountedWithoutDefectRow() {
        releasedOrder(1);
        service.onLaunch(new Events.Launch(t(1), "U000000001", NEW_BOOT));

        service.onUnitDone(new Events.UnitDone(t(40), "U000000001", "PAINT-99", UnitStatus.NG));

        assertThat(jdbc.sql("SELECT status || ' ' || coalesce(completed_equipment, '-') FROM vehicle_unit")
                .query(String.class).single()).isEqualTo("NG -");
        assertThat(count("SELECT count(*) FROM defect")).isZero();
    }

    // ----- 취소 -----

    @Test
    void cancelOnlyCancelsQueuedUnits() {
        long wo = releasedOrder(3);
        service.onLaunch(new Events.Launch(t(1), "U000000001", NEW_BOOT));
        clearInvocations(signal);

        WorkOrderRecord r = service.cancel(wo);

        assertThat(r.status()).isEqualTo(WorkOrderStatus.CANCELLED);
        assertThat(r.completedAt()).isNotNull();
        assertThat(jdbc.sql("SELECT status FROM vehicle_unit ORDER BY seq_no").query(String.class).list())
                .containsExactly("LAUNCHED", "CANCELLED", "CANCELLED");
        verify(signal).request();
        assertThatThrownBy(() -> service.cancel(wo)).isInstanceOf(IllegalTransitionException.class);
    }

    // ----- simulator online -----

    @Test
    void newBootRecoversMissedResultsRequeuesLostUnitsAndClosesDowntime() {
        long wo = releasedOrder(3);
        service.onSimulatorOnline(new Events.SimulatorOnline(t(0), OLD_BOOT));
        service.onLaunch(new Events.Launch(t(1), "U000000001", OLD_BOOT));
        service.onLaunch(new Events.Launch(t(2), "U000000002", OLD_BOOT));
        service.onStatus(new Events.Status(t(3), "ASSY-02", EquipmentStatus.DOWN, wo));
        // MES가 놓쳤지만 ingest는 받은 실적
        jdbc.sql("""
                INSERT INTO production_unit (ts, unit_id, work_order_id, vehicle_model, equipment_code, result)
                VALUES (:ts, 'U000000001', :wo, 'AVANTE', 'ASSY-03', 'GOOD')""")
                .param("ts", OffsetDateTime.ofInstant(t(30), ZoneOffset.UTC)).param("wo", wo).update();
        clearInvocations(signal);

        service.onSimulatorOnline(new Events.SimulatorOnline(t(100), NEW_BOOT));

        assertThat(status("U000000001")).isEqualTo("GOOD");
        assertThat(jdbc.sql("SELECT status || ' ' || relaunch_count || ' ' || coalesce(launched_boot_id, '-') "
                + "FROM vehicle_unit WHERE unit_id = 'U000000002'").query(String.class).single())
                .isEqualTo("QUEUED 1 -");
        assertThat(jdbc.sql("SELECT sim_boot_id FROM line_state").query(String.class).single()).isEqualTo(NEW_BOOT);
        assertThat(jdbc.sql("SELECT ended_at FROM downtime").query(OffsetDateTime.class).single().toInstant())
                .isEqualTo(t(100));
        assertThat(jdbc.sql("SELECT end_estimated FROM downtime").query(Boolean.class).single()).isTrue();
        verify(signal).request();

        // 되돌린 차가 목록 맨 앞, boot_id는 새 기동
        DispatchQuery.Sequence seq = dispatchQuery.current();
        assertThat(seq.bootId()).isEqualTo(NEW_BOOT);
        assertThat(seq.units()).extracting(u -> u.unitId()).containsExactly("U000000002", "U000000003");
    }

    @Test
    void sameBootOnlineChangesNothingButRefreshesDispatch() {
        releasedOrder(1);
        service.onSimulatorOnline(new Events.SimulatorOnline(t(0), OLD_BOOT));
        service.onLaunch(new Events.Launch(t(1), "U000000001", OLD_BOOT));
        clearInvocations(signal);

        service.onSimulatorOnline(new Events.SimulatorOnline(t(5), OLD_BOOT));

        assertThat(status("U000000001")).isEqualTo("LAUNCHED");
        verify(signal).request();
    }

    @Test
    void dispatchWindowLimitsList() {
        // 기본 window 20
        releasedOrder(25);
        DispatchQuery.Sequence seq = dispatchQuery.current();
        assertThat(seq.bootId()).isNull();
        assertThat(seq.units()).hasSize(20);
        assertThat(seq.units().get(0).unitId()).isEqualTo("U000000001");
        assertThat(seq.units().get(19).unitId()).isEqualTo("U000000020");
    }

    // ----- 비가동 -----

    @Test
    void downOpensOnceAndNonDownCloses() {
        service.onStatus(new Events.Status(t(10), "ASSY-02", EquipmentStatus.DOWN, 17L));
        service.onStatus(new Events.Status(t(20), "ASSY-02", EquipmentStatus.DOWN, 17L));
        service.onStatus(new Events.Status(t(30), "ASSY-02", EquipmentStatus.RUN, null));

        assertThat(jdbc.sql("""
                SELECT equipment_code || ' ' || extract(epoch FROM ended_at - started_at)::int || ' '
                    || work_order_id || ' ' || reason_code || ' ' || end_estimated FROM downtime""")
                .query(String.class).list())
                .containsExactly("ASSY-02 20 17 BREAKDOWN_UNCLASSIFIED false");
    }

    @Test
    void staleRetainedDownAfterRestartDoesNotReopen() {
        service.onSimulatorOnline(new Events.SimulatorOnline(t(0), OLD_BOOT));
        service.onStatus(new Events.Status(t(10), "ASSY-02", EquipmentStatus.DOWN, null));
        service.onSimulatorOnline(new Events.SimulatorOnline(t(100), NEW_BOOT));

        // 다시 연결해 받은 옛 기동의 retained DOWN
        service.onStatus(new Events.Status(t(10), "ASSY-02", EquipmentStatus.DOWN, null));
        assertThat(count("SELECT count(*) FROM downtime WHERE ended_at IS NULL")).isZero();

        // 새 고장은 연다
        service.onStatus(new Events.Status(t(200), "ASSY-02", EquipmentStatus.DOWN, null));
        assertThat(count("SELECT count(*) FROM downtime")).isEqualTo(2);
        assertThat(count("SELECT count(*) FROM downtime WHERE ended_at IS NULL")).isEqualTo(1);
    }

    @Test
    void statusOfUnknownEquipmentIsIgnored() {
        service.onStatus(new Events.Status(t(10), "ASSY-99", EquipmentStatus.DOWN, null));
        assertThat(count("SELECT count(*) FROM downtime")).isZero();
    }
}
