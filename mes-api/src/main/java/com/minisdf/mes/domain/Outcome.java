package com.minisdf.mes.domain;

import java.util.List;

/**
 * event 1개를 계산한 결과. 호출하는 쪽은 한 transaction에서 바뀐 차·작업지시를 저장하고 불량 행을 넣은 뒤,
 * commit이 끝나면 {@code publishDispatch}일 때 dispatch를 한 번 발행한다 (spec §6).
 *
 * @param changedUnits      값이 바뀐 차 (이미 DB에 있는 행의 갱신)
 * @param changedWorkOrders 값이 바뀐 작업지시
 * @param newDefects        새로 넣을 불량 행
 * @param publishDispatch   dispatch를 다시 발행해야 한다 (QUEUED 목록이 바뀌었거나 simulator online)
 * @param newBootId         {@code line_state.sim_boot_id}로 기억할 새 기동 ID (바뀌지 않으면 null)
 * @param warning           경고 log로 남길 내용 (없으면 null)
 */
public record Outcome(
        Disposition disposition,
        List<VehicleUnit> changedUnits,
        List<WorkOrder> changedWorkOrders,
        List<NewDefect> newDefects,
        boolean publishDispatch,
        String newBootId,
        String warning) {

    public Outcome {
        changedUnits = List.copyOf(changedUnits);
        changedWorkOrders = List.copyOf(changedWorkOrders);
        newDefects = List.copyOf(newDefects);
    }

    static Outcome ignored(Disposition disposition, String warning) {
        return new Outcome(disposition, List.of(), List.of(), List.of(), false, null, warning);
    }
}
