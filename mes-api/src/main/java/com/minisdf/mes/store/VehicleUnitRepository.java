package com.minisdf.mes.store;

import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.domain.VehicleUnit;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface VehicleUnitRepository extends JpaRepository<VehicleUnit, String> {

    List<VehicleUnit> findByStatus(UnitStatus status);

    /** 지금까지 만든 가장 큰 {@code seq_no} (없으면 0). */
    @Query("select coalesce(max(u.seqNo), 0) from VehicleUnit u")
    long lastSeqNo();
}
