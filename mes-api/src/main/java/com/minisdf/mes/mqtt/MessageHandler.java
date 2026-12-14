package com.minisdf.mes.mqtt;

import com.minisdf.mes.domain.Disposition;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.service.ProductionService;
import java.nio.charset.StandardCharsets;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * 받은 message 1개를 처리한다. 정상으로 끝나면 호출하는 쪽이 ack한다.
 *
 * <p>잘못된 payload는 경고 log만 남기고 정상으로 끝난다 (다시 받아도 같으므로 ack해서 뒤를 막지 않는다).
 * DB 오류 등 그 밖의 예외는 그대로 던진다: 호출하는 쪽이 ack하지 않고 연결을 끊어 다시 받는다 (spec §6 처리 실패, D-28).
 */
@Component
public class MessageHandler {

    private static final Logger log = LoggerFactory.getLogger(MessageHandler.class);
    private static final int MAX_LOGGED_BYTES = 200;

    private final ProductionService service;

    public MessageHandler(ProductionService service) {
        this.service = service;
    }

    public void handle(String topic, byte[] payload) {
        try {
            switch (Topics.kindOf(topic)) {
                case LAUNCH -> logIfIgnored(topic, service.onLaunch(Payloads.launch(payload)));
                case UNIT -> logIfIgnored(topic, service.onUnitDone(Payloads.unit(payload)));
                case STATUS -> service.onStatus(Payloads.status(payload));
                case SIMULATOR_CONNECTION -> {
                    Optional<Events.SimulatorOnline> online = Payloads.simulatorConnection(payload);
                    if (online.isPresent()) {
                        service.onSimulatorOnline(online.get());
                    } else {
                        log.info("simulator offline");
                    }
                }
                case OTHER -> log.warn("message on unexpected topic {} ignored", topic);
            }
        } catch (BadPayloadException e) {
            log.warn("bad payload on {} ignored: {} ({})", topic, e.getMessage(), preview(payload));
        }
    }

    private static void logIfIgnored(String topic, Disposition d) {
        if (d != Disposition.APPLIED) {
            log.debug("{} on {}", d, topic);
        }
    }

    private static String preview(byte[] payload) {
        String s = new String(payload, StandardCharsets.UTF_8);
        return s.length() > MAX_LOGGED_BYTES ? s.substring(0, MAX_LOGGED_BYTES) + "..." : s;
    }
}
