package com.minisdf.mes.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * mes-api 설정 ({@code application.yml}의 {@code msdf.*}, 값은 환경변수에서).
 *
 * @param mqtt           MQTT 연결
 * @param sequenceWindow dispatch 목록에 담는 QUEUED 차 수 ({@code MES_SEQUENCE_WINDOW}, spec §2 dispatch)
 */
@ConfigurationProperties("msdf")
public record MesProperties(Mqtt mqtt, int sequenceWindow) {

    public MesProperties {
        if (sequenceWindow < 1) {
            throw new IllegalArgumentException("msdf.sequence-window must be >= 1: " + sequenceWindow);
        }
    }

    /**
     * @param enabled        false면 MQTT에 붙지 않는다 (DB만 쓰는 test)
     * @param url            broker 주소 ({@code tcp://host:port})
     * @param clientId       persistent session의 client ID (spec §6: {@code mes-api})
     * @param maxReconnectS  재연결 간격 상한 (초, {@code MES_MQTT_MAX_RECONNECT_S}, D-28)
     */
    public record Mqtt(boolean enabled, String url, String clientId, int maxReconnectS) {
    }
}
