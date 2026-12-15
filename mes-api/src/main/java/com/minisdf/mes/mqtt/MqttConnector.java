package com.minisdf.mes.mqtt;

import com.minisdf.mes.config.MesProperties;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import org.eclipse.paho.client.mqttv3.IMqttDeliveryToken;
import org.eclipse.paho.client.mqttv3.MqttAsyncClient;
import org.eclipse.paho.client.mqttv3.MqttCallbackExtended;
import org.eclipse.paho.client.mqttv3.MqttConnectOptions;
import org.eclipse.paho.client.mqttv3.MqttException;
import org.eclipse.paho.client.mqttv3.MqttMessage;
import org.eclipse.paho.client.mqttv3.persist.MemoryPersistence;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

/**
 * MQTT 연결 (spec §6 MQTT 연결, D-25·D-28). Paho Java, persistent session, 수동 ack.
 *
 * <ul>
 *   <li>받은 message는 Paho callback thread 하나에서 받은 순서대로 {@link MessageHandler}가 처리하고, 정상으로 끝나야 ack한다.
 *   <li>처리 중 예외는 다시 던진다. Paho는 연결을 끊고(처리 대기열도 비운다), 자동 재연결 뒤 broker가 ack 안 된 message를
 *       순서대로 다시 보낸다.
 *   <li>연결할 때마다 다시 구독하고(broker 재시작으로 session이 사라졌을 수 있다), {@code online}을 발행하고, dispatch 발행을 표시한다.
 *   <li>LWT: 비정상으로 끊기면 broker가 {@code sys/connection/mes-api}에 {@code online: false}를 발행한다.
 * </ul>
 * 처음 연결은 broker가 아직 안 떴을 수 있어 직접 다시 시도한다 (Paho 자동 재연결은 한 번 연결된 뒤에만 동작한다).
 */
@Component
@ConditionalOnProperty(name = "msdf.mqtt.enabled", havingValue = "true", matchIfMissing = true)
public class MqttConnector implements SmartLifecycle, MqttOutbound {

    private static final Logger log = LoggerFactory.getLogger(MqttConnector.class);
    private static final int QOS = 1;
    private static final long WAIT_MS = 10_000;
    /** Paho 기본 미완료 발행 상한(10)보다 넉넉히. dispatch는 발행 thread 하나가 완료를 기다리며 보낸다. */
    private static final int MAX_INFLIGHT = 100;

    private final MesProperties.Mqtt props;
    private final MessageHandler handler;
    private final DispatchPublisher dispatch;
    private final Clock clock;

    private MqttAsyncClient client;
    private Thread connectThread;
    private volatile boolean running;

    public MqttConnector(MesProperties props, MessageHandler handler, DispatchPublisher dispatch, Clock clock) {
        this.props = props.mqtt();
        this.handler = handler;
        this.dispatch = dispatch;
        this.clock = clock;
    }

    @Override
    public void start() {
        try {
            client = new MqttAsyncClient(props.url(), props.clientId(), new MemoryPersistence());
        } catch (MqttException e) {
            throw new IllegalStateException("MQTT client: " + props.url(), e);
        }
        client.setCallback(new Callback());
        client.setManualAcks(true);
        running = true;
        dispatch.start(this);
        connectThread = new Thread(this::connectFirst, "mqtt-connect");
        connectThread.setDaemon(true);
        connectThread.start();
    }

    private MqttConnectOptions options() {
        MqttConnectOptions o = new MqttConnectOptions();
        o.setCleanSession(false);
        o.setAutomaticReconnect(true);
        o.setMaxReconnectDelay(props.maxReconnectS() * 1000);
        o.setKeepAliveInterval(30);
        o.setMaxInflight(MAX_INFLIGHT);
        // LWT의 ts는 접속 시각이다 (spec §2 connection payload)
        o.setWill(Topics.OWN_CONNECTION,
                Payloads.connection(props.clientId(), false, clock.instant()).getBytes(StandardCharsets.UTF_8),
                QOS, true);
        return o;
    }

    private void connectFirst() {
        long delayMs = 1000;
        while (running) {
            try {
                client.connect(options()).waitForCompletion(WAIT_MS);
                return;
            } catch (MqttException e) {
                log.warn("MQTT connect to {} failed, retrying in {} s: {}", props.url(), delayMs / 1000, e.toString());
            }
            try {
                Thread.sleep(delayMs);
            } catch (InterruptedException e) {
                return;
            }
            delayMs = Math.min(delayMs * 2, props.maxReconnectS() * 1000L);
        }
    }

    @Override
    public void publishRetained(String topic, String payload) throws MqttException {
        client.publish(topic, payload.getBytes(StandardCharsets.UTF_8), QOS, true).waitForCompletion(WAIT_MS);
    }

    @Override
    public void stop() {
        running = false;
        if (connectThread != null) {
            connectThread.interrupt();
        }
        dispatch.stop();
        if (client == null) {
            return;
        }
        try {
            if (client.isConnected()) {
                // 정상 종료: LWT 대신 직접 offline을 알린다
                publishRetained(Topics.OWN_CONNECTION, Payloads.connection(props.clientId(), false, clock.instant()));
                client.disconnect(WAIT_MS).waitForCompletion(WAIT_MS);
            }
            client.close(true);
        } catch (MqttException e) {
            log.warn("MQTT disconnect: {}", e.toString());
        }
    }

    @Override
    public boolean isRunning() {
        return running;
    }

    private final class Callback implements MqttCallbackExtended {

        @Override
        public void connectComplete(boolean reconnect, String serverUri) {
            log.info("MQTT {} to {}", reconnect ? "reconnected" : "connected", serverUri);
            try {
                String[] topics = Topics.SUBSCRIPTIONS.toArray(String[]::new);
                int[] qos = new int[topics.length];
                java.util.Arrays.fill(qos, QOS);
                client.subscribe(topics, qos);
                client.publish(Topics.OWN_CONNECTION,
                        Payloads.connection(props.clientId(), true, clock.instant()).getBytes(StandardCharsets.UTF_8),
                        QOS, true);
            } catch (MqttException e) {
                // 구독 실패는 연결 문제다. 끊기면 자동 재연결이 여기로 다시 온다
                log.error("MQTT subscribe/online after connect failed: {}", e.toString());
            }
            dispatch.request();
        }

        @Override
        public void connectionLost(Throwable cause) {
            log.warn("MQTT connection lost, reconnecting: {}", String.valueOf(cause));
        }

        @Override
        public void messageArrived(String topic, MqttMessage message) throws Exception {
            try {
                handler.handle(topic, message.getPayload());
            } catch (Exception e) {
                // ack하지 않고 던진다 → Paho가 연결을 끊고, 다시 연결하면 broker가 이 message부터 다시 보낸다
                log.error("processing {} failed, will receive it again after reconnect: {}", topic, e.toString());
                throw e;
            }
            client.messageArrivedComplete(message.getId(), message.getQos());
        }

        @Override
        public void deliveryComplete(IMqttDeliveryToken token) {
            // 발행 완료는 publishRetained가 기다린다
        }
    }
}
