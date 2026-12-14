package com.minisdf.mes.domain;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/**
 * {@code line_state}: mes-api가 마지막으로 처리한 simulator 기동 ({@code line1} 1행).
 * 이 행의 잠금이 차·작업지시를 바꾸는 transaction을 한 줄로 세운다 (D-28 2번).
 */
@Entity
@Table(name = "line_state")
public class LineState {

    public static final String LINE1 = "line1";

    @Id
    private String lineCode;
    private String simBootId;
    private Instant updatedAt;

    protected LineState() {
    }

    public String getLineCode() {
        return lineCode;
    }

    /** 마지막으로 처리한 기동 (아직 simulator를 본 적 없으면 null). */
    public String getSimBootId() {
        return simBootId;
    }

    public Instant getUpdatedAt() {
        return updatedAt;
    }

    public void rememberBoot(String bootId, Instant now) {
        simBootId = bootId;
        updatedAt = now;
    }
}
