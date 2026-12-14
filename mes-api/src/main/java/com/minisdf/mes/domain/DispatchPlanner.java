package com.minisdf.mes.domain;

import java.util.Collection;
import java.util.Comparator;
import java.util.List;

/** dispatch 목록 계산 (spec §2 dispatch, §6). */
public final class DispatchPlanner {

    /** 재투입(relaunch_count > 0) 먼저, 그다음 seq_no 순. */
    static final Comparator<VehicleUnit> ORDER = Comparator
            .comparing((VehicleUnit u) -> u.getRelaunchCount() > 0 ? 0 : 1)
            .thenComparingLong(VehicleUnit::getSeqNo);

    private DispatchPlanner() {
    }

    /** QUEUED 차를 투입 순서대로 앞에서 {@code window}대까지. */
    public static List<VehicleUnit> plan(Collection<VehicleUnit> units, int window) {
        if (window < 1) {
            throw new IllegalArgumentException("window must be >= 1: " + window);
        }
        return units.stream()
                .filter(u -> u.getStatus() == UnitStatus.QUEUED)
                .sorted(ORDER)
                .limit(window)
                .toList();
    }
}
