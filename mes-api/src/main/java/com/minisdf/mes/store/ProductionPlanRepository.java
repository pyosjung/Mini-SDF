package com.minisdf.mes.store;

import com.minisdf.mes.domain.ProductionPlan;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ProductionPlanRepository extends JpaRepository<ProductionPlan, Long> {
}
