package com.minisdf.mes.mqtt;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.minisdf.mes.domain.VehicleUnit;
import com.minisdf.mes.service.DispatchQuery;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessResourceFailureException;

/** dispatch 발행 thread의 표시·합치기·재시도 (spec §6, D-28). */
class DispatchPublisherTest {

    private final DispatchQuery query = mock(DispatchQuery.class);
    private final DispatchPublisher publisher = new DispatchPublisher(query,
            Clock.fixed(Instant.parse("2026-12-14T09:00:00Z"), ZoneOffset.UTC));
    private final List<String> sent = new ArrayList<>();
    private final MqttOutbound out = (topic, payload) -> sent.add(topic + " " + payload);

    @Test
    void nothingIsPublishedWithoutRequest() throws Exception {
        assertThat(publisher.publishOnce(out)).isFalse();
        assertThat(sent).isEmpty();
    }

    @Test
    void manyRequestsArePublishedOnceWithLatestList() throws Exception {
        when(query.current()).thenReturn(new DispatchQuery.Sequence("B1", List.of(VehicleUnit.queued(3, 17, "AVANTE"))));
        publisher.request();
        publisher.request();
        publisher.request();

        assertThat(publisher.publishOnce(out)).isTrue();
        assertThat(publisher.publishOnce(out)).isFalse();
        assertThat(sent).singleElement().asString()
                .startsWith("msdf/plant1/mes/dispatch {")
                .contains("\"boot_id\":\"B1\"", "\"unit_id\":\"U000000003\"");
    }

    @Test
    void failedPublishKeepsRequest() {
        when(query.current()).thenReturn(new DispatchQuery.Sequence(null, List.of()));
        publisher.request();
        MqttOutbound broken = (topic, payload) -> {
            throw new IllegalStateException("not connected");
        };

        assertThatThrownBy(() -> publisher.publishOnce(broken)).hasMessage("not connected");
        assertThat(publisher.isRequested()).isTrue();
    }

    @Test
    void failedDbReadKeepsRequest() {
        when(query.current()).thenThrow(new DataAccessResourceFailureException("db down"));
        publisher.request();

        assertThatThrownBy(() -> publisher.publishOnce(out)).isInstanceOf(DataAccessResourceFailureException.class);
        assertThat(publisher.isRequested()).isTrue();
        assertThat(sent).isEmpty();
    }

    @Test
    void requestDuringPublishIsPublishedAgain() throws Exception {
        when(query.current()).thenReturn(new DispatchQuery.Sequence("B1", List.of()));
        publisher.request();
        // 발행하는 사이 새 commit이 표시한다
        MqttOutbound racing = (topic, payload) -> {
            sent.add(payload);
            publisher.request();
        };

        assertThat(publisher.publishOnce(racing)).isTrue();
        assertThat(publisher.isRequested()).isTrue();
    }

    @Test
    void backgroundThreadPublishesAfterRequest() throws Exception {
        when(query.current()).thenReturn(new DispatchQuery.Sequence("B1", List.of()));
        List<String> sync = java.util.Collections.synchronizedList(sent);
        publisher.start((topic, payload) -> sync.add(payload));
        try {
            publisher.request();
            org.awaitility.Awaitility.await().atMost(java.time.Duration.ofSeconds(5))
                    .until(() -> !sync.isEmpty());
        } finally {
            publisher.stop();
        }
        assertThat(sync).hasSize(1);
    }
}
