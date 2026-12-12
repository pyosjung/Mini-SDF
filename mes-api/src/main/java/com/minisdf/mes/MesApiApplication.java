package com.minisdf.mes;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/** MES API: 생산 계획·작업지시·차 1대 단위 투입 순서·실적·불량·비가동 (docs/spec.md §6). */
@SpringBootApplication
public class MesApiApplication {

    public static void main(String[] args) {
        SpringApplication.run(MesApiApplication.class, args);
    }
}
