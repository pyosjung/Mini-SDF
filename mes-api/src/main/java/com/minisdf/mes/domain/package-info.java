/**
 * MES의 차·작업지시·비가동 entity와 상태 계산 (spec §6, D-29).
 *
 * <p>상태 전이는 entity의 method가 자기 field를 바꾸고, 여러 entity에 걸친 처리는 {@link
 * com.minisdf.mes.domain.ProductionRules}가 entity를 받아 한다. 이 package는 DB·MQTT를 모른다:
 * entity를 읽어 넘기고 저장(Hibernate dirty checking)·발행하는 것은 호출하는 쪽(service)이 한다.
 * 그래서 entity 객체를 직접 만들어 DB 없이 단위 test한다.
 */
package com.minisdf.mes.domain;
