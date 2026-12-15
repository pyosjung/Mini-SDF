package com.minisdf.mes.mqtt;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.minisdf.mes.domain.EquipmentStatus;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.service.DispatchQuery.PlannedUnit;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/** MQTT payload 읽기·만들기 (spec §2 형식, 잘못된 payload는 D-28). */
class PayloadsTest {

    private static final Instant TS = Instant.parse("2026-12-14T09:00:00Z");

    private static byte[] b(String s) {
        return s.getBytes(StandardCharsets.UTF_8);
    }

    // ----- 읽기: spec §2 예시 -----

    @Test
    void readsLaunch() throws Exception {
        Events.Launch ev = Payloads.launch(b("""
                {"ts": "2026-12-14T09:00:00.000+00:00", "unit_id": "U000000153", "work_order_id": 17,
                 "vehicle_model": "AVANTE", "equipment": "BODY-01", "boot_id": "20261210090000"}"""));
        assertThat(ev).isEqualTo(new Events.Launch(TS, "U000000153", "20261210090000"));
    }

    @Test
    void readsUnit() throws Exception {
        Events.UnitDone ev = Payloads.unit(b("""
                {"ts": "2026-12-14T09:00:00.000+00:00", "unit_id": "U000000153", "work_order_id": 17,
                 "vehicle_model": "AVANTE", "equipment": "PAINT-02", "result": "NG"}"""));
        assertThat(ev).isEqualTo(new Events.UnitDone(TS, "U000000153", "PAINT-02", UnitStatus.NG));
    }

    @Test
    void readsStatusWithAndWithoutWorkOrder() throws Exception {
        assertThat(Payloads.status(b("""
                {"ts": "2026-12-14T09:00:00.000+00:00", "equipment": "ASSY-02", "status": "DOWN",
                 "idle_reason": null, "work_order_id": 17}""")))
                .isEqualTo(new Events.Status(TS, "ASSY-02", EquipmentStatus.DOWN, 17L));
        assertThat(Payloads.status(b("""
                {"ts": "2026-12-14T09:00:00.000+00:00", "equipment": "ASSY-02", "status": "IDLE",
                 "idle_reason": "NO_ORDER", "work_order_id": null}""")).workOrderId()).isNull();
    }

    @Test
    void readsSimulatorOnlineAndOffline() throws Exception {
        assertThat(Payloads.simulatorConnection(b("""
                {"client": "simulator", "online": true, "ts": "2026-12-14T09:00:00.000+00:00",
                 "boot_id": "20261210090000"}""")))
                .contains(new Events.SimulatorOnline(TS, "20261210090000"));
        assertThat(Payloads.simulatorConnection(b("""
                {"client": "simulator", "online": false, "ts": "2026-12-14T09:00:00.000+00:00"}""")))
                .isEmpty();
    }

    @Test
    void timeWithOtherOffsetIsConvertedToUtc() throws Exception {
        Events.Launch ev = Payloads.launch(b("""
                {"ts": "2026-12-14T18:00:00+09:00", "unit_id": "U000000001"}"""));
        assertThat(ev.ts()).isEqualTo(TS);
        assertThat(ev.bootId()).isNull();
    }

    // ----- 잘못된 payload (다시 받아도 같으므로 ack하고 넘긴다) -----

    @ParameterizedTest
    @ValueSource(strings = {
        "not json",
        "[1, 2]",
        "{}",
        "{\"ts\": \"2026-12-14T09:00:00.000+00:00\"}",
        // timezone 없는 시각은 UTC인지 알 수 없다
        "{\"ts\": \"2026-12-14T09:00:00\", \"unit_id\": \"U1\"}",
        "{\"ts\": \"yesterday\", \"unit_id\": \"U1\"}",
        "{\"ts\": \"2026-12-14T09:00:00Z\", \"unit_id\": 153}",
        "{\"ts\": \"2026-12-14T09:00:00Z\", \"unit_id\": \"\"}"
    })
    void badLaunchIsRejected(String raw) {
        assertThatThrownBy(() -> Payloads.launch(b(raw))).isInstanceOf(BadPayloadException.class);
    }

