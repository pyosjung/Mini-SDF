/**
 * MES의 차·작업지시·비가동 상태 계산 (spec §6). DB·MQTT 없이 값만 받아 바뀔 값을 돌려준다.
 * 저장과 발행은 호출하는 쪽(MQTT 처리, API)이 한다.
 */
package com.minisdf.mes.domain;
