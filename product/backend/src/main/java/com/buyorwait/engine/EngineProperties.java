package com.buyorwait.engine;

import java.net.URI;
import java.time.Duration;
import java.util.Set;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties("app.engine")
public class EngineProperties {
    private boolean enabled;
    private String baseUrl = "";
    private String token = "";
    private Duration connectTimeout = Duration.ofMillis(250);
    private Duration responseTimeout = Duration.ofSeconds(3);

    URI endpoint() {
        try {
            URI base = URI.create(baseUrl);
            boolean secure = "https".equals(base.getScheme());
            boolean local = "http".equals(base.getScheme()) &&
                    Set.of("127.0.0.1", "localhost", "[::1]", "::1").contains(base.getHost());
            if ((!secure && !local) || base.getHost() == null || base.getUserInfo() != null ||
                    base.getQuery() != null || base.getFragment() != null ||
                    !(base.getPath().isEmpty() || base.getPath().equals("/")) ||
                    base.getPort() == 0 || base.getPort() > 65535) throw new IllegalArgumentException();
            return base.resolve("/internal/engine/v1/decisions");
        } catch (RuntimeException exception) {
            throw new IllegalStateException("app.engine.base-url must be a private HTTP loopback or HTTPS origin.");
        }
    }
    void validate() {
        if (!enabled) throw new EngineClientException(EngineClientException.Kind.DISABLED);
        endpoint();
        if (token == null || !token.matches("[\\x21-\\x7E]{32,4096}")) {
            throw new IllegalStateException("app.engine.token must contain at least 32 non-whitespace ASCII characters.");
        }
        if (connectTimeout == null || connectTimeout.isZero() || connectTimeout.isNegative() ||
                connectTimeout.compareTo(Duration.ofSeconds(30)) > 0 || responseTimeout == null ||
                responseTimeout.isZero() || responseTimeout.isNegative() ||
                responseTimeout.compareTo(Duration.ofSeconds(60)) > 0 ||
                connectTimeout.compareTo(responseTimeout) > 0) {
            throw new IllegalStateException("app.engine timeouts must be positive, finite, and connect must not exceed response.");
        }
    }
    public boolean isEnabled() { return enabled; }
    public void setEnabled(boolean enabled) { this.enabled = enabled; }
    public String getBaseUrl() { return baseUrl; }
    public void setBaseUrl(String baseUrl) { this.baseUrl = baseUrl; }
    public String getToken() { return token; }
    public void setToken(String token) { this.token = token; }
    public Duration getConnectTimeout() { return connectTimeout; }
    public void setConnectTimeout(Duration connectTimeout) { this.connectTimeout = connectTimeout; }
    public Duration getResponseTimeout() { return responseTimeout; }
    public void setResponseTimeout(Duration responseTimeout) { this.responseTimeout = responseTimeout; }
    @Override public String toString() { return "EngineProperties[enabled=" + enabled + ", settings redacted]"; }
}
