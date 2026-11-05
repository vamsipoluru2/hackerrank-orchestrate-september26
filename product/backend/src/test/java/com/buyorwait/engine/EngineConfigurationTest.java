package com.buyorwait.engine;

import static com.buyorwait.engine.EngineFixtures.*;
import static org.assertj.core.api.Assertions.*;

import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

class EngineConfigurationTest {
    private final ApplicationContextRunner context = new ApplicationContextRunner()
            .withUserConfiguration(EngineConfiguration.class);

    @Test void disabledByDefaultNeedsNoEngineSettingsOrService() {
        context.run(app -> { assertThat(app).hasNotFailed(); assertThat(app).doesNotHaveBean(EngineClient.class); });
    }
    @Test void enabledMissingOriginFailsClearly() {
        context.withPropertyValues("app.engine.enabled=true").run(app ->
                assertThat(app.getStartupFailure()).hasRootCauseMessage(
                        "app.engine.base-url must be a private HTTP loopback or HTTPS origin."));
    }
    @Test void enabledMissingCredentialFailsClearly() {
        context.withPropertyValues("app.engine.enabled=true", "app.engine.base-url=http://127.0.0.1:8091")
                .run(app -> assertThat(app.getStartupFailure()).hasRootCauseMessage(
                        "app.engine.token must contain at least 32 non-whitespace ASCII characters."));
    }
    @Test void enabledValidSettingsCreateClientWithoutCallingService() {
        context.withPropertyValues("app.engine.enabled=true", "app.engine.base-url=http://127.0.0.1:8091",
                "app.engine.token=" + TEST_TOKEN).run(app -> {
            assertThat(app).hasNotFailed(); assertThat(app).hasSingleBean(EngineClient.class);
            EngineProperties properties = app.getBean(EngineProperties.class);
            assertThat(properties.getConnectTimeout()).isEqualTo(Duration.ofMillis(250));
            assertThat(properties.getResponseTimeout()).isEqualTo(Duration.ofSeconds(3));
            assertThat(properties.toString().contains(TEST_TOKEN)).isFalse();
            assertThat(app.getBean(EngineClient.class).toString().contains(TEST_TOKEN)).isFalse();
        });
    }
    @Test void rejectsNonprivateHttpAndOriginsContainingPathsCredentialsOrQueries() {
        for (String origin : List.of("http://example.com", "http://127.0.0.1/path", "http://user:password@127.0.0.1",
                "http://127.0.0.1?token=ignored", "http://127.0.0.1#ignored", "file:///tmp", "not a URI")) {
            assertThatThrownBy(() -> new EngineClient(properties(origin))).isInstanceOf(IllegalStateException.class)
                    .hasMessage("app.engine.base-url must be a private HTTP loopback or HTTPS origin.");
        }
    }
    @Test void rejectsWeakSecretsAndNonfiniteOrInvalidTimeoutConfiguration() {
        EngineProperties properties = properties("http://127.0.0.1:8091");
        for (String token : List.of("", "short", "contains spaces ".repeat(3))) {
            properties.setToken(token);
            assertThatThrownBy(() -> new EngineClient(properties)).isInstanceOf(IllegalStateException.class);
        }
        properties.setToken(TEST_TOKEN);
        for (Duration timeout : List.of(Duration.ZERO, Duration.ofSeconds(-1), Duration.ofMinutes(10))) {
            properties.setResponseTimeout(timeout);
            assertThatThrownBy(() -> new EngineClient(properties)).isInstanceOf(IllegalStateException.class);
        }
    }
}
