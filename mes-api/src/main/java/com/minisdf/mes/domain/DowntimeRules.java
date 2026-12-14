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
    public sealed interface Decision permits Open, Close, Keep, Stale {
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

    /** 이미 닫힌 구간보다 오래된 DOWN (retained 재전송 등). 열지 않고 경고 log로 남긴다. */
    public record Stale(String warning) implements Decision {
    }

    /**
     * status를 받았을 때. DOWN이면 열고(이미 열려 있으면 그대로), DOWN이 아니면 열린 구간을 그 {@code ts}로 닫는다.
     * 열린 구간이 없을 때 온 DOWN의 {@code ts}가 마지막으로 닫힌 구간의 끝보다 이르거나 같으면 열지 않는다
     * (재연결 때 다시 온 옛 retained DOWN, spec §6 비가동 D-28). 시각 순서(끝 ≥ 시작)는 검사하지 않는다 (spec §4 제약).
     *
     * @param lastClosedEnd 그 설비의 닫힌 구간 중 가장 늦은 {@code ended_at} (없으면 empty)
     */
    public static Decision onStatus(Optional<OpenDowntime> open, Optional<Instant> lastClosedEnd,
            Events.Status ev) {
        Objects.requireNonNull(open, "open");
        Objects.requireNonNull(lastClosedEnd, "lastClosedEnd");
        if (ev.status() == EquipmentStatus.DOWN) {
            if (open.isPresent()) {
                return new Keep();
            }
            if (lastClosedEnd.isPresent() && !ev.ts().isAfter(lastClosedEnd.get())) {
                return new Stale("DOWN of " + ev.equipment() + " at " + ev.ts()
                        + " is not after the last closed downtime (" + lastClosedEnd.get() + "), ignored");
            }
            return new Open(ev.equipment(), ev.ts(), ev.workOrderId());
        }
        return open.<Decision>map(o -> new Close(o.id(), ev.ts(), false)).orElseGet(Keep::new);
    }

    /** simulator가 새 기동으로 online: 재시작으로 고장도 사라지므로 열린 구간을 online 시각으로 닫는다. */
    public static List<Close> onSimulatorRestart(List<OpenDowntime> open, Instant onlineTs) {
        Objects.requireNonNull(onlineTs, "onlineTs");
        return open.stream().map(o -> new Close(o.id(), onlineTs, true)).toList();
    }
}
