package com.minisdf.mes.mqtt;

import com.minisdf.mes.service.DispatchQuery;
import com.minisdf.mes.service.DispatchSignal;
import java.time.Clock;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * dispatch 발행 thread (spec §6 MQTT 연결, D-28).
 *
 * <p>처리 thread는 commit 뒤 {@link #request()}로 표시만 한다. 이 thread가 표시를 보면 지우고, 그때의 DB 목록을 읽어
 * 발행한다. 표시가 여러 번 쌓여도 한 번 발행한다 (dispatch는 상태라 마지막 목록만 뜻이 있다).
 * 읽기·발행이 실패하면 표시를 되살리고 {@link #RETRY_MS} 뒤 다시 한다.
 */
@Component
public class DispatchPublisher implements DispatchSignal {

    private static final Logger log = LoggerFactory.getLogger(DispatchPublisher.class);
    static final long RETRY_MS = 1000;

    private final DispatchQuery query;
    private final Clock clock;
    private final Object lock = new Object();
    private boolean dirty;
    private Thread thread;
    private volatile boolean running;

    public DispatchPublisher(DispatchQuery query, Clock clock) {
        this.query = query;
        this.clock = clock;
    }

    @Override
    public void request() {
        synchronized (lock) {
            dirty = true;
            lock.notifyAll();
        }
    }

    boolean isRequested() {
        synchronized (lock) {
            return dirty;
        }
    }

    /**
     * 표시가 있으면 한 번 발행한다. 발행했으면 true, 표시가 없었으면 false.
     * 실패하면 표시를 되살리고 예외를 던진다.
     */
    boolean publishOnce(MqttOutbound out) throws Exception {
        synchronized (lock) {
            if (!dirty) {
                return false;
            }
            // 읽기 전에 지운다: 읽는 사이 새 commit이 표시하면 다음 차례에 한 번 더 발행한다
            dirty = false;
        }
        try {
            DispatchQuery.Sequence seq = query.current();
            out.publishRetained(Topics.DISPATCH, Payloads.dispatch(clock.instant(), seq.bootId(), seq.units()));
            log.info("dispatch published: boot {}, {} units", seq.bootId(), seq.units().size());
            return true;
        } catch (Exception e) {
            synchronized (lock) {
                dirty = true;
            }
            throw e;
        }
    }

    /** 발행 thread를 시작한다 (MQTT 연결과 함께). */
    public synchronized void start(MqttOutbound out) {
        if (thread != null) {
            return;
        }
        running = true;
        thread = new Thread(() -> loop(out), "dispatch-publisher");
        thread.setDaemon(true);
        thread.start();
    }

    public synchronized void stop() {
        running = false;
        if (thread != null) {
            thread.interrupt();
            try {
                thread.join(2000);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            thread = null;
        }
    }

    private void loop(MqttOutbound out) {
        while (running) {
            try {
                synchronized (lock) {
                    while (!dirty && running) {
                        lock.wait(RETRY_MS);
                    }
                }
                publishOnce(out);
            } catch (InterruptedException e) {
                return;
            } catch (Exception e) {
                log.warn("dispatch publish failed, retrying in {} ms: {}", RETRY_MS, e.toString());
                try {
                    Thread.sleep(RETRY_MS);
                } catch (InterruptedException ie) {
                    return;
                }
            }
        }
    }
}
