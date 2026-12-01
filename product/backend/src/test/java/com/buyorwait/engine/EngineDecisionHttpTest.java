package com.buyorwait.engine;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.buyorwait.finance.FinancialFactsDatabase;
import com.buyorwait.security.VerificationMailer;
import com.buyorwait.user.UserRepository;
import com.fasterxml.jackson.databind.*;
import java.net.*;
import java.net.http.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.*;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

/** Real TCP -> Spring session/CSRF -> isolated PostgreSQL -> authenticated Python TCP.
 * Only outbound email delivery is replaced; production login/OTP code is unchanged. */
@EnabledIfEnvironmentVariable(named = "RUN_ENGINE_E2E", matches = "true")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "app.engine.enabled=true", "app.google.client-id=", "app.google.client-secret=",
        "spring.mail.username=", "spring.mail.password=", "debug=false", "logging.level.root=WARN"})
class EngineDecisionHttpTest {
    @DynamicPropertySource static void config(DynamicPropertyRegistry r) {
        r.add("spring.datasource.url", FinancialFactsDatabase::url); r.add("spring.datasource.username", FinancialFactsDatabase::user);
        r.add("spring.datasource.password", FinancialFactsDatabase::password);
        r.add("app.engine.base-url", () -> System.getenv("ENGINE_E2E_BASE_URL"));
        r.add("app.engine.token", () -> System.getenv("ENGINE_SERVICE_TOKEN"));
    }
    @LocalServerPort int port;
    @Autowired ObjectMapper json;
    @Autowired UserRepository users;
    @Autowired JdbcTemplate jdbc;
    @MockitoBean VerificationMailer mail;
    final Map<String, String> codes = new ConcurrentHashMap<>();
    final List<String> emails = new ArrayList<>();
    static final String FACTS = "/api/v1/financial-facts";
    static final String DECISIONS = "/api/v1/engine-decisions";
    @BeforeEach void deliveryCapture() {
        doAnswer(call -> { codes.put(call.getArgument(0), call.getArgument(1)); return null; }).when(mail).sendRegistrationOtp(anyString(), anyString());
        doAnswer(call -> { codes.put(call.getArgument(0), call.getArgument(1)); return null; }).when(mail).sendLoginOtp(anyString(), anyString());
    }
    @AfterEach void removeOnlySyntheticAccountsAndSessions() {
        for (String email : emails) {
            jdbc.update("delete from spring_session where principal_name=?", email);
            users.findByEmailIgnoreCase(email).ifPresent(users::delete);
        }
        codes.clear();
    }
    class Browser {
        final HttpClient http = HttpClient.newBuilder().cookieHandler(new CookieManager(null, CookiePolicy.ACCEPT_ALL))
                .connectTimeout(Duration.ofSeconds(2)).build();
        HttpResponse<String> request(String method, String path, Object body, boolean csrf) throws Exception {
            var builder = HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+path)).timeout(Duration.ofSeconds(10));
            if (csrf) {
                var token = request("GET", "/api/auth/csrf", null, false);
                assertThat(token.statusCode()).isEqualTo(200);
                builder.header("X-XSRF-TOKEN", json.readTree(token.body()).get("token").asText());
            }
            if (body == null) builder.method(method, HttpRequest.BodyPublishers.noBody());
            else builder.header("Content-Type", "application/json").method(method, HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body)));
            return http.send(builder.build(), HttpResponse.BodyHandlers.ofString());
        }
        JsonNode send(String method, String path, Object body, int expected) throws Exception {
            var response = request(method, path, body, !method.equals("GET"));
            assertThat(response.statusCode()).as("HTTP status for %s %s", method, path).isEqualTo(expected);
            return response.body().isBlank() ? null : json.readTree(response.body());
        }
    }
    Browser account() throws Exception {
        var browser = new Browser(); var email = "engine-http-"+UUID.randomUUID()+"@example.invalid"; emails.add(email);
        var password = "Synthetic-only-"+UUID.randomUUID();
        browser.send("POST", "/api/auth/register", Map.of("email", email, "password", password, "displayName", "Synthetic engine test"), 202);
        browser.send("POST", "/api/auth/verify-email/otp", Map.of("email", email, "code", codes.remove(email)), 200);
        browser.send("POST", "/api/auth/login", Map.of("email", email, "password", password), 202);
        browser.send("POST", "/api/auth/login/otp", Map.of("code", codes.remove(email)), 200);
        browser.send("GET", "/api/auth/me", null, 200);
        assertThat(jdbc.queryForObject("select count(*) from spring_session where principal_name=?", Long.class, email)).isPositive();
        return browser;
    }
    Map<String, Object> purchase(String amount) {
        return Map.of("itemName", "Synthetic HTTP purchase", "amount", amount, "requestDate", "2026-10-20", "desiredCompletionDate", "2026-11-19");
    }
    void profile(Browser browser, String balance) throws Exception {
        browser.send("PUT", FACTS+"/profile", Map.of("homeCurrency", "INR", "currentBalance", balance, "minimumReserve", "10000.00", "balanceAsOfDate", "2026-10-20", "balanceBasis", "settled_cash_excluding_unsettled_debits"), 200);
    }
    void event(Browser browser, boolean income) throws Exception {
        var date = income ? "2026-10-30" : "2026-10-21";
        var row = browser.send("POST", "/api/records", Map.of("kind", income ? "INCOME" : "BILL", "label", "Synthetic dated cash flow", "amount", "20000.00", "dueDate", date, "status", "UPCOMING", "flexible", false, "protectedExpense", false), 200);
        var facts = new HashMap<String, Object>(Map.of("settlementDate", date, "currency", "INR", "cashState", "scheduled", "confirmation", "confirmed", "includedInOpeningBalance", false));
        if (income) facts.put("incomeKind", "salary");
        browser.send("PUT", FACTS+"/records/"+row.get("id").asLong(), facts, 200);
    }
    Map<String, Object> entry(int number, String currency) {
        return Map.of("record", Map.of("kind", "BILL", "label", "Page test bill " + number,
                        "amount", "10.00", "dueDate", "2026-10-25", "status", "UPCOMING",
                        "flexible", false, "protectedExpense", true),
                "facts", Map.of("settlementDate", "2026-10-25", "currency", currency, "cashState", "scheduled",
                        "confirmation", "confirmed", "includedInOpeningBalance", false));
    }

    @Test void recordPagesSearchTheWholeOwnerCollectionAndEditAtomically() throws Exception {
        Browser owner = account(), outsider = account();
        profile(owner, "50000.00");
        profile(outsider, "50000.00");
        long last = 0;
        for (int n = 1; n <= 25; n++) {
            var row = owner.send("POST", FACTS + "/records", entry(n, "INR"), 201);
            assertThat(row.get("protectedExpense").asBoolean()).isTrue();
            last = row.get("id").asLong();
        }
        var first = owner.send("GET", FACTS + "/records/page", null, 200);
        assertThat(first.get("items").size()).isEqualTo(12);
        assertThat(first.get("totalElements").asLong()).isEqualTo(25);
        assertThat(first.get("totalPages").asInt()).isEqualTo(3);
        assertThat(first.get("hasNext").asBoolean()).isTrue();
        var finalPage = owner.send("GET", FACTS + "/records/page?page=2", null, 200);
        assertThat(finalPage.get("items").size()).isEqualTo(1);
        assertThat(finalPage.at("/items/0/id").asLong()).isEqualTo(last);
        assertThat(finalPage.get("hasPrevious").asBoolean()).isTrue();
        var search = owner.send("GET", FACTS + "/records/page?q=25&kind=BILL&status=UPCOMING", null, 200);
        assertThat(search.at("/items/0/id").asLong()).isEqualTo(last);
        assertThat(owner.send("GET", FACTS + "/records/summary", null, 200).at("/upcoming/0/amount").asText()).isEqualTo("250.00");
        assertThat(outsider.send("GET", FACTS + "/records/page", null, 200).get("totalElements").asLong()).isZero();
        outsider.send("GET", FACTS + "/records/" + last, null, 404);
        outsider.send("PUT", FACTS + "/records/" + last + "/entry", entry(99, "INR"), 404);
        owner.send("PUT", FACTS + "/records/" + last + "/entry", entry(99, "USD"), 400);
        assertThat(owner.send("GET", FACTS + "/records/" + last, null, 200).get("label").asText()).isEqualTo("Page test bill 25");
        assertThat(owner.send("PUT", FACTS + "/records/" + last + "/entry", entry(99, "INR"), 200).get("label").asText()).isEqualTo("Page test bill 99");
        owner.send("GET", FACTS + "/records/page?size=20", null, 400);
        owner.send("GET", FACTS + "/records/page?sort=unrecognized", null, 400);
    }

    @Test void realHttpSessionCsrfEngineAndPersistenceAreIsolatedAndHistorical() throws Exception {
        Browser a = account(), b = account();
        var incomplete = a.send("POST", DECISIONS, purchase("15000.00"), 422);
        assertThat(incomplete.get("outcome").asText()).isEqualTo("inputs_incomplete");
        profile(a, "50000.00"); event(a, false); event(a, true);
        a.send("PUT", FACTS+"/coverage", Map.of("expectedDebitsCompleteThrough", "2027-01-18", "confirmedByUser", true), 400);
        a.send("PUT", FACTS+"/coverage", Map.of("expectedDebitsCompleteThrough", "2027-01-18", "confirmedByUser", true,
                "weeklyEssentialAllowance", "0.00"), 200);
        assertThat(a.request("POST", DECISIONS, purchase("15000.00"), false).statusCode()).isEqualTo(403);
        String firstId = null;
        String[] amounts = {"15000.00", "25000.00", "100000.00"};
        String[] expected = {"affordable_now", "affordable_later", "not_affordable"};
        for (int index=0; index<amounts.length; index++) {
            var body = a.send("POST", DECISIONS, purchase(amounts[index]), 201);
            assertThat(body.at("/decision/summary/result/decision/affordability_status").asText()).isEqualTo(expected[index]);
            assertThat(body.at("/decision/snapshot/purchase/requested_amount").asText()).isEqualTo(amounts[index]);
            if (index == 1) assertThat(body.at("/decision/summary/result/decision/earliest_date_for_full_payment").asText()).isEqualTo("2026-10-30");
            if (firstId == null) firstId = body.at("/decision/summary/id").asText();
            System.out.println("Synthetic real HTTP Java -> Python: HTTP 201 / "+expected[index]);
        }
        assertThat(a.send("GET", FACTS+"/profile", null, 200).get("currentBalance").asText()).isEqualTo("50000.00");
        assertThat(a.send("GET", DECISIONS, null, 200).size()).isEqualTo(3);
        assertThat(b.send("GET", DECISIONS, null, 200).size()).isZero();
        var paged = a.send("GET", DECISIONS + "/page?q=synthetic&status=affordable_later", null, 200);
        assertThat(paged.get("totalElements").asLong()).isEqualTo(1);
        assertThat(paged.at("/items/0/result/decision/affordability_status").asText()).isEqualTo("affordable_later");
        assertThat(b.send("GET", DECISIONS + "/page", null, 200).get("totalElements").asLong()).isZero();
        a.send("GET", DECISIONS + "/page?size=20", null, 400);
        b.send("GET", DECISIONS+"/"+firstId, null, 404);
        a.send("POST", "/api/decisions/check", Map.of("itemName", "Synthetic legacy check", "amount", "1.00"), 410);
        assertThat(a.send("GET", "/api/decisions", null, 200).size()).isZero();
        profile(a, "49999.99");
        var historical = a.send("GET", DECISIONS+"/"+firstId, null, 200);
        assertThat(historical.at("/snapshot/profile/current_available_balance").asText()).isEqualTo("50000.00");
        assertThat(a.send("GET", DECISIONS, null, 200).size()).isEqualTo(3);
        a.send("POST", "/api/auth/logout", null, 200);
        assertThat(a.request("GET", DECISIONS, null, false).statusCode()).isEqualTo(403);
        b.send("POST", "/api/auth/logout", null, 200);
        System.out.println("Synthetic real HTTP: incomplete 422; CSRF 403; foreign detail 404; own history 3; foreign history 0; logout access 403. No payments or real email.");
    }
}
