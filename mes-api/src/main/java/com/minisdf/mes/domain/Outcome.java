package com.minisdf.mes.domain;

import java.util.List;

/**
 * event 1개를 처리한 결과. 차·작업지시의 변경은 entity에 이미 반영됐다 (저장은 Hibernate가 commit 때 한다).
 * 호출하는 쪽은 새 불량 행을 저장하고, commit 뒤 {@code publishDispatch}면 dispatch를 다시 발행한다 (spec §6).
 *
 * @param newDefects      새로 저장할 불량 행
 * @param publishDispatch dispatch를 다시 발행해야 한다 (QUEUED 목록이 바뀌었거나 simulator online)
 * @param newBootId       {@code line_state.sim_boot_id}로 기억할 새 기동 ID (바뀌지 않으면 null)
 * @param warning         경고 log로 남길 내용 (없으면 null)
 */
public record Outcome(
        Disposition disposition,
        List<Defect> newDefects,
        boolean publishDispatch,
        String newBootId,
        String warning) {

    public Outcome {
        newDefects = List.copyOf(newDefects);
    }

    static Outcome ignored(Disposition disposition, String warning) {
        return new Outcome(disposition, List.of(), false, null, warning);
    }

    static Outcome applied(List<Defect> defects, boolean publishDispatch, String newBootId, String warning) {
        return new Outcome(Disposition.APPLIED, defects, publishDispatch, newBootId, warning);
    }
}
