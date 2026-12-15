package com.minisdf.mes.mqtt;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doCallRealMethod;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.inOrder;
import static org.mockito.Mockito.times;

import com.minisdf.mes.DbTestSupport;
import com.minisdf.mes.service.ProductionService;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.LocalDate;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.eclipse.paho.client.mqttv3.MqttClient;
import org.eclipse.paho.client.mqttv3.MqttConnectOptions;
import org.eclipse.paho.client.mqttv3.persist.MemoryPersistence;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.InOrder;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.images.builder.Transferable;

/**
 * 실제 broker(Mosquitto)와 Paho로 MQTT 처리 전체를 확인한다 (spec §6 MQTT 연결·장애, D-28):
 * 연결 상태 발행, launch·unit 처리 뒤 dispatch 발행, 처리 실패 시 ack하지 않고 다시 받아 순서대로 처리.
 */
@SpringBootTest
class MqttFlowTest extends DbTestSupport {

    static final GenericContainer<?> BROKER = new GenericContainer<>("eclipse-mosquitto:2")
            .withCopyToContainer(Transferable.of("listener 1883\nallow_anonymous true\npersistence false\n"),
                    "/mosquitto/config/mosquitto.conf")
            .withExposedPorts(1883);

    static {
        BROKER.start();
    }

    static String brokerUrl() {
        return "tcp://" + BROKER.getHost() + ":" + BROKER.getMappedPort(1883);
    }

    @DynamicPropertySource
    static void mqtt(DynamicPropertyRegistry r) {
        r.add("msdf.mqtt.enabled", () -> "true");
        r.add("msdf.mqtt.url", MqttFlowTest::brokerUrl);
        r.add("msdf.mqtt.max-reconnect-s", () -> "1");
    }

    @Autowired
    ProductionService service;
    @Autowired
    JdbcClient jdbc;
    @MockitoSpyBean
    MessageHandler handler;

    MqttClient probe;
    final Map<String, String> retained = new ConcurrentHashMap<>();

    @BeforeEach
    void connectProbe() throws Exception {
        clearMesData(jdbc);
        probe = new MqttClient(brokerUrl(), "test-probe", new MemoryPersistence());
        probe.connect(new MqttConnectOptions());
        probe.subscribe(Topics.DISPATCH, 1, (topic, msg) -> retained.put(topic, new String(msg.getPayload(), StandardCharsets.UTF_8)));
        probe.subscribe(Topics.OWN_CONNECTION, 1, (topic, msg) -> retained.put(topic, new String(msg.getPayload(), StandardCharsets.UTF_8)));
        // mes-api가 연결돼 구독을 마쳤다 (구독을 보낸 뒤 online을 발행한다)
        await().atMost(Duration.ofSeconds(20))
                .until(() -> String.valueOf(retained.get(Topics.OWN_CONNECTION)).contains("\"online\":true"));
    }

    @AfterEach
    void closeProbe() throws Exception {
        probe.disconnect();
        probe.close();
        clearMesData(jdbc);
    }

    void publish(String topic, String payload) throws Exception {
        probe.publish(topic, payload.getBytes(StandardCharsets.UTF_8), 1, false);
    }

    String status(String unitId) {
        return jdbc.sql("SELECT status FROM vehicle_unit WHERE unit_id = :id").param("id", unitId)
                .query(String.class).optional().orElse("-");
    }

    long releasedOrder(int quantity) {
        long plan = service.createPlan(LocalDate.of(2026, 12, 14), "AVANTE", quantity).id();
        long wo = service.createWorkOrder(plan, quantity).id();
        service.release(wo);
        return wo;
    }

    @Test
    void launchAndUnitAreProcessedAndDispatchFollowsQueue() throws Exception {
        releasedOrder(2);
        await().atMost(Duration.ofSeconds(10))
                .until(() -> String.valueOf(retained.get(Topics.DISPATCH)).contains("U000000002"));
        assertThat(retained.get(Topics.DISPATCH)).contains("U000000001");

        publish("msdf/plant1/body/line1/BODY-01/launch",
                "{\"ts\": \"2026-12-14T09:00:01.000+00:00\", \"unit_id\": \"U000000001\", \"boot_id\": \"B1\"}");
        publish("msdf/plant1/assy/line1/ASSY-03/unit", "{\"ts\": \"2026-12-14T09:00:40.000+00:00\", "
                + "\"unit_id\": \"U000000001\", \"equipment\": \"ASSY-03\", \"result\": \"GOOD\"}");

        await().atMost(Duration.ofSeconds(10)).until(() -> status("U000000001").equals("GOOD"));
        // 투입된 차는 목록에서 빠진다
        await().atMost(Duration.ofSeconds(10))
                .until(() -> !retained.get(Topics.DISPATCH).contains("U000000001"));
        assertThat(retained.get(Topics.DISPATCH)).contains("U000000002");
    }

    @Test
    void badPayloadIsAckedAndNextMessageIsProcessed() throws Exception {
        releasedOrder(1);
        publish("msdf/plant1/body/line1/BODY-01/launch", "{broken");
        publish("msdf/plant1/body/line1/BODY-01/launch",
                "{\"ts\": \"2026-12-14T09:00:01.000+00:00\", \"unit_id\": \"U000000001\", \"boot_id\": \"B1\"}");

        await().atMost(Duration.ofSeconds(10)).until(() -> status("U000000001").equals("LAUNCHED"));
    }

    @Test
    void failedMessageIsReceivedAgainInOrderAfterReconnect() throws Exception {
        releasedOrder(1);
        String launch = "{\"ts\": \"2026-12-14T09:00:01.000+00:00\", \"unit_id\": \"U000000001\", \"boot_id\": \"B1\"}";
        String unit = "{\"ts\": \"2026-12-14T09:00:40.000+00:00\", \"unit_id\": \"U000000001\", "
                + "\"equipment\": \"ASSY-03\", \"result\": \"NG\"}";
        // 첫 처리는 DB 장애처럼 실패하고, 그 뒤로는 정상
        doThrow(new DataAccessResourceFailureException("db down")).doCallRealMethod()
                .when(handler).handle(eq("msdf/plant1/body/line1/BODY-01/launch"), any());

        publish("msdf/plant1/body/line1/BODY-01/launch", launch);
        publish("msdf/plant1/paint/line1/PAINT-02/unit", unit);

        await().atMost(Duration.ofSeconds(30)).until(() -> status("U000000001").equals("NG"));
        // launch가 다시 와서 unit보다 먼저 처리됐다: 투입 시각이 남는다
        assertThat(jdbc.sql("SELECT launched_at IS NOT NULL FROM vehicle_unit WHERE unit_id = 'U000000001'")
                .query(Boolean.class).single()).isTrue();
        InOrder order = inOrder(handler);
        order.verify(handler, times(2)).handle(eq("msdf/plant1/body/line1/BODY-01/launch"), any());
        order.verify(handler).handle(eq("msdf/plant1/paint/line1/PAINT-02/unit"), any());
        assertThat(jdbc.sql("SELECT count(*) FROM defect").query(Long.class).single()).isEqualTo(1);
        doCallRealMethod().when(handler).handle(any(), any());
    }
}
