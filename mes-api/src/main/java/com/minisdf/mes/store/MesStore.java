package com.minisdf.mes.store;

import com.minisdf.mes.domain.DowntimeRules;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.domain.NewDefect;
import com.minisdf.mes.domain.ProductionView;
import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.domain.VehicleUnit;
import com.minisdf.mes.domain.WorkOrder;
import com.minisdf.mes.domain.WorkOrderStatus;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/**
 * MES table 읽기·쓰기 (spec §4). SQL만 두고 상태 계산은 {@code domain} package가 한다.
 * transaction은 호출하는 service가 연다.
 */
@Repository
public class MesStore {

    private static final String LINE = "line1";

    private final JdbcClient jdbc;

    public MesStore(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    // ----- line_state -----

    /**
     * 차·작업지시를 바꾸는 transaction의 첫 문장. {@code line_state}의 {@code line1} 행을 잠가
     * API 요청과 MQTT 처리가 한 번에 하나씩 돌게 한다 (spec §6 MQTT 연결, D-28). commit·rollback 때 풀린다.
     */
    public void lockLine() {
        jdbc.sql("SELECT line_code FROM line_state WHERE line_code = :line FOR UPDATE")
                .param("line", LINE).query(String.class).single();
    }

    /** mes-api가 마지막으로 처리한 simulator 기동 (없으면 null). */
    public String simBootId() {
        return jdbc.sql("SELECT sim_boot_id FROM line_state WHERE line_code = :line")
                .param("line", LINE).query((rs, i) -> rs.getString(1)).list().get(0);
    }

    public void setSimBootId(String bootId, Instant now) {
        jdbc.sql("UPDATE line_state SET sim_boot_id = :boot, updated_at = :now WHERE line_code = :line")
                .param("boot", bootId).param("now", odt(now)).param("line", LINE).update();
    }

    // ----- 차·작업지시 view -----

    /** 차 하나와 그 작업지시, 그 작업지시의 차 전부. MES에 없는 차면 빈 view. */
    public ProductionView viewOfUnit(String unitId) {
        List<Long> wo = jdbc.sql("SELECT work_order_id FROM vehicle_unit WHERE unit_id = :id")
                .param("id", unitId).query(Long.class).list();
        return viewOfWorkOrders(wo);
    }

    /** 작업지시들과 그 차 전부. */
    public ProductionView viewOfWorkOrders(Collection<Long> workOrderIds) {
        if (workOrderIds.isEmpty()) {
            return new ProductionView(List.of(), List.of());
        }
        List<VehicleUnit> units = jdbc.sql("SELECT * FROM vehicle_unit WHERE work_order_id IN (:ids)")
                .param("ids", workOrderIds).query(MesStore::unit).list();
        List<WorkOrder> wos = jdbc.sql("SELECT * FROM work_order WHERE id IN (:ids)")
                .param("ids", workOrderIds).query(MesStore::workOrder).list();
        return new ProductionView(units, wos);
    }

    /** {@code LAUNCHED}인 차가 있는 작업지시들과 그 차 전부 (simulator online 처리용). */
    public ProductionView launchedView() {
        List<Long> wo = jdbc.sql("SELECT DISTINCT work_order_id FROM vehicle_unit WHERE status = 'LAUNCHED'")
                .query(Long.class).list();
        return viewOfWorkOrders(wo);
    }

    /** {@code LAUNCHED}인 차의 {@code unit_id}. */
    public List<String> launchedUnitIds() {
        return jdbc.sql("SELECT unit_id FROM vehicle_unit WHERE status = 'LAUNCHED'").query(String.class).list();
    }

    /** ingest가 저장한 실적 중 주어진 차의 것 ({@code unit_id} → 행). */
    public Map<String, Events.RecordedUnit> recordedUnits(Collection<String> unitIds) {
        Map<String, Events.RecordedUnit> out = new HashMap<>();
        if (unitIds.isEmpty()) {
            return out;
        }
        jdbc.sql("SELECT ts, unit_id, equipment_code, result FROM production_unit WHERE unit_id IN (:ids)")
                .param("ids", unitIds)
                .query((rs, i) -> new Events.RecordedUnit(instant(rs, "ts"), rs.getString("unit_id"),
                        rs.getString("equipment_code"), UnitStatus.valueOf(rs.getString("result"))))
                .list().forEach(r -> out.put(r.unitId(), r));
        return out;
    }

    public Optional<WorkOrder> workOrder(long id) {
        return jdbc.sql("SELECT * FROM work_order WHERE id = :id").param("id", id)
                .query(MesStore::workOrder).optional();
    }

    /** 모든 {@code QUEUED} 차 (dispatch 목록 계산용. 순서는 {@code DispatchPlanner}가 정한다). */
    public List<VehicleUnit> queuedUnits() {
        return jdbc.sql("SELECT * FROM vehicle_unit WHERE status = 'QUEUED'").query(MesStore::unit).list();
    }

    /** 지금까지 만든 가장 큰 {@code seq_no} (없으면 0). */
    public long lastSeqNo() {
        return jdbc.sql("SELECT coalesce(max(seq_no), 0) FROM vehicle_unit").query(Long.class).single();
    }

    // ----- 차·작업지시 쓰기 -----

    public void insertUnits(List<VehicleUnit> units) {
        for (VehicleUnit u : units) {
            jdbc.sql("""
                    INSERT INTO vehicle_unit (unit_id, seq_no, work_order_id, vehicle_model, status, relaunch_count)
                    VALUES (:id, :seq, :wo, :model, :status, :relaunch)""")
                    .param("id", u.unitId()).param("seq", u.seqNo()).param("wo", u.workOrderId())
                    .param("model", u.vehicleModel()).param("status", u.status().name())
                    .param("relaunch", u.relaunchCount()).update();
        }
    }

    public void updateUnits(List<VehicleUnit> units) {
        for (VehicleUnit u : units) {
            jdbc.sql("""
                    UPDATE vehicle_unit SET status = :status, launched_at = :launchedAt,
                        launched_boot_id = :boot, completed_at = :completedAt,
                        completed_equipment = :equipment, relaunch_count = :relaunch
                    WHERE unit_id = :id""")
                    .param("status", u.status().name()).param("launchedAt", odt(u.launchedAt()))
                    .param("boot", u.launchedBootId()).param("completedAt", odt(u.completedAt()))
                    .param("equipment", u.completedEquipment()).param("relaunch", u.relaunchCount())
                    .param("id", u.unitId()).update();
        }
    }

    public void updateWorkOrders(List<WorkOrder> wos) {
        for (WorkOrder w : wos) {
            jdbc.sql("""
                    UPDATE work_order SET status = :status, released_at = :releasedAt, completed_at = :completedAt
                    WHERE id = :id""")
                    .param("status", w.status().name()).param("releasedAt", odt(w.releasedAt()))
                    .param("completedAt", odt(w.completedAt())).param("id", w.id()).update();
        }
    }

    /** NG 차 1대 = 1행. 같은 차가 다시 오면 무시한다 ({@code unit_id} 고유). */
    public void insertDefects(List<NewDefect> defects) {
        for (NewDefect d : defects) {
            jdbc.sql("""
                    INSERT INTO defect (ts, equipment_code, work_order_id, unit_id)
                    VALUES (:ts, :equipment, :wo, :id) ON CONFLICT (unit_id) DO NOTHING""")
                    .param("ts", odt(d.ts())).param("equipment", d.equipment())
                    .param("wo", d.workOrderId()).param("id", d.unitId()).update();
        }
    }

    // ----- 설비·비가동 -----

    public boolean equipmentExists(String code) {
        return jdbc.sql("SELECT EXISTS (SELECT 1 FROM equipment WHERE code = :code)")
                .param("code", code).query(Boolean.class).single();
    }

    public Optional<DowntimeRules.OpenDowntime> openDowntime(String equipment) {
        return jdbc.sql("SELECT id, equipment_code, started_at FROM downtime WHERE equipment_code = :eq AND ended_at IS NULL")
                .param("eq", equipment).query(MesStore::openDowntime).optional();
    }

    public List<DowntimeRules.OpenDowntime> allOpenDowntime() {
        return jdbc.sql("SELECT id, equipment_code, started_at FROM downtime WHERE ended_at IS NULL ORDER BY id")
                .query(MesStore::openDowntime).list();
    }

    /** 그 설비의 닫힌 구간 중 가장 늦은 끝 (오래된 DOWN 판단, D-28). */
    public Optional<Instant> lastClosedDowntimeEnd(String equipment) {
        return jdbc.sql("SELECT max(ended_at) FROM downtime WHERE equipment_code = :eq")
                .param("eq", equipment).query((rs, i) -> instant(rs, 1)).list().stream()
                .filter(Objects::nonNull).findFirst();
    }

    public void openDowntime(DowntimeRules.Open o) {
        jdbc.sql("INSERT INTO downtime (equipment_code, started_at, work_order_id) VALUES (:eq, :ts, :wo)")
                .param("eq", o.equipment()).param("ts", odt(o.startedAt())).param("wo", o.workOrderId()).update();
    }

    public void closeDowntime(DowntimeRules.Close c) {
        jdbc.sql("UPDATE downtime SET ended_at = :ts, end_estimated = :estimated WHERE id = :id AND ended_at IS NULL")
                .param("ts", odt(c.endedAt())).param("estimated", c.estimated()).param("id", c.id()).update();
    }

    // ----- 계획·작업지시 (API) -----

    public PlanRecord insertPlan(LocalDate planDate, String vehicleModel, int quantity) {
        return jdbc.sql("""
                INSERT INTO production_plan (plan_date, vehicle_model, quantity) VALUES (:date, :model, :qty)
                RETURNING *""")
                .param("date", planDate).param("model", vehicleModel).param("qty", quantity)
                .query((rs, i) -> new PlanRecord(rs.getLong("id"), rs.getObject("plan_date", LocalDate.class),
                        rs.getString("vehicle_model"), rs.getInt("quantity"), instant(rs, "created_at")))
                .single();
    }

    public boolean planExists(long id) {
        return jdbc.sql("SELECT EXISTS (SELECT 1 FROM production_plan WHERE id = :id)")
                .param("id", id).query(Boolean.class).single();
    }

    public long insertWorkOrder(long planId, int quantity) {
        return jdbc.sql("INSERT INTO work_order (plan_id, quantity) VALUES (:plan, :qty) RETURNING id")
                .param("plan", planId).param("qty", quantity).query(Long.class).single();
    }

    /** API 응답용 작업지시 (계획의 차종 포함). */
    public Optional<WorkOrderRecord> workOrderRecord(long id) {
        return jdbc.sql("""
                SELECT w.*, p.vehicle_model FROM work_order w JOIN production_plan p ON p.id = w.plan_id
                WHERE w.id = :id""")
                .param("id", id)
                .query((rs, i) -> new WorkOrderRecord(rs.getLong("id"), rs.getLong("plan_id"),
                        rs.getString("vehicle_model"), rs.getInt("quantity"),
                        WorkOrderStatus.valueOf(rs.getString("status")), instant(rs, "created_at"),
                        instant(rs, "released_at"), instant(rs, "completed_at")))
                .optional();
    }

    // ----- 변환 -----

    private static VehicleUnit unit(ResultSet rs, int row) throws SQLException {
        return new VehicleUnit(rs.getString("unit_id"), rs.getLong("seq_no"), rs.getLong("work_order_id"),
                rs.getString("vehicle_model"), UnitStatus.valueOf(rs.getString("status")),
                instant(rs, "launched_at"), rs.getString("launched_boot_id"), instant(rs, "completed_at"),
                rs.getString("completed_equipment"), rs.getInt("relaunch_count"));
    }

    private static WorkOrder workOrder(ResultSet rs, int row) throws SQLException {
        return new WorkOrder(rs.getLong("id"), rs.getInt("quantity"),
                WorkOrderStatus.valueOf(rs.getString("status")), instant(rs, "released_at"),
                instant(rs, "completed_at"));
    }

    private static DowntimeRules.OpenDowntime openDowntime(ResultSet rs, int row) throws SQLException {
        return new DowntimeRules.OpenDowntime(rs.getLong("id"), rs.getString("equipment_code"),
                instant(rs, "started_at"));
    }

    private static Instant instant(ResultSet rs, String column) throws SQLException {
        OffsetDateTime v = rs.getObject(column, OffsetDateTime.class);
        return v == null ? null : v.toInstant();
    }

    private static Instant instant(ResultSet rs, int column) throws SQLException {
        OffsetDateTime v = rs.getObject(column, OffsetDateTime.class);
        return v == null ? null : v.toInstant();
    }

    /** PostgreSQL driver는 {@code Instant}를 바로 받지 않아 UTC {@code OffsetDateTime}으로 넘긴다. */
    private static OffsetDateTime odt(Instant i) {
        return i == null ? null : OffsetDateTime.ofInstant(i, ZoneOffset.UTC);
    }
}
