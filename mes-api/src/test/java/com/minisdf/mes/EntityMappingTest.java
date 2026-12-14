package com.minisdf.mes;

import static org.assertj.core.api.Assertions.assertThat;

import com.minisdf.mes.domain.Defect;
import com.minisdf.mes.domain.Downtime;
import com.minisdf.mes.domain.DowntimeRules;
import com.minisdf.mes.domain.ProductionPlan;
import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.domain.VehicleUnit;
import com.minisdf.mes.domain.WorkOrder;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.boot.test.autoconfigure.orm.jpa.TestEntityManager;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.TestPropertySource;

/**
 * JPA entity와 실제 schema(db/init)가 맞는지 (D-29). 이 test context가 {@code ddl-auto: validate}로 뜨는 것 자체가
 * entity와 table·column·type이 맞는다는 확인이다. JPA INSERT는 DB 기본값을 쓰지 않으므로, entity 초기값이
 * DB 기본값과 같은지 SQL로 넣은 행과 비교한다 (D-29 7번).
 */
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@TestPropertySource(properties = "spring.jpa.hibernate.ddl-auto=validate")
class EntityMappingTest extends DbTestSupport {

    static final Instant T = Instant.parse("2026-12-14T09:00:00Z");

    @Autowired
    TestEntityManager em;
    @Autowired
    JdbcClient jdbc;

    WorkOrder releasedOrder(int quantity) {
        ProductionPlan plan = em.persist(new ProductionPlan(LocalDate.of(2026, 12, 14), "AVANTE", 10, T));
        WorkOrder wo = em.persist(new WorkOrder(plan, quantity, T));
        wo.release(0, T);
        em.flush();
        return wo;
    }

    @Test
    void releasedUnitsAreInsertedThroughWorkOrderWithDbDefaults() {
        WorkOrder wo = releasedOrder(2);
        em.clear();

        // SQL로 넣은 행의 DB 기본값과 JPA가 넣은 행이 같다
        jdbc.sql("INSERT INTO vehicle_unit (unit_id, seq_no, work_order_id, vehicle_model) VALUES ('X1', 999, :wo, 'A')")
                .param("wo", wo.getId()).update();
        List<String> rows = jdbc.sql("SELECT status || ' ' || relaunch_count FROM vehicle_unit ORDER BY seq_no")
                .query(String.class).list();
        assertThat(rows).containsExactly("QUEUED 0", "QUEUED 0", "QUEUED 0");

        VehicleUnit read = em.find(VehicleUnit.class, "U000000002");
        assertThat(read.getStatus()).isEqualTo(UnitStatus.QUEUED);
        assertThat(read.getWorkOrderId()).isEqualTo(wo.getId());
        assertThat(read.getVehicleModel()).isEqualTo("AVANTE");
        assertThat(em.find(WorkOrder.class, wo.getId()).getUnits()).extracting(VehicleUnit::getUnitId)
                .containsExactly("U000000001", "U000000002", "X1");
    }

    @Test
    void defectInitialValuesMatchDbDefaults() {
        WorkOrder wo = releasedOrder(2);
        em.persist(new Defect(T, "PAINT-02", wo.getId(), "U000000001"));
        jdbc.sql("INSERT INTO defect (equipment_code, unit_id) VALUES ('PAINT-02', 'U000000002')").update();
        em.flush();

        assertThat(jdbc.sql("SELECT DISTINCT defect_code || ' ' || quantity FROM defect").query(String.class).list())
                .containsExactly(Defect.UNCLASSIFIED + " 1");
    }

    @Test
    void downtimeInitialValuesMatchDbDefaults() {
        em.persist(new Downtime(new DowntimeRules.Open("ASSY-02", T, null)));
        jdbc.sql("INSERT INTO downtime (equipment_code, started_at, ended_at) VALUES ('ASSY-01', now(), now())").update();
        em.flush();

        assertThat(jdbc.sql("SELECT DISTINCT reason_code || ' ' || end_estimated FROM downtime").query(String.class).list())
                .containsExactly(Downtime.DEFAULT_REASON + " false");
    }

    @Test
    void timesAreStoredAsUtcInstants() {
        WorkOrder wo = releasedOrder(1);
        assertThat(jdbc.sql("SELECT released_at = '2026-12-14 09:00:00+00' FROM work_order WHERE id = :id")
                .param("id", wo.getId()).query(Boolean.class).single()).isTrue();
    }
}
