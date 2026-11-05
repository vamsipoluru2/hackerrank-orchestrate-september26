package com.buyorwait.engine;

import static com.buyorwait.engine.EngineContracts.*;

import java.time.Instant;
import java.time.LocalDate;
import java.util.List;

final class EngineFixtures {
    static final LocalDate DAY = LocalDate.of(2026, 10, 19);
    // Deliberately fake test credential, never used for a real account/provider.
    static final String TEST_TOKEN = "synthetic-java-engine-test-credential-000000";

    static Snapshot snapshot() {
        return new Snapshot("1.0", "structured_full_payment_v1", "request-java-synthetic", "snapshot-java-synthetic",
                "subject-java-synthetic", Instant.parse("2026-10-19T10:00:00Z"),
                new Profile("INR", Money.of("50000.00"), Money.of("10000.00"), DAY,
                        "settled_cash_excluding_unsettled_debits"),
                new Coverage(DAY.plusDays(90), true, false, null),
                List.of(new Event("expense-1", "Synthetic expense", "debit", Money.of("20000.00"), "INR",
                        DAY.plusDays(6), "scheduled", "confirmed", false, null)),
                new Purchase("Synthetic purchase", DAY, Money.of("15000.00"), DAY.plusDays(30)));
    }
    static Snapshot withProfile(Snapshot input, Profile profile) {
        return new Snapshot(input.schemaVersion(), input.capability(), input.requestId(), input.snapshotId(),
                input.subjectRef(), input.assembledAt(), profile, input.coverage(), input.events(), input.purchase());
    }
    static Profile profile(String balance) {
        return new Profile("INR", balance == null ? null : Money.of(balance), Money.of("10000.00"), DAY,
                "settled_cash_excluding_unsettled_debits");
    }
    static EngineProperties properties(String origin) {
        EngineProperties properties = new EngineProperties();
        properties.setEnabled(true);
        properties.setBaseUrl(origin);
        properties.setToken(TEST_TOKEN);
        return properties;
    }
    static Response completed(String status) {
        boolean now = status.equals("now");
        boolean later = status.equals("later");
        LocalDate paymentDate = now ? DAY : DAY.plusDays(10);
        Decision decision = new Decision("INR", Money.of(now ? "15000.00" : "10000.00"),
                now ? Affordability.AFFORDABLE_NOW : later ? Affordability.AFFORDABLE_LATER : Affordability.NOT_AFFORDABLE,
                now ? Method.FULL_PAYMENT : later ? Method.WAIT : Method.NOT_RECOMMENDED,
                now || later ? List.of(new Payment(paymentDate, Money.of("15000.00"))) : List.of(),
                now || later ? paymentDate : null, List.of(), now || later, "Synthetic deterministic explanation.");
        return new Response("1.0", "structured-v1.1.0", snapshot().requestId(), snapshot().snapshotId(), Outcome.COMPLETED,
                DAY.plusDays(90), decision, List.of("supplied_data_only", "no_recurrence_inference", "full_payment_only"),
                List.of("same_day_debits_before_credits"), new Normalization(Money.of("50000.00"), List.of(), List.of()), null);
    }
    static Response problem(Outcome outcome, String code, boolean correlated, boolean fields) {
        return new Response("1.0", null, correlated ? snapshot().requestId() : null,
                correlated ? snapshot().snapshotId() : null, outcome, null, null, null, null, null,
                new Problem(code, "Synthetic safe error message.", fields ?
                        List.of(new FieldIssue("profile.current_available_balance", "required")) : null));
    }
}
