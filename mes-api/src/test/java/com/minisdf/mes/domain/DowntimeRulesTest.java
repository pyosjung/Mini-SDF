package com.minisdf.mes.domain;

import static com.minisdf.mes.domain.Fixtures.t;
import static org.assertj.core.api.Assertions.assertThat;

import com.minisdf.mes.domain.DowntimeRules.Close;
import com.minisdf.mes.domain.DowntimeRules.Keep;
import com.minisdf.mes.domain.DowntimeRules.Open;
import com.minisdf.mes.domain.DowntimeRules.OpenDowntime;
import com.minisdf.mes.domain.DowntimeRules.Stale;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;

/** 비가동 구간 열기·닫기 (spec §6 비가동). */
class DowntimeRulesTest {

    private static final OpenDowntime OPEN = new OpenDowntime(7, "ASSY-02", t(0));

    private static Events.Status status(EquipmentStatus s, int at, Long woId) {
        return new Events.Status(t(at), "ASSY-02", s, woId);
    }

    @Test
    void downOpensIntervalWithWorkOrderOfStatus() {
        assertThat(DowntimeRules.onStatus(Optional.empty(), Optional.empty(), status(EquipmentStatus.DOWN, 5, 17L)))
                .isEqualTo(new Open("ASSY-02", t(5), 17L));
    }

    @Test
    void downWithoutUnitOpensIntervalWithoutWorkOrder() {
        assertThat(DowntimeRules.onStatus(Optional.empty(), Optional.empty(), status(EquipmentStatus.DOWN, 5, null)))
                .isEqualTo(new Open("ASSY-02", t(5), null));
    }

    @Test
    void repeatedDownKeepsOneInterval() {
        // gateway·MQTT 재연결로 다시 온 DOWN: 고장 1번이 여러 구간으로 나뉘지 않는다 (Codex review PR #44)
        assertThat(DowntimeRules.onStatus(Optional.of(OPEN), Optional.empty(), status(EquipmentStatus.DOWN, 60, 17L)))
                .isInstanceOf(Keep.class);
    }

    @ParameterizedTest
    @EnumSource(value = EquipmentStatus.class, names = {"RUN", "IDLE"})
    void nonDownClosesOpenInterval(EquipmentStatus s) {
        assertThat(DowntimeRules.onStatus(Optional.of(OPEN), Optional.empty(), status(s, 120, null)))
                .isEqualTo(new Close(7, t(120), false));
    }

    @Test
    void nonDownWithoutOpenIntervalDoesNothing() {
        assertThat(DowntimeRules.onStatus(Optional.empty(), Optional.empty(), status(EquipmentStatus.IDLE, 1, null)))
                .isInstanceOf(Keep.class);
    }

    @Test
    void endBeforeStartIsStillClosed() {
        // 시각 순서 검사를 두지 않는다: 검사에 걸린 message가 영원히 처리되지 않고 뒤를 막지 않게 (spec §4 제약)
        assertThat(DowntimeRules.onStatus(Optional.of(OPEN), Optional.empty(), status(EquipmentStatus.RUN, -3, null)))
                .isEqualTo(new Close(7, t(-3), false));
    }

    // ----- 오래된 DOWN (재연결 때 다시 온 retained, D-28) -----

    @Test
    void downBeforeLastClosedEndIsStale() {
        assertThat(DowntimeRules.onStatus(Optional.empty(), Optional.of(t(300)),
                status(EquipmentStatus.DOWN, 100, 17L))).isInstanceOf(Stale.class);
    }

    @Test
    void downAtExactlyLastClosedEndIsStale() {
        assertThat(DowntimeRules.onStatus(Optional.empty(), Optional.of(t(300)),
                status(EquipmentStatus.DOWN, 300, 17L))).isInstanceOf(Stale.class);
    }

    @Test
    void downAfterLastClosedEndOpensNewInterval() {
        assertThat(DowntimeRules.onStatus(Optional.empty(), Optional.of(t(300)),
                status(EquipmentStatus.DOWN, 301, 17L))).isEqualTo(new Open("ASSY-02", t(301), 17L));
    }

    @Test
    void openIntervalIsKeptEvenIfDownIsOld() {
        assertThat(DowntimeRules.onStatus(Optional.of(OPEN), Optional.of(t(300)),
                status(EquipmentStatus.DOWN, 100, 17L))).isInstanceOf(Keep.class);
    }

    @Test
    void oldNonDownStillClosesOpenInterval() {
        assertThat(DowntimeRules.onStatus(Optional.of(OPEN), Optional.of(t(300)),
                status(EquipmentStatus.RUN, 100, null))).isEqualTo(new Close(7, t(100), false));
    }

    @Test
    void restartClosesAllOpenIntervalsAsEstimated() {
        OpenDowntime other = new OpenDowntime(8, "BODY-01", t(10));

        assertThat(DowntimeRules.onSimulatorRestart(List.of(OPEN, other), t(300)))
                .containsExactly(new Close(7, t(300), true), new Close(8, t(300), true));
        assertThat(DowntimeRules.onSimulatorRestart(List.of(), t(300))).isEmpty();
    }
}
