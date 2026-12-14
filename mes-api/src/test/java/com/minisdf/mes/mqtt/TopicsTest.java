package com.minisdf.mes.mqtt;

import static org.assertj.core.api.Assertions.assertThat;

import com.minisdf.mes.mqtt.Topics.Kind;
import org.junit.jupiter.api.Test;

/** 받은 topic의 종류 (spec §2 topic 표). */
class TopicsTest {

    @Test
    void classifiesSubscribedTopics() {
        assertThat(Topics.kindOf("msdf/plant1/assy/line1/ASSY-03/unit")).isEqualTo(Kind.UNIT);
        assertThat(Topics.kindOf("msdf/plant1/paint/line1/PAINT-02/unit")).isEqualTo(Kind.UNIT);
        assertThat(Topics.kindOf("msdf/plant1/body/line1/BODY-01/launch")).isEqualTo(Kind.LAUNCH);
        assertThat(Topics.kindOf("msdf/plant1/assy/line1/ASSY-02/status")).isEqualTo(Kind.STATUS);
        assertThat(Topics.kindOf("msdf/plant1/sys/connection/simulator")).isEqualTo(Kind.SIMULATOR_CONNECTION);
    }

    @Test
    void otherTopicsAreOther() {
        assertThat(Topics.kindOf("msdf/plant1/sys/connection/gateway")).isEqualTo(Kind.OTHER);
        assertThat(Topics.kindOf("msdf/plant1/assy/line1/ASSY-02/telemetry")).isEqualTo(Kind.OTHER);
        assertThat(Topics.kindOf("msdf/plant1/mes/dispatch")).isEqualTo(Kind.OTHER);
        assertThat(Topics.kindOf("factory/ASSY-02/status")).isEqualTo(Kind.OTHER);
    }
}
