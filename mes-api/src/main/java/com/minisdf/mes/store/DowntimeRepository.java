package com.minisdf.mes.store;

import com.minisdf.mes.domain.Downtime;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

public interface DowntimeRepository extends JpaRepository<Downtime, Long> {

    /** 설비의 열린 구간 (부분 고유 index로 하나뿐). */
    Optional<Downtime> findByEquipmentCodeAndEndedAtIsNull(String equipmentCode);

    List<Downtime> findByEndedAtIsNullOrderById();

    /** 그 설비의 닫힌 구간 중 가장 늦은 끝 (오래된 DOWN 판단, D-28). 없으면 null. */
    @Query("select max(d.endedAt) from Downtime d where d.equipmentCode = :equipment")
    Instant lastClosedEnd(String equipment);
}
