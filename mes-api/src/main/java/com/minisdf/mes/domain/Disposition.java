package com.minisdf.mes.domain;

/** event를 어떻게 처리했는지. APPLIED 밖은 아무것도 바꾸지 않았다는 뜻이다. */
public enum Disposition {
    /** 상태를 바꿨다 (바뀐 것이 없을 수도 있다: 예) 같은 기동의 online). */
    APPLIED,
    /** MES에 없는 {@code unit_id} (작업지시 없이 돈 차). 무시. */
    UNKNOWN_UNIT,
    /** 이미 처리한 event가 다시 왔다. 무시. */
    DUPLICATE,
    /** 이미 끝난(GOOD/NG) 차의 launch. 무시하고 경고. */
    FINISHED_UNIT
}
