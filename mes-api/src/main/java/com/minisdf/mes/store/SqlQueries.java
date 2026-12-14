package com.minisdf.mes.store;

import com.minisdf.mes.domain.Events;
import com.minisdf.mes.domain.UnitStatus;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.HashMap;
import java.util.Map;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/**
 * SQL로 읽는 것 (D-29): 다른 module이 쓰는 table(ingest의 {@code production_unit}, 기준정보 {@code equipment}).
 * 집계 조회는 조회 API PR에서 여기에 더한다.
 *
 * <p>같은 transaction 안에서 JPA로 바꾼 MES table을 여기서 다시 읽지 않는다 (flush 전 변경은 SQL로 보이지 않는다).
 */
@Repository
public class SqlQueries {

    private final JdbcClient jdbc;

    public SqlQueries(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    public boolean equipmentExists(String code) {
        return jdbc.sql("SELECT EXISTS (SELECT 1 FROM equipment WHERE code = :code)")
                .param("code", code).query(Boolean.class).single();
    }

    /** ingest가 저장한 실적 중 주어진 차의 것 ({@code unit_id} → 행). */
    public Map<String, Events.RecordedUnit> recordedUnits(Collection<String> unitIds) {
        Map<String, Events.RecordedUnit> out = new HashMap<>();
        if (unitIds.isEmpty()) {
            return out;
        }
        jdbc.sql("SELECT ts, unit_id, equipment_code, result FROM production_unit WHERE unit_id IN (:ids)")
                .param("ids", unitIds)
                .query((rs, i) -> new Events.RecordedUnit(rs.getObject("ts", OffsetDateTime.class).toInstant(),
                        rs.getString("unit_id"), rs.getString("equipment_code"),
                        UnitStatus.valueOf(rs.getString("result"))))
                .list().forEach(r -> out.put(r.unitId(), r));
        return out;
    }
}
