package com.minisdf.mes.service;

/** 없는 계획·작업지시 (API에서 404). */
public class NotFoundException extends RuntimeException {

    public NotFoundException(String message) {
        super(message);
    }
}
