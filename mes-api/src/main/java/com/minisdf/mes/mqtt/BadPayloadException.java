package com.minisdf.mes.mqtt;

/** 다시 받아도 결과가 같은 잘못된 payload. 경고 log를 남기고 ack한다 (spec §6 처리 실패, D-28). */
public class BadPayloadException extends Exception {

    public BadPayloadException(String message) {
        super(message);
    }

    public BadPayloadException(String message, Throwable cause) {
        super(message, cause);
    }
}
