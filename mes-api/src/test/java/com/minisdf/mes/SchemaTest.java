package com.minisdf.mes;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.jdbc.JdbcTest;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.simple.JdbcClient;

/**
 * MES table(docs/spec.md §4)의 제약과 기본 data를 실제 schema(db/init)로 확인한다.
 * 각 test는 transaction 안에서 돌고 끝나면 되돌린다. 제약 위반은 transaction을 깨므로 test의 마지막 문장에서만 일으킨다.
 */
@JdbcTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
class SchemaTest extends DbTestSupport {

    @Autowired
    JdbcClient jdbc;

    // ----- 기본 data (seed) -----

    @Test
    void lineStateHasLine1WithoutBootId() {
        Map<String, Object> row = jdbc.sql("SELECT line_code, sim_boot_id FROM line_state").query().singleRow();
        assertThat(row).containsEntry("line_code", "line1");
        assertThat(row.get("sim_boot_id")).isNull();
    }

    @Test
    void shiftsAreDay06To15AndNight15To24InSeoul() {
        List<String> rows = jdbc.sql("""
                SELECT code || ' ' || start_local::text || '-' || end_local::text || ' ' || tz
                FROM shift ORDER BY start_local""").query(String.class).list();
        assertThat(rows).containsExactly(
                "DAY 06:00:00-15:00:00 Asia/Seoul",
                "NIGHT 15:00:00-24:00:00 Asia/Seoul");
    }

    @Test
    void eachShiftHasOneHourOfBreak() {
        List<String> rows = jdbc.sql("""
                SELECT shift_code || ' ' || sum(end_local - start_local)::text
                FROM shift_break WHERE reason_code = 'BREAK'
                GROUP BY shift_code ORDER BY shift_code""").query(String.class).list();
        assertThat(rows).containsExactly("DAY 01:00:00", "NIGHT 01:00:00");
    }

    @Test
    void lossReasonsCoverAllSevenCategories() {
        List<String> categories = jdbc.sql("SELECT DISTINCT category FROM loss_reason ORDER BY category")
                .query(String.class).list();
        assertThat(categories).containsExactly(
                "BREAKDOWN", "DEFECT", "PLANNED", "SETUP", "SPEED", "STARTUP", "WAIT");
    }

    @Test
    void waitReasonsMatchTelemetryIdleReasons() {
        List<String> codes = jdbc.sql("SELECT code FROM loss_reason WHERE category = 'WAIT' ORDER BY code")
                .query(String.class).list();
        assertThat(codes).containsExactly("BLOCKED", "NO_ORDER", "STARVED");
    }

