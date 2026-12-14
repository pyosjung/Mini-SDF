package com.minisdf.mes.config;

import java.time.Clock;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
@EnableConfigurationProperties(MesProperties.class)
public class AppConfig {

    /** 지금 시각 (UTC). test에서 바꿀 수 있게 bean으로 둔다. */
    @Bean
    Clock clock() {
        return Clock.systemUTC();
    }
}
