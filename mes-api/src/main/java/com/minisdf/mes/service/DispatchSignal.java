package com.minisdf.mes.service;

/** "dispatch를 다시 발행해야 한다" 표시. commit 뒤에만 부른다 (spec §6 dispatch 발행 thread, D-28). */
public interface DispatchSignal {

    void request();
}
