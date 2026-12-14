package com.minisdf.mes.mqtt;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import com.minisdf.mes.domain.Disposition;
import com.minisdf.mes.domain.EquipmentStatus;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.service.ProductionService;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessResourceFailureException;

/** message 1개 처리: 잘못된 payload는 넘기고(ack), DB 오류는 던진다(다시 받기) (spec §6 처리 실패, D-28). */
class MessageHandlerTest {

    private final ProductionService service = mock(ProductionService.class);
    private final MessageHandler handler = new MessageHandler(service);

    private static byte[] b(String s) {
        return s.getBytes(StandardCharsets.UTF_8);
    }

    @Test
    void routesByTopic() {
        when(service.onLaunch(any())).thenReturn(Disposition.APPLIED);
        handler.handle("msdf/plant1/body/line1/BODY-01/launch",
                b("{\"ts\": \"2026-12-14T09:00:00Z\", \"unit_id\": \"U000000001\", \"boot_id\": \"B\"}"));
        handler.handle("msdf/plant1/assy/line1/ASSY-02/status",
                b("{\"ts\": \"2026-12-14T09:00:00Z\", \"equipment\": \"ASSY-02\", \"status\": \"DOWN\"}"));
        handler.handle("msdf/plant1/sys/connection/simulator",
                b("{\"client\": \"simulator\", \"online\": true, \"ts\": \"2026-12-14T09:00:00Z\", \"boot_id\": \"B\"}"));

        Instant ts = Instant.parse("2026-12-14T09:00:00Z");
        verify(service).onLaunch(new Events.Launch(ts, "U000000001", "B"));
        verify(service).onStatus(new Events.Status(ts, "ASSY-02", EquipmentStatus.DOWN, null));
        verify(service).onSimulatorOnline(new Events.SimulatorOnline(ts, "B"));
    }

    @Test
    void badPayloadIsSkippedWithoutCallingService() {
        handler.handle("msdf/plant1/body/line1/BODY-01/launch", b("{broken"));
        handler.handle("msdf/plant1/assy/line1/ASSY-03/unit", b("{\"ts\": \"2026-12-14T09:00:00Z\"}"));
        verifyNoInteractions(service);
    }

    @Test
    void simulatorOfflineChangesNothing() {
        handler.handle("msdf/plant1/sys/connection/simulator",
                b("{\"client\": \"simulator\", \"online\": false, \"ts\": \"2026-12-14T09:00:00Z\"}"));
        verifyNoInteractions(service);
    }

    @Test
    void dbFailureIsThrownSoTheMessageIsReceivedAgain() {
        when(service.onUnitDone(any())).thenThrow(new DataAccessResourceFailureException("db down"));
        assertThatThrownBy(() -> handler.handle("msdf/plant1/assy/line1/ASSY-03/unit",
                b("{\"ts\": \"2026-12-14T09:00:00Z\", \"unit_id\": \"U1\", \"equipment\": \"ASSY-03\", \"result\": \"GOOD\"}")))
                .isInstanceOf(DataAccessResourceFailureException.class);
    }
}
