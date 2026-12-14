package com.minisdf.mes.config;

import java.time.Clock;
import java.time.Duration;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
@EnableConfigurationProperties(MesProperties.class)
public class AppConfig {

    /**
     * 지금 시각 (UTC). test에서 바꿀 수 있게 bean으로 둔다.
     * PostgreSQL {@code timestamptz}는 microsecond까지 저장하므로 시계도 microsecond로 자른다.
     * 그러지 않으면 API 응답(저장 전 entity 값)과 나중에 DB에서 읽은 값이 nanosecond 자리만큼 다르다.
     */
    @Bean
    Clock clock() {
        return Clock.tick(Clock.systemUTC(), Duration.ofNanos(1_000));
    }
}