    @Test
    void lossReasonRejectsUnknownCategory() {
        assertThatThrownBy(() -> jdbc.sql("INSERT INTO loss_reason VALUES ('X', 'x', 'OTHER')").update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    // ----- 작업지시 -----

    @Test
    void workOrderStartsPlannedWithCreatedAt() {
        long wo = workOrder(3);
        Map<String, Object> row = jdbc.sql("SELECT status, created_at FROM work_order WHERE id = ?")
                .param(wo).query().singleRow();
        assertThat(row).containsEntry("status", "PLANNED");
        assertThat(row.get("created_at")).isNotNull();
    }

    @Test
    void workOrderAcceptsCancelled() {
        long wo = workOrder(1);
        int n = jdbc.sql("UPDATE work_order SET status = 'CANCELLED' WHERE id = ?").param(wo).update();
        assertThat(n).isEqualTo(1);
    }

    @Test
    void workOrderRejectsUnknownStatus() {
        long wo = workOrder(1);
        assertThatThrownBy(() -> jdbc.sql("UPDATE work_order SET status = 'PAUSED' WHERE id = ?").param(wo).update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void workOrderHasNoProcessCode() {
        // 작업지시는 line 단위다 (D-14). process_code column이 빠졌는지 본다
        Integer n = jdbc.sql("""
                SELECT count(*) FROM information_schema.columns
                WHERE table_name = 'work_order' AND column_name = 'process_code'""")
                .query(Integer.class).single();
        assertThat(n).isZero();
    }

    @Test
    void workOrderQuantityMustBePositive() {
        long plan = plan();
        assertThatThrownBy(() -> jdbc.sql("INSERT INTO work_order (plan_id, quantity) VALUES (?, 0)")
                .param(plan).update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    // ----- 차 1대 (vehicle_unit) -----

    @Test
    void vehicleUnitStartsQueuedWithZeroRelaunch() {
        long wo = workOrder(1);
        unit("U000000001", 1, wo);
        Map<String, Object> row = jdbc.sql("SELECT status, relaunch_count FROM vehicle_unit WHERE unit_id = 'U000000001'")
                .query().singleRow();
        assertThat(row).containsEntry("status", "QUEUED").containsEntry("relaunch_count", 0);
    }

    @Test
    void vehicleUnitAcceptsAllFiveStatuses() {
        long wo = workOrder(5);
        String[] statuses = {"QUEUED", "LAUNCHED", "GOOD", "NG", "CANCELLED"};
        for (int i = 0; i < statuses.length; i++) {
            jdbc.sql("INSERT INTO vehicle_unit (unit_id, seq_no, work_order_id, vehicle_model, status) VALUES (?, ?, ?, 'AVANTE', ?)")
                    .params("U00000001" + i, 10 + i, wo, statuses[i]).update();
        }
        Integer n = jdbc.sql("SELECT count(*) FROM vehicle_unit").query(Integer.class).single();
        assertThat(n).isEqualTo(5);
    }

    @Test
    void vehicleUnitRejectsUnknownStatus() {
        long wo = workOrder(1);
        assertThatThrownBy(() -> jdbc.sql("INSERT INTO vehicle_unit (unit_id, seq_no, work_order_id, vehicle_model, status) VALUES ('U000000001', 1, ?, 'AVANTE', 'SCRAPPED')")
                .param(wo).update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void vehicleUnitSeqNoIsUnique() {
        long wo = workOrder(2);
        unit("U000000001", 1, wo);
        assertThatThrownBy(() -> unit("U000000002", 1, wo))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void vehicleUnitRelaunchCountCannotBeNegative() {
        long wo = workOrder(1);
        unit("U000000001", 1, wo);
        assertThatThrownBy(() -> jdbc.sql("UPDATE vehicle_unit SET relaunch_count = -1").update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void vehicleUnitRequiresExistingWorkOrder() {
        assertThatThrownBy(() -> unit("U000000001", 1, 999_999L))
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    // ----- 불량 -----

    @Test
    void defectCodeDefaultsToUnclassified() {
        long wo = workOrder(1);
        unit("U000000001", 1, wo);
        jdbc.sql("INSERT INTO defect (equipment_code, work_order_id, unit_id) VALUES ('ASSY-02', ?, 'U000000001')")
                .param(wo).update();
        String code = jdbc.sql("SELECT defect_code FROM defect").query(String.class).single();
        assertThat(code).isEqualTo("UNCLASSIFIED");
    }

    @Test
    void defectIsOneRowPerUnit() {
        long wo = workOrder(1);
        unit("U000000001", 1, wo);
        String insert = "INSERT INTO defect (equipment_code, work_order_id, unit_id) VALUES ('ASSY-02', ?, 'U000000001')";
        jdbc.sql(insert).param(wo).update();
        assertThatThrownBy(() -> jdbc.sql(insert).param(wo).update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    // ----- 비가동 -----

    @Test
    void downtimeDefaultsToUnclassifiedBreakdownNotEstimated() {
        jdbc.sql("INSERT INTO downtime (equipment_code, started_at) VALUES ('ASSY-02', now())").update();
        Map<String, Object> row = jdbc.sql("""
                SELECT d.reason_code, r.category, d.end_estimated
                FROM downtime d JOIN loss_reason r ON r.code = d.reason_code""").query().singleRow();
        assertThat(row)
                .containsEntry("reason_code", "BREAKDOWN_UNCLASSIFIED")
                .containsEntry("category", "BREAKDOWN")
                .containsEntry("end_estimated", false);
    }

    @Test
    void downtimeAllowsOnlyOneOpenIntervalPerEquipment() {
        jdbc.sql("INSERT INTO downtime (equipment_code, started_at) VALUES ('ASSY-02', now())").update();
        assertThatThrownBy(() -> jdbc.sql("INSERT INTO downtime (equipment_code, started_at) VALUES ('ASSY-02', now())").update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    @Test
    void downtimeAllowsNewIntervalAfterClosingAndOnOtherEquipment() {
        jdbc.sql("INSERT INTO downtime (equipment_code, started_at, ended_at) VALUES ('ASSY-02', now() - interval '1 hour', now() - interval '50 minutes')").update();
        jdbc.sql("INSERT INTO downtime (equipment_code, started_at) VALUES ('ASSY-02', now())").update();
        jdbc.sql("INSERT INTO downtime (equipment_code, started_at) VALUES ('BODY-01', now())").update();
        Integer open = jdbc.sql("SELECT count(*) FROM downtime WHERE ended_at IS NULL").query(Integer.class).single();
        assertThat(open).isEqualTo(2);
    }

    @Test
    void downtimeAcceptsEndBeforeStart() {
        // MQTT로 받은 시각이 어긋나도 message 처리가 영원히 실패하지 않도록 시각 순서 검사를 두지 않는다 (schema 주석)
        int n = jdbc.sql("INSERT INTO downtime (equipment_code, started_at, ended_at) VALUES ('ASSY-02', now(), now() - interval '1 second')").update();
        assertThat(n).isEqualTo(1);
    }

    @Test
    void downtimeAcceptsWorkOrderIdOutsideMes() {
        // work_order_id는 FK가 없다 (telemetry와 같은 이유)
        int n = jdbc.sql("INSERT INTO downtime (equipment_code, started_at, work_order_id) VALUES ('ASSY-02', now(), 999999)").update();
        assertThat(n).isEqualTo(1);
    }

    @Test
    void downtimeRejectsUnknownReasonCode() {
        assertThatThrownBy(() -> jdbc.sql("INSERT INTO downtime (equipment_code, started_at, reason_code) VALUES ('ASSY-02', now(), 'NOPE')").update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    // ----- 계획 정지 -----

    @Test
    void plannedStopMayCoverWholeLine() {
        int n = jdbc.sql("INSERT INTO planned_stop (equipment_code, started_at, ended_at, reason_code) VALUES (NULL, now(), now() + interval '1 hour', 'PM')").update();
        assertThat(n).isEqualTo(1);
    }

    @Test
    void plannedStopMustEndAfterStart() {
        assertThatThrownBy(() -> jdbc.sql("INSERT INTO planned_stop (started_at, ended_at, reason_code) VALUES (now(), now(), 'PM')").update())
                .isInstanceOf(DataIntegrityViolationException.class);
    }

    // ----- helpers -----

    private long plan() {
        return jdbc.sql("INSERT INTO production_plan (plan_date, vehicle_model, quantity) VALUES (current_date, 'AVANTE', 10) RETURNING id")
                .query(Long.class).single();
    }

    private long workOrder(int quantity) {
        return jdbc.sql("INSERT INTO work_order (plan_id, quantity) VALUES (?, ?) RETURNING id")
                .params(plan(), quantity).query(Long.class).single();
    }

    private void unit(String unitId, long seqNo, long workOrderId) {
        jdbc.sql("INSERT INTO vehicle_unit (unit_id, seq_no, work_order_id, vehicle_model) VALUES (?, ?, ?, 'AVANTE')")
                .params(unitId, seqNo, workOrderId).update();
    }
}
