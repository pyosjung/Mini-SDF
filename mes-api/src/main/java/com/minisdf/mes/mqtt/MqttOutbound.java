package com.minisdf.mes.mqtt;

/** retained 발행 (QoS 1). 완료(PUBACK)까지 기다리고 실패하면 예외. */
public interface MqttOutbound {

    void publishRetained(String topic, String payload) throws Exception;
}
