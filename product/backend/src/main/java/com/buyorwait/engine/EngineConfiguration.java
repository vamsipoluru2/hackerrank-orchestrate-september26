package com.buyorwait.engine;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(EngineProperties.class)
public class EngineConfiguration {
    @Bean
    @ConditionalOnProperty(prefix = "app.engine", name = "enabled", havingValue = "true")
    EngineClient engineClient(EngineProperties properties) { return new EngineClient(properties); }
}
