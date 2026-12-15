package com.minisdf.mes.store;

import com.minisdf.mes.domain.Defect;
import org.springframework.data.jpa.repository.JpaRepository;

public interface DefectRepository extends JpaRepository<Defect, Long> {
}
