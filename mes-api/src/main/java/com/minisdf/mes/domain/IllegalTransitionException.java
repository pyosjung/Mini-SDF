package com.minisdf.mes.domain;

/** 지금 상태에서 할 수 없는 운영자 명령 (API에서 409로 돌려준다). */
public class IllegalTransitionException extends RuntimeException {

    public IllegalTransitionException(String message) {
        super(message);
    }
}
