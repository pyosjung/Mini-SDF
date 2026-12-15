package com.minisdf.mes.service;

import com.minisdf.mes.config.MesProperties;
import com.minisdf.mes.domain.DispatchPlanner;
import com.minisdf.mes.domain.LineState;
import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.store.LineStateRepository;
import com.minisdf.mes.store.VehicleUnitRepository;
import java.util.List;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** 지금 하달할 투입 순서 (dispatch 내용). */
@Service
public class DispatchQuery {

    /** dispatch 목록의 차 1대 (payload field). */
    public record PlannedUnit(String unitId, long workOrderId, String vehicleModel) {
    }

    /** dispatch 1건의 내용. {@code bootId}는 {@code line_state.sim_boot_id}. */
    public record Sequence(String bootId, List<PlannedUnit> units) {
    }

    private final VehicleUnitRepository units;
    private final LineStateRepository lineState;
    private final int window;

    public DispatchQuery(VehicleUnitRepository units, LineStateRepository lineState, MesProperties props) {
        this.units = units;
        this.lineState = lineState;
        this.window = props.sequenceWindow();
    }

    /**
     * {@code boot_id}와 목록을 같은 snapshot에서 읽는다 (REPEATABLE READ). simulator online 처리가 둘을
     * 한 transaction에서 바꾸므로, 따로 읽으면 새 {@code boot_id}에 되돌리기 전 목록이 붙을 수 있다.
     * entity는 transaction 밖으로 내보내지 않고 payload 값만 담는다.
     */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Sequence current() {
        String boot = lineState.findById(LineState.LINE1).map(LineState::getSimBootId).orElse(null);
        List<PlannedUnit> planned = DispatchPlanner.plan(units.findByStatus(UnitStatus.QUEUED), window).stream()
                .map(u -> new PlannedUnit(u.getUnitId(), u.getWorkOrderId(), u.getVehicleModel()))
                .toList();
        return new Sequence(boot, planned);
    }
}
