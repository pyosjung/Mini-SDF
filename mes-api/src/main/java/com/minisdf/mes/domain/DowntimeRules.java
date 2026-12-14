package com.minisdf.mes.domain;

import java.time.Instant;
import java.util.List;
import java.util.Objects;
import java.util.Optional;

/** 비가동 구간 열기·닫기 (spec §6 비가동). 고장 1번 = 1구간. */
public final class DowntimeRules {

    private DowntimeRules() {
    }

    /** 설비의 열린 구간 ({@code ended_at} null인 {@code downtime} 행). */
    public record OpenDowntime(long id, String equipment, Instant startedAt) {
    }

    /** 할 일. */
    public sealed interface Decision permits Open, Close, Keep {
    }

    /** 새 구간을 연다 ({@code reason_code}는 DB 기본값 BREAKDOWN_UNCLASSIFIED). */
    public record Open(String equipment, Instant startedAt, Long workOrderId) implements Decision {
    }

    /** 구간을 닫는다. {@code estimated}: 끝을 관측하지 못하고 simulator 재시작 시각으로 닫음. */
    public record Close(long id, Instant endedAt, boolean estimated) implements Decision {
    }

    /** 바꿀 것이 없다. */
    public record Keep() implements Decision {
    }

    /**
     * status를 받았을 때. DOWN이면 열고(이미 열려 있으면 그대로), DOWN이 아니면 열린 구간을 그 {@code ts}로 닫는다.
     * 시각 순서(끝 ≥ 시작)는 검사하지 않는다 (spec §4 제약).
     */
    public static Decision onStatus(Optional<OpenDowntime> open, Events.Status ev) {
        Objects.requireNonNull(open, "open");
        if (ev.status() == EquipmentStatus.DOWN) {
            return open.isPresent() ? new Keep() : new Open(ev.equipment(), ev.ts(), ev.workOrderId());
        }
        return open.<Decision>map(o -> new Close(o.id(), ev.ts(), false)).orElseGet(Keep::new);
    }

    /** simulator가 새 기동으로 online: 재시작으로 고장도 사라지므로 열린 구간을 online 시각으로 닫는다. */
    public static List<Close> onSimulatorRestart(List<OpenDowntime> open, Instant onlineTs) {
        Objects.requireNonNull(onlineTs, "onlineTs");
        return open.stream().map(o -> new Close(o.id(), onlineTs, true)).toList();
    }
}
