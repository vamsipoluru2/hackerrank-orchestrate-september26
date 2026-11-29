package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;

import com.buyorwait.finance.FinancialFactsDatabase;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

@EnabledIfEnvironmentVariable(named = "RUN_BROWSER_TOKEN_E2E", matches = "true")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "app.google.client-id=", "app.google.client-secret=", "app.auth.access-key=", "engine.enabled=false",
        "server.servlet.session.cookie.secure=false", "logging.level.root=WARN", "debug=false"})
@ActiveProfiles("local-preview")
class BrowserTokenPostgresTest {
    @DynamicPropertySource static void configure(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", FinancialFactsDatabase::url);
        registry.add("spring.datasource.username", FinancialFactsDatabase::user);
        registry.add("spring.datasource.password", FinancialFactsDatabase::password);
    }

    @LocalServerPort int port;
    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate database;

    @Test void passwordLoginAccessRefreshReuseAndRoleChangesUseTheRealDatabase() throws Exception {
        String email = "jwt-fixture-" + UUID.randomUUID() + "@example.invalid";
        String password = "Synthetic-" + UUID.randomUUID();
        var browser = new Browser();
        assertThat(browser.get("/api/auth/me").statusCode()).isEqualTo(403);
        assertThat(browser.post("/api/auth/register", Map.of("email", email, "password", password,
                "displayName", "JWT test"), true).statusCode()).isEqualTo(201);
        var hash = database.queryForObject("select password_hash from app_user where email=?", String.class, email);
        assertThat(new org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder().matches(password, hash)).isTrue();
        var login = browser.post("/api/auth/login", Map.of("email", email, "password", password), true);
        assertThat(login.statusCode()).isEqualTo(200);
        for (String name : java.util.List.of(BrowserTokens.ACCESS, BrowserTokens.REFRESH)) {
            var header = login.headers().allValues("Set-Cookie").stream()
                    .filter(value -> value.startsWith(name + "=")).findFirst().orElseThrow();
            assertThat(header.contains("HttpOnly") && header.contains("SameSite=Lax")).isTrue();
        }
        assertThat(browser.cookies).containsKeys(BrowserTokens.ACCESS, BrowserTokens.REFRESH);
        assertThat(browser.get("/api/auth/me").statusCode()).isEqualTo(200);
        assertThat(browser.get("/actuator/info").statusCode()).isEqualTo(403);
        database.update("update app_user set role='ADMIN' where email=?", email);
        assertThat(browser.get("/actuator/info").statusCode()).isEqualTo(200);

        String oldRefresh = browser.cookies.get(BrowserTokens.REFRESH);
        browser.cookies.remove(BrowserTokens.ACCESS);
        var expired = browser.get("/api/auth/me");
        assertThat(expired.statusCode()).isEqualTo(401);
        assertThat(expired.headers().firstValue("X-BOW-Refresh")).contains("required");
        assertThat(browser.post("/api/auth/refresh", null, false).statusCode()).isEqualTo(403);
        assertThat(browser.post("/api/auth/refresh", null, true).statusCode()).isEqualTo(204);
        assertThat(browser.cookies.get(BrowserTokens.REFRESH)).isNotEqualTo(oldRefresh);
        assertThat(browser.get("/api/auth/me").statusCode()).isEqualTo(200);

        String newAccess = browser.cookies.get(BrowserTokens.ACCESS);
        String newRefresh = browser.cookies.put(BrowserTokens.REFRESH, oldRefresh);
        assertThat(browser.post("/api/auth/refresh", null, true).statusCode()).isEqualTo(401);
        browser.cookies.put(BrowserTokens.ACCESS, newAccess);
        browser.cookies.put(BrowserTokens.REFRESH, newRefresh);
        assertThat(browser.get("/api/auth/me").statusCode()).isEqualTo(401);
    }

    @Test void fourthLoginEvictsOldestAndLogoutEndsOnlyItsOwnSession() throws Exception {
        String email = "session-fixture-" + UUID.randomUUID() + "@example.invalid";
        String password = "Synthetic-" + UUID.randomUUID();
        var credentials = Map.of("email", email, "password", password);
        var browsers = java.util.List.of(new Browser(), new Browser(), new Browser(), new Browser());
        assertThat(browsers.getFirst().post("/api/auth/register",
                Map.of("email", email, "password", password, "displayName", "Session test"), true).statusCode()).isEqualTo(201);
        for (Browser browser : browsers) {
            assertThat(browser.post("/api/auth/login", credentials, true).statusCode()).isEqualTo(200);
        }
        assertThat(browsers.getFirst().get("/api/auth/me").statusCode()).isEqualTo(401);
        for (Browser admitted : browsers.subList(1, 4)) {
            assertThat(admitted.get("/api/auth/me").statusCode()).isEqualTo(200);
        }
        var last = browsers.getLast();
        assertThat(last.post("/api/auth/logout", null, true).statusCode()).isEqualTo(200);
        assertThat(last.get("/api/auth/me").statusCode()).isEqualTo(403);
        assertThat(browsers.get(1).get("/api/auth/me").statusCode()).isEqualTo(200);
    }

    private final class Browser {
        private final Map<String, String> cookies = new HashMap<>();
        private final HttpClient client = HttpClient.newHttpClient();

        HttpResponse<String> get(String path) throws Exception {
            return send("GET", path, null, null);
        }

        HttpResponse<String> post(String path, Object body, boolean csrf) throws Exception {
            String token = csrf ? json.readTree(get("/api/auth/csrf").body()).path("token").asText() : null;
            return send("POST", path, body, token);
        }

        private HttpResponse<String> send(String method, String path, Object body, String csrf) throws Exception {
            var request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path))
                    .timeout(Duration.ofSeconds(15));
            var sent = cookies.entrySet().stream()
                    .filter(cookie -> !cookie.getKey().equals(BrowserTokens.REFRESH) || path.startsWith("/api/auth"))
                    .map(cookie -> cookie.getKey() + "=" + cookie.getValue()).collect(Collectors.joining("; "));
            if (!sent.isEmpty()) request.header("Cookie", sent);
            if (csrf != null) request.header("X-XSRF-TOKEN", csrf);
            if (body != null) request.header("Content-Type", "application/json");
            var response = client.send(request.method(method, body == null ? HttpRequest.BodyPublishers.noBody()
                    : HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body))).build(), HttpResponse.BodyHandlers.ofString());
            for (String header : response.headers().allValues("Set-Cookie")) {
                String[] pair = header.split(";", 2)[0].split("=", 2);
                if (pair[1].isEmpty()) cookies.remove(pair[0]);
                else cookies.put(pair[0], pair[1]);
            }
            return response;
        }
    }
}
