package com.minisdf.mes.service;

import com.minisdf.mes.config.MesProperties;
import com.minisdf.mes.domain.DispatchPlanner;
import com.minisdf.mes.domain.VehicleUnit;
import com.minisdf.mes.store.MesStore;
import java.util.List;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** 지금 하달할 투입 순서 (dispatch 내용). */
@Service
public class DispatchQuery {

    /** dispatch 1건의 내용. {@code bootId}는 {@code line_state.sim_boot_id}. */
    public record Sequence(String bootId, List<VehicleUnit> units) {
    }

    private final MesStore store;
    private final int window;

    public DispatchQuery(MesStore store, MesProperties props) {
        this.store = store;
        this.window = props.sequenceWindow();
    }

    /**
     * {@code boot_id}와 목록을 같은 snapshot에서 읽는다 (REPEATABLE READ). simulator online 처리가 둘을
     * 한 transaction에서 바꾸므로, 따로 읽으면 새 {@code boot_id}에 되돌리기 전 목록이 붙을 수 있다.
     */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Sequence current() {
        String boot = store.simBootId();
        return new Sequence(boot, DispatchPlanner.plan(store.queuedUnits(), window));
    }
}