    @ParameterizedTest
    @ValueSource(strings = {"QUEUED", "LAUNCHED", "good", "UNKNOWN"})
    void unitResultMustBeGoodOrNg(String result) {
        String raw = "{\"ts\": \"2026-12-14T09:00:00Z\", \"unit_id\": \"U1\", \"equipment\": \"ASSY-03\", "
                + "\"result\": \"" + result + "\"}";
        assertThatThrownBy(() -> Payloads.unit(b(raw))).isInstanceOf(BadPayloadException.class);
    }

    @Test
    void unitWithoutEquipmentIsRejected() {
        assertThatThrownBy(() -> Payloads.unit(b(
                "{\"ts\": \"2026-12-14T09:00:00Z\", \"unit_id\": \"U1\", \"result\": \"GOOD\"}")))
                .isInstanceOf(BadPayloadException.class);
    }

    @ParameterizedTest
    @ValueSource(strings = {
        "{\"ts\": \"2026-12-14T09:00:00Z\", \"equipment\": \"ASSY-02\", \"status\": \"BROKEN\"}",
        "{\"ts\": \"2026-12-14T09:00:00Z\", \"equipment\": \"ASSY-02\", \"status\": \"DOWN\", \"work_order_id\": \"17\"}",
        "{\"ts\": \"2026-12-14T09:00:00Z\", \"equipment\": \"ASSY-02\", \"status\": \"DOWN\", \"work_order_id\": 1.5}",
        "{\"ts\": \"2026-12-14T09:00:00Z\", \"status\": \"DOWN\"}"
    })
    void badStatusIsRejected(String raw) {
        assertThatThrownBy(() -> Payloads.status(b(raw))).isInstanceOf(BadPayloadException.class);
    }

    @ParameterizedTest
    @ValueSource(strings = {
        "{\"client\": \"simulator\", \"ts\": \"2026-12-14T09:00:00Z\"}",
        "{\"client\": \"simulator\", \"online\": \"true\", \"ts\": \"2026-12-14T09:00:00Z\"}",
        "{\"client\": \"simulator\", \"online\": true}"
    })
    void badConnectionIsRejected(String raw) {
        assertThatThrownBy(() -> Payloads.simulatorConnection(b(raw))).isInstanceOf(BadPayloadException.class);
    }

    // ----- 만들기 -----

    @Test
    void dispatchHasSpecFieldsInOrder() throws Exception {
        String json = Payloads.dispatch(TS, "20261210090000",
                List.of(new PlannedUnit("U000000153", 17, "AVANTE"), new PlannedUnit("U000000154", 17, "AVANTE")));
        JsonNode n = new ObjectMapper().readTree(json);

        assertThat(n.get("ts").asText()).isEqualTo("2026-12-14T09:00:00.000+00:00");
        assertThat(n.get("boot_id").asText()).isEqualTo("20261210090000");
        assertThat(n.get("units")).hasSize(2);
        assertThat(n.get("units").get(0).toString())
                .isEqualTo("{\"unit_id\":\"U000000153\",\"work_order_id\":17,\"vehicle_model\":\"AVANTE\"}");
        assertThat(n.get("units").get(1).get("unit_id").asText()).isEqualTo("U000000154");
    }

    @Test
    void dispatchBeforeAnyBootHasNullBootIdAndEmptyList() throws Exception {
        JsonNode n = new ObjectMapper().readTree(Payloads.dispatch(TS, null, List.of()));
        assertThat(n.get("boot_id").isNull()).isTrue();
        assertThat(n.get("units").isArray()).isTrue();
        assertThat(n.get("units")).isEmpty();
    }

    @Test
    void connectionPayload() {
        assertThat(Payloads.connection("mes-api", false, TS))
                .isEqualTo("{\"client\":\"mes-api\",\"online\":false,\"ts\":\"2026-12-14T09:00:00.000+00:00\"}");
    }
}
