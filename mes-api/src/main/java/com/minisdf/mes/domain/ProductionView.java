package com.minisdf.mes.domain;

import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

/**
 * 계산에 필요한 차·작업지시를 DB에서 읽어 와 담는 작업 공간.
 *
 * <p>담아야 하는 것: event의 차, 그 차의 작업지시, <b>그 작업지시의 차 전부</b> (작업지시 완료를 판단하려면 다 필요하다).
 * simulator online이면 {@code LAUNCHED}인 차 전부와 그 작업지시들, 그 작업지시들의 차 전부.
 *
 * <p>계산 중에 바뀐 값을 기억했다가 {@link Outcome}으로 내보낸다. 한 event 계산에 한 번만 쓴다.
 */
public final class ProductionView {

    private final Map<String, VehicleUnit> units = new LinkedHashMap<>();
    private final Map<Long, WorkOrder> workOrders = new LinkedHashMap<>();
    private final Set<String> changedUnitIds = new LinkedHashSet<>();
    private final Set<Long> changedWorkOrderIds = new LinkedHashSet<>();

    public ProductionView(Collection<VehicleUnit> units, Collection<WorkOrder> workOrders) {
        for (WorkOrder wo : workOrders) {
            this.workOrders.put(wo.id(), wo);
        }
        units.stream()
                .sorted((a, b) -> Long.compare(a.seqNo(), b.seqNo()))
                .forEach(u -> this.units.put(u.unitId(), u));
    }

    Optional<VehicleUnit> unit(String unitId) {
        return Optional.ofNullable(units.get(unitId));
    }

    /** seq_no 순서. */
    List<VehicleUnit> units() {
        return List.copyOf(units.values());
    }

    WorkOrder workOrderOf(VehicleUnit unit) {
        WorkOrder wo = workOrders.get(unit.workOrderId());
        if (wo == null) {
            throw new IllegalArgumentException(
                    "view is missing work order " + unit.workOrderId() + " of " + unit.unitId());
        }
        return wo;
    }

    /** 작업지시의 차 전부. view에 수량만큼 없으면 호출하는 쪽의 잘못이므로 예외. */
    List<VehicleUnit> unitsOf(WorkOrder wo) {
        List<VehicleUnit> list = units.values().stream()
                .filter(u -> u.workOrderId() == wo.id())
                .toList();
        if (list.size() != wo.quantity()) {
            throw new IllegalArgumentException("view has " + list.size() + " units of work order "
                    + wo.id() + ", expected " + wo.quantity());
        }
        return list;
    }

    void put(VehicleUnit unit) {
        if (!unit.equals(units.put(unit.unitId(), unit))) {
            changedUnitIds.add(unit.unitId());
        }
    }

    void put(WorkOrder wo) {
        if (!wo.equals(workOrders.put(wo.id(), wo))) {
            changedWorkOrderIds.add(wo.id());
        }
    }

    List<VehicleUnit> changedUnits() {
        return changedUnitIds.stream().map(units::get).toList();
    }

    List<WorkOrder> changedWorkOrders() {
        return changedWorkOrderIds.stream().map(workOrders::get).toList();
    }
}
