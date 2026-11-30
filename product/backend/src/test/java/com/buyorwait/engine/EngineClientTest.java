package com.buyorwait.engine;

import static com.buyorwait.engine.EngineClientException.Kind.*;
import static com.buyorwait.engine.EngineContracts.*;
import static com.buyorwait.engine.EngineFixtures.*;
import static org.assertj.core.api.Assertions.*;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Consumer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class EngineClientTest {
    private HttpServer server;
    private ExecutorService executor;
    private EngineClient client;
    private volatile int status = 200;
    private volatile String body;
    private volatile String media = "application/json";
    private volatile long delayBeforeHeaders;
    private volatile long delayAfterHeaders;
    private final AtomicInteger calls = new AtomicInteger();
    private final AtomicReference<String> sentBody = new AtomicReference<>();
    private final AtomicReference<String> authorization = new AtomicReference<>();
    private final AtomicReference<String> cookie = new AtomicReference<>();
    private final AtomicReference<String> csrf = new AtomicReference<>();
    private final AtomicReference<String> method = new AtomicReference<>();
    private final AtomicReference<String> path = new AtomicReference<>();

    @BeforeEach void start() throws Exception {
        body = EngineClient.mapper().writeValueAsString(completed("now"));
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        executor = Executors.newCachedThreadPool();
        server.setExecutor(executor);
        server.createContext("/", this::respond);
        server.start();
        client = new EngineClient(properties(origin()));
    }
    private String origin() { return "http://127.0.0.1:" + server.getAddress().getPort(); }
    private void respond(HttpExchange exchange) throws IOException {
        try (exchange) {
            calls.incrementAndGet();
            authorization.set(exchange.getRequestHeaders().getFirst("Authorization"));
            cookie.set(exchange.getRequestHeaders().getFirst("Cookie"));
            csrf.set(exchange.getRequestHeaders().getFirst("X-XSRF-TOKEN"));
            method.set(exchange.getRequestMethod()); path.set(exchange.getRequestURI().getPath());
            sentBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            pause(delayBeforeHeaders);
            exchange.getResponseHeaders().set("Content-Type", media);
            if (status == 302) exchange.getResponseHeaders().set("Location", origin() + "/redirect-target");
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(status, bytes.length);
            pause(delayAfterHeaders);
            exchange.getResponseBody().write(bytes);
        }
    }
    private static void pause(long milliseconds) {
        try { Thread.sleep(milliseconds); }
        catch (InterruptedException exception) { Thread.currentThread().interrupt(); }
    }
    @AfterEach void stop() {
        if (client != null) client.close();
        if (server != null) server.stop(0);
        if (executor != null) executor.shutdownNow();
    }
    private void error(int httpStatus, Outcome outcome, String code, boolean correlated, boolean fields) throws Exception {
        status = httpStatus;
        body = EngineClient.mapper().writeValueAsString(problem(outcome, code, correlated, fields));
    }
    private void failure(EngineClientException.Kind kind) {
        assertThatThrownBy(() -> client.evaluate(snapshot())).isInstanceOfSatisfying(EngineClientException.class,
                exception -> {
                    assertThat(exception.kind()).isEqualTo(kind);
                    assertThat(exception.getCause()).isNull();
                    assertThat(exception.getMessage().contains(TEST_TOKEN)).isFalse();
                    assertThat(exception.getMessage()).doesNotContain("SENSITIVE-SENTINEL");
                });
    }
    private void mutate(Consumer<ObjectNode> mutation) throws Exception {
        ObjectNode value = (ObjectNode) EngineClient.mapper().valueToTree(completed("now"));
        mutation.accept(value);
        body = EngineClient.mapper().writeValueAsString(value);
    }

    @Test void acceptsVerifiedOfflineFallbackButRejectsClaimOfAiSuccess() throws Exception {
        mutate(root -> {
            root.withArray("warnings").add("ai_plan_unavailable");
            root.putObject("planner").put("choice", "earliest")
                    .put("payment_date", snapshot().purchase().requestDate().toString())
                    .put("source", "offline");
        });
        assertThat(client.evaluate(snapshot()).planner().source()).isEqualTo("offline");
        mutate(root -> {
            root.withArray("warnings").add("ai_plan_unavailable");
            root.putObject("planner").put("choice", "earliest")
                    .put("payment_date", snapshot().purchase().requestDate().toString())
                    .put("source", "llm");
        });
        failure(INVALID_RESPONSE);
    }

    @Test void readsNowLaterAndNotAffordableDecisions() throws Exception {
        for (String value : List.of("now", "later", "not")) {
            body = EngineClient.mapper().writeValueAsString(completed(value));
            assertThat(client.evaluate(snapshot())).isEqualTo(completed(value));
        }
        assertThat(calls).hasValue(3);
    }
    @Test void sendsPreciseDecimalStringsIsoDatesAndOnlyServiceAuthorization() throws Exception {
        Snapshot input = withProfile(snapshot(), profile("99999999999999999.99"));
        client.evaluate(input);
        var json = EngineClient.mapper().readTree(sentBody.get());
        assertThat(json.at("/profile/current_available_balance").isTextual()).isTrue();
        assertThat(json.at("/profile/current_available_balance").textValue()).isEqualTo("99999999999999999.99");
        assertThat(json.at("/purchase/request_date").textValue()).isEqualTo("2026-10-19");
        assertThat(json.get("assembled_at").textValue()).isEqualTo("2026-10-19T10:00:00Z");
        assertThat(authorization.get().equals("Bearer " + TEST_TOKEN)).isTrue();
        assertThat(sentBody.get().contains(TEST_TOKEN)).isFalse();
        assertThat(cookie.get()).isNull(); assertThat(csrf.get()).isNull();
        assertThat(method.get()).isEqualTo("POST");
        assertThat(path.get()).isEqualTo("/internal/engine/v1/decisions");
    }
    @Test void retainsExactCentsFromResponse() throws Exception {
        Snapshot base = snapshot();
        Snapshot input = new Snapshot(base.schemaVersion(), base.capability(), base.requestId(), base.snapshotId(),
                base.subjectRef(), base.assembledAt(), base.profile(), base.coverage(), base.events(),
                new Purchase("Synthetic", DAY, Money.of("15000.01"), DAY.plusDays(30)));
        mutate(root -> {
            ((ObjectNode) root.get("decision")).put("amount_safe_to_pay", "15000.01");
            ((ObjectNode) root.at("/decision/payment_plan/0")).put("amount", "15000.01");
        });
        assertThat(client.evaluate(input).decision().amountSafeToPay().value().toPlainString()).isEqualTo("15000.01");
    }
    @Test void incomingMoneyRetainsPrecisionBeyondBinaryFloatRange() throws Exception {
        Snapshot base = snapshot();
        String maximum = "99999999999999999.99";
        Snapshot input = new Snapshot(base.schemaVersion(), base.capability(), base.requestId(), base.snapshotId(),
                base.subjectRef(), base.assembledAt(), new Profile("INR", Money.of(maximum), Money.of("0.00"), DAY,
                base.profile().balanceBasis()), base.coverage(), List.of(),
                new Purchase("Synthetic large exact amount", DAY, Money.of(maximum), DAY.plusDays(30)));
        mutate(root -> {
            ((ObjectNode) root.get("decision")).put("amount_safe_to_pay", maximum);
            ((ObjectNode) root.at("/decision/payment_plan/0")).put("amount", maximum);
            ((ObjectNode) root.get("normalization")).put("effective_opening_balance", maximum);
        });
        assertThat(client.evaluate(input).decision().amountSafeToPay().value().toPlainString()).isEqualTo(maximum);
    }
    @Test void acceptsLateCapacityOnlyWithoutPaymentInstructions() throws Exception {
        Snapshot base = snapshot();
        Snapshot input = new Snapshot(base.schemaVersion(), base.capability(), base.requestId(), base.snapshotId(),
                base.subjectRef(), base.assembledAt(), base.profile(), base.coverage(), base.events(),
                new Purchase("Synthetic late purchase", DAY, Money.of("15000.00"), DAY.plusDays(1)));
        ObjectNode value = (ObjectNode) EngineClient.mapper().valueToTree(completed("later"));
        ObjectNode decision = (ObjectNode) value.get("decision");
        decision.put("completes_by_deadline", false);
        ((com.fasterxml.jackson.databind.node.ArrayNode) value.get("warnings")).add("desired_completion_date_not_met");
        body = EngineClient.mapper().writeValueAsString(value);
        assertThatThrownBy(() -> client.evaluate(input)).isInstanceOfSatisfying(
                EngineClientException.class, ex -> assertThat(ex.kind()).isEqualTo(INVALID_RESPONSE));

        decision.put("recommended_payment_method", "not_recommended");
        decision.putArray("payment_plan");
        body = EngineClient.mapper().writeValueAsString(value);
        Decision advisory = client.evaluate(input).decision();
        assertThat(advisory.completesByDeadline()).isFalse();
        assertThat(advisory.paymentPlan()).isEmpty();
        assertThat(advisory.earliestDateForFullPayment()).isAfter(input.purchase().desiredCompletionDate());
    }
    @Test void returnsIncompleteAndInvalidInputsWithoutDecisions() throws Exception {
        error(422, Outcome.INPUTS_INCOMPLETE, "inputs_incomplete", true, true);
        Response result = client.evaluate(snapshot());
        assertThat(result.outcome()).isEqualTo(Outcome.INPUTS_INCOMPLETE);
        assertThat(result.decision()).isNull();
        error(400, Outcome.INVALID_INPUT, "invalid_input", true, true);
        assertThat(client.evaluate(snapshot()).outcome()).isEqualTo(Outcome.INVALID_INPUT);
    }
    @Test void returnsUnsupportedCapabilityWithoutDecision() throws Exception {
        error(422, Outcome.UNSUPPORTED_CAPABILITY, "unsupported_capability", true, true);
        assertThat(client.evaluate(snapshot()).outcome()).isEqualTo(Outcome.UNSUPPORTED_CAPABILITY);
    }
    @Test void acceptsDocumentedUncorrelatedTransportInputErrors() throws Exception {
        for (String spec : List.of("400:invalid_json", "413:request_too_large", "413:event_limit_exceeded", "415:unsupported_media_type")) {
            String[] parts = spec.split(":");
            error(Integer.parseInt(parts[0]), Outcome.INVALID_INPUT, parts[1], false, false);
            assertThat(client.evaluate(snapshot()).outcome()).isEqualTo(Outcome.INVALID_INPUT);
        }
    }
    @Test void distinguishesRemoteServiceFailuresWithoutRetriesOrSensitiveDetails() throws Exception {
        String[] cases = {"401:service_unauthorized", "503:engine_busy", "503:engine_unconfigured",
                "503:engine_unavailable", "504:engine_timeout", "500:engine_internal_error"};
        EngineClientException.Kind[] kinds = {AUTHENTICATION, CAPACITY_EXHAUSTED, SERVICE_UNCONFIGURED,
                UNAVAILABLE, REMOTE_TIMEOUT, ENGINE_FAILURE};
        for (int i = 0; i < cases.length; i++) {
            String[] parts = cases[i].split(":");
            error(Integer.parseInt(parts[0]), Outcome.SERVICE_ERROR, parts[1], false, false);
            body = body.replace("Synthetic safe error message.", "SENSITIVE-SENTINEL");
            failure(kinds[i]);
        }
        assertThat(calls).hasValue(cases.length);
    }
    @Test void connectionFailureIsUnavailable() throws Exception {
        int port;
        try (ServerSocket socket = new ServerSocket(0, 1, java.net.InetAddress.getByName("127.0.0.1"))) { port = socket.getLocalPort(); }
        client.close(); client = new EngineClient(properties("http://127.0.0.1:" + port));
        failure(UNAVAILABLE);
        assertThat(calls).hasValue(0);
    }
    private void shortDeadline() {
        client.close();
        EngineProperties properties = properties(origin());
        properties.setConnectTimeout(Duration.ofMillis(100));
        properties.setResponseTimeout(Duration.ofMillis(300));
        client = new EngineClient(properties);
    }
    @Test void timesOutWaitingForHeaders() {
        delayBeforeHeaders = 1000;
        shortDeadline(); failure(RESPONSE_TIMEOUT);
        assertThat(calls).hasValue(1);
    }
    @Test void deadlineAlsoCoversStalledResponseBody() {
        delayAfterHeaders = 1000;
        shortDeadline(); failure(RESPONSE_TIMEOUT);
        assertThat(calls).hasValue(1);
    }
    @Test void doesNotFollowRedirectsOrForwardCredential() {
        status = 302; failure(INVALID_RESPONSE);
        assertThat(calls).hasValue(1);
    }
    @Test void rejectsMalformedJsonDuplicateKeysTrailingDataAndNonfiniteValues() {
        for (String invalid : List.of("not JSON", "{}{}", "{\"decision\":null,\"decision\":null}",
                "{\"decision\":null,\"number\":NaN}")) {
            body = invalid; failure(INVALID_RESPONSE);
        }
    }
    @Test void rejectsNonJsonAndOversizedResponseBodies() {
        media = "text/html"; body = "<html>SENSITIVE-SENTINEL</html>"; failure(INVALID_RESPONSE);
        media = "application/json"; body = " ".repeat(EngineClient.MAX_RESPONSE_BYTES + 1); failure(INVALID_RESPONSE);
    }
    @Test void rejectsUnsupportedVersionsAndCorrelationMismatches() throws Exception {
        for (String field : List.of("schema_version", "engine_version", "request_id", "snapshot_id")) {
            mutate(value -> value.put(field, "unexpected")); failure(INVALID_RESPONSE);
        }
    }
    @Test void rejectsNumericExponentialNonfiniteAndOverpreciseMoney() throws Exception {
        mutate(root -> ((ObjectNode) root.get("decision")).put("amount_safe_to_pay", 15000.0)); failure(INVALID_RESPONSE);
        for (String value : List.of("1e4", "NaN", "Infinity", "15000.001", "-0.01", "15000.01")) {
            mutate(root -> ((ObjectNode) root.get("decision")).put("amount_safe_to_pay", value)); failure(INVALID_RESPONSE);
        }
    }
    @Test void rejectsInconsistentMethodCurrencyPlanDatesAmountsAndDeadline() throws Exception {
        List<Consumer<ObjectNode>> corruptions = List.of(
            root -> ((ObjectNode) root.get("decision")).put("currency", "USD"),
            root -> ((ObjectNode) root.get("decision")).put("recommended_payment_method", "wait"),
            root -> ((ObjectNode) root.at("/decision/payment_plan/0")).put("amount", "1.00"),
            root -> ((ObjectNode) root.at("/decision/payment_plan/0")).put("date", "2026-10-20"),
            root -> ((ObjectNode) root.get("decision")).put("earliest_date_for_full_payment", "2026-10-20"),
            root -> ((ObjectNode) root.get("decision")).put("completes_by_deadline", false),
            root -> root.put("forecast_end_date", "2027-01-18"),
            root -> ((ObjectNode) root.get("decision")).put("affordability_status", "not_affordable")
        );
        for (Consumer<ObjectNode> corruption : corruptions) { mutate(corruption); failure(INVALID_RESPONSE); }
    }
    @Test void rejectsUnknownFieldsMissingStructureAndCoercedTypes() throws Exception {
        List<Consumer<ObjectNode>> corruptions = List.of(
            root -> root.put("unknown", "field"), root -> root.remove("decision"),
            root -> root.putNull("decision"), root -> root.remove("normalization"),
            root -> root.remove("limitations"), root -> root.remove("warnings"),
            root -> ((ObjectNode) root.get("decision")).put("completes_by_deadline", "true"),
            root -> ((ObjectNode) root.get("decision")).put("currency", 12),
            root -> ((ObjectNode) root.get("decision")).putArray("earliest_date_for_full_payment").add(2026).add(10).add(19)
        );
        for (Consumer<ObjectNode> corruption : corruptions) { mutate(corruption); failure(INVALID_RESPONSE); }
    }
    @Test void rejectsUnsentEventReferencesAndMissingOrderingDisclosure() throws Exception {
        mutate(root -> ((ObjectNode) root.get("normalization")).putArray("excluded_event_ids").add("another-user-event"));
        failure(INVALID_RESPONSE);
        mutate(root -> root.putArray("warnings")); failure(INVALID_RESPONSE);
    }
    @Test void rejectsErrorStatusOutcomeAndCorrelationInconsistencies() throws Exception {
        status = 422; failure(INVALID_RESPONSE);
        error(200, Outcome.INPUTS_INCOMPLETE, "inputs_incomplete", true, true); failure(INVALID_RESPONSE);
        error(422, Outcome.INPUTS_INCOMPLETE, "inputs_incomplete", false, true); failure(INVALID_RESPONSE);
        error(400, Outcome.INPUTS_INCOMPLETE, "inputs_incomplete", true, true); failure(INVALID_RESPONSE);
        error(503, Outcome.SERVICE_ERROR, "unrecognized_error", false, false); failure(INVALID_RESPONSE);
    }
    @Test void localInputBoundsFailBeforeNetwork() {
        assertThatThrownBy(() -> client.evaluate(null)).isInstanceOfSatisfying(EngineClientException.class,
                exception -> assertThat(exception.kind()).isEqualTo(INVALID_REQUEST));
        Snapshot original = snapshot();
        Snapshot tooMany = new Snapshot(original.schemaVersion(), original.capability(), original.requestId(), original.snapshotId(),
                original.subjectRef(), original.assembledAt(), original.profile(), original.coverage(),
                java.util.Collections.nCopies(1001, original.events().getFirst()), original.purchase());
        assertThatThrownBy(() -> client.evaluate(tooMany)).isInstanceOfSatisfying(EngineClientException.class,
                exception -> assertThat(exception.kind()).isEqualTo(INVALID_REQUEST));
        assertThat(calls).hasValue(0);
    }
}
