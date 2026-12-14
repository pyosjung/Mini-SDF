package com.minisdf.mes.store;

import com.minisdf.mes.domain.LineState;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

public interface LineStateRepository extends JpaRepository<LineState, String> {

    /**
     * {@code line1} 행을 잠가 읽는다 ({@code SELECT … FOR UPDATE}). 차·작업지시를 바꾸는 transaction의 첫 문장으로 불러
     * API 요청과 MQTT 처리가 한 번에 하나씩 돌게 한다 (D-28 2번). commit·rollback 때 풀린다.
     */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select l from LineState l where l.lineCode = '" + LineState.LINE1 + "'")
    LineState lockLine1();
}
