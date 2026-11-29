package com.buyorwait.engine;

import static com.buyorwait.engine.EngineContracts.*;
import static com.buyorwait.finance.FinancialFactTypes.*;
import static com.buyorwait.finance.FinancialFactsRequests.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.buyorwait.finance.*;
import com.buyorwait.user.*;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import org.hibernate.resource.jdbc.spi.StatementInspector;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.orm.jpa.HibernatePropertiesCustomizer;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

@EnabledIfEnvironmentVariable(named = "RUN_FINANCIAL_POSTGRES_TESTS", matches = "true")
@SpringBootTest(properties = {"spring.jpa.hibernate.ddl-auto=validate", "app.engine.enabled=false",
        "app.google.client-id=", "app.google.client-secret=", "spring.mail.username=", "spring.mail.password=",
        "debug=false", "logging.level.root=WARN"})
@AutoConfigureMockMvc
@Import(FinancialFactsPostgresTest.ConsistencyConfiguration.class)
class FinancialFactsPostgresTest {
    private static final LocalDate DAY = LocalDate.of(2026, 10, 19);
    @DynamicPropertySource static void isolatedDatabase(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", FinancialFactsDatabase::url);
        registry.add("spring.datasource.username", FinancialFactsDatabase::user);
        registry.add("spring.datasource.password", FinancialFactsDatabase::password);
    }
    @Autowired UserRepository users;
    @Autowired FinancialRecordRepository records;
    @Autowired FinancialFactsService facts;
    @Autowired FinancialSnapshotAssembler assembler;
    @Autowired EngineDecisionStorage storage;
    @Autowired StoredEngineDecisionRepository stored;
    @Autowired MockMvc mvc;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactions;
    @Autowired QueryGate gate;
    @MockitoBean EngineClient engine; // Any accidental engine invocation fails verifyNoInteractions.
    private AppUser a, b;
    private Authentication auth(AppUser owner) { return new UsernamePasswordAuthenticationToken(owner.getEmail(), null); }
    private SnapshotInput purchase() { return new SnapshotInput("Synthetic purchase", Money.of("15000.00"), DAY, DAY.plusDays(30), null); }
    private ProfileInput profile(String balance) { return new ProfileInput("INR", Money.of(balance), Money.of("10000.00"), DAY, BALANCE_BASIS); }
    private void cover(AppUser owner) { facts.updateCoverage(auth(owner), new CoverageInput(DAY.plusDays(90), true, Money.of("0.00"))); }
    @BeforeEach void accounts() {
        a = users.saveAndFlush(new AppUser("facts-a-" + UUID.randomUUID() + "@example.invalid", "synthetic-unused-hash", "Private synthetic A"));
        b = users.saveAndFlush(new AppUser("facts-b-" + UUID.randomUUID() + "@example.invalid", "synthetic-unused-hash", "Private synthetic B"));
        a = facts.updateProfile(auth(a), profile("50000.00"));
        b = facts.updateProfile(auth(b), profile("50000.00"));
        cover(a); cover(b);
    }
    @AfterEach void onlyOwnRows() {
        gate.pending.set(null);
        verifyNoInteractions(engine);
        if (a != null) users.findById(a.getId()).ifPresent(users::delete);
        if (b != null) users.findById(b.getId()).ifPresent(users::delete);
    }
    private FinancialRecord event(AppUser owner, RecordKind kind, LocalDate date, CashState state,
                                  Confirmation confirmation, IncomeKind income) {
        FinancialRecord record = records.saveAndFlush(new FinancialRecord(owner, kind, "Private synthetic financial label",
                new BigDecimal("20000.01"), DAY.plusDays(25), RecordStatus.UPCOMING, false, true));
        facts.updateRecord(auth(owner), record.getId(), new RecordFactsInput(date, "INR", state, confirmation,
                income, state == CashState.SETTLED));
        return records.findById(record.getId()).orElseThrow();
    }

    @Test void realMappingsValidateAndSnapshotsAreOwnerScopedWithExactMoneyAndDatedSemantics() {
        FinancialRecord own = event(a, RecordKind.EXPENSE, DAY.minusDays(2), CashState.PENDING, Confirmation.CONFIRMED, null);
        event(b, RecordKind.EXPENSE, DAY.plusDays(2), CashState.SCHEDULED, Confirmation.CONFIRMED, null);
        cover(a);
        var prepared = assembler.assemble(auth(a), purchase());
        assertThat(prepared.ready()).isTrue();
        assertThat(prepared.snapshot().events()).hasSize(1);
        assertThat(prepared.snapshot().events().getFirst().eventId()).isEqualTo("record-" + own.getId());
        assertThat(prepared.snapshot().events().getFirst().settlementDate()).isEqualTo(DAY.minusDays(2));
        assertThat(prepared.snapshot().events().getFirst().amount().value().toPlainString()).isEqualTo("20000.01");
        assertThat(prepared.snapshot().profile().currentAvailableBalance().value().toPlainString()).isEqualTo("50000.00");
        assertThat(prepared.snapshotJson().toString()).doesNotContain(a.getEmail(), b.getEmail(), "Private synthetic", "unused-hash");
        assertThat(TransactionSynchronizationManager.isActualTransactionActive()).isFalse();
    }
    @Test void legacyValuesAndRecordsRemainUnknownInPostgres() {
        a.updateProfile("INR", BigDecimal.ZERO, BigDecimal.ZERO);
        users.saveAndFlush(a);
        FinancialRecord legacy = records.saveAndFlush(new FinancialRecord(a, RecordKind.INCOME, "Salary is just a label",
                BigDecimal.TEN, DAY, RecordStatus.SETTLED, false, false));
        var prepared = assembler.assemble(auth(a), purchase());
        assertThat(prepared.snapshot()).isNull();
        assertThat(prepared.missingInputs()).extracting(FieldIssue::path).contains("profile.current_available_balance",
                "profile.balance_as_of_date", "records[" + legacy.getId() + "].settlement_date",
                "records[" + legacy.getId() + "].cash_state", "records[" + legacy.getId() + "].confirmation");
    }
    @Test void profileAndRecordApisCaptureFactsAndCannotModifyAnotherOwner() throws Exception {
        FinancialRecord other = event(b, RecordKind.EXPENSE, DAY.plusDays(1), CashState.SCHEDULED, Confirmation.CONFIRMED, null);
        String factsJson = """
                {"settlementDate":"2026-10-20","currency":"INR","cashState":"scheduled",
                 "confirmation":"confirmed","includedInOpeningBalance":false}
                """;
        mvc.perform(put("/api/v1/financial-facts/records/" + other.getId()).with(user(a.getEmail())).with(csrf())
                .contentType("application/json").content(factsJson)).andExpect(status().isNotFound());
        mvc.perform(get("/api/v1/financial-facts/records").with(user(a.getEmail())))
                .andExpect(status().isOk()).andExpect(content().json("[]"));
        String json = """
                {"homeCurrency":"INR","currentBalance":"99999999999999999.99","minimumReserve":"0.00",
                 "balanceAsOfDate":"2026-10-19","balanceBasis":"settled_cash_excluding_unsettled_debits","userId":%d}
                """.formatted(b.getId());
        mvc.perform(put("/api/v1/financial-facts/profile").with(user(a.getEmail())).with(csrf())
                .contentType("application/json").content(json)).andExpect(status().isOk())
                .andExpect(jsonPath("$.currentBalance").value("99999999999999999.99"));
        assertThat(users.findById(b.getId()).orElseThrow().getCurrentBalance().toPlainString()).isEqualTo("50000.00");
        assertThat(users.findById(a.getId()).orElseThrow().getCurrentBalance().toPlainString()).isEqualTo("99999999999999999.99");
    }
    @Test void csrfAndAuthenticationRemainRequiredAndValidationRejectsImpreciseOrMissingInputs() throws Exception {
        mvc.perform(get("/api/v1/financial-facts/profile")).andExpect(status().isForbidden());
        mvc.perform(put("/api/v1/financial-facts/coverage").with(user(a.getEmail())).contentType("application/json")
                .content("{\"confirmedByUser\":true,\"expectedDebitsCompleteThrough\":\"2027-01-17\",\"weeklyEssentialAllowance\":\"0.00\"}"))
                .andExpect(status().isForbidden());
        for (String amount : List.of("15000.01", "\"15000.001\"", "\"-1.00\"", "\"100000000000000000.00\"")) {
            String body = "{\"itemName\":\"Synthetic\",\"amount\":" + amount +
                    ",\"requestDate\":\"2026-10-19\",\"desiredCompletionDate\":\"2026-11-18\"}";
            mvc.perform(post("/api/v1/financial-facts/snapshots").with(user(a.getEmail())).with(csrf())
                    .contentType("application/json").content(body)).andExpect(status().isBadRequest());
        }
        mvc.perform(post("/api/v1/financial-facts/snapshots").with(user(a.getEmail())).with(csrf())
                .contentType("application/json").content("{}"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.fields").isArray());
        mvc.perform(post("/api/records").with(user(a.getEmail())).with(csrf()).contentType("application/json")
                .content("""
                    {"kind":"EXPENSE","label":"Synthetic excess precision","amount":"1.001","dueDate":"2026-10-20",
                     "status":"UPCOMING","flexible":false,"protectedExpense":true}
                    """)).andExpect(status().isBadRequest());
    }
    @Test void previewReturnsMissingFieldsOrReadySnapshotWithoutInvokingEngineOrSavingHistory() throws Exception {
        String body = """
                {"itemName":"Synthetic","amount":"15000.00","requestDate":"2026-10-19",
                 "desiredCompletionDate":"2026-11-18","sameDayCashFlowOrdering":"daily_netting_confirmed"}
                """;
        mvc.perform(post("/api/v1/financial-facts/snapshots").with(user(a.getEmail())).with(csrf())
                .contentType("application/json").content(body)).andExpect(status().isOk())
                .andExpect(jsonPath("$.outcome").value("ready"))
                .andExpect(jsonPath("$.snapshot.coverage.same_day_cash_flow_ordering").value("daily_netting_confirmed"))
                .andExpect(jsonPath("$.snapshot.purchase.requested_amount").value("15000.00"));
        facts.updateCoverage(auth(a), new CoverageInput(DAY.plusDays(89), true, Money.of("0.00")));
        mvc.perform(post("/api/v1/financial-facts/snapshots").with(user(a.getEmail())).with(csrf())
                .contentType("application/json").content(body)).andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.missingInputs[0].path").value("coverage.expected_debits_complete_through"));
        assertThat(jdbc.queryForObject("select count(*) from engine_decision where owner_id=?", Long.class, a.getId())).isZero();
        assertThat(jdbc.queryForObject("select count(*) from purchase_decision where owner_id=?", Long.class, a.getId())).isZero();
    }
    @Test void balanceObservationChangesInvalidateInclusionAndLegacyWritesInvalidateReadiness() throws Exception {
        FinancialRecord row = event(a, RecordKind.EXPENSE, DAY.plusDays(2), CashState.SCHEDULED, Confirmation.CONFIRMED, null);
        cover(a);
        assertThat(assembler.assemble(auth(a), purchase()).ready()).isTrue();
        facts.updateProfile(auth(a), profile("50000.00"));
        cover(a);
        assertThat(assembler.assemble(auth(a), purchase()).missingInputs()).extracting(FieldIssue::path)
                .contains("records[" + row.getId() + "].included_in_opening_balance");
        mvc.perform(put("/api/profile").with(user(a.getEmail())).with(csrf()).contentType("application/json")
                .content("{\"homeCurrency\":\"INR\",\"currentBalance\":50000,\"minimumReserve\":10000}"))
                .andExpect(status().isOk());
        assertThat(users.findById(a.getId()).orElseThrow().getFinancialProfileConfirmed()).isNull();
        assertThat(assembler.assemble(auth(a), purchase()).ready()).isFalse();
    }
    @Test void legacyRecordCreateAndDeleteInvalidateCoverageWithoutChangingTheirResponseContract() throws Exception {
        var response = mvc.perform(post("/api/records").with(user(a.getEmail())).with(csrf()).contentType("application/json")
                .content("""
                    {"kind":"EXPENSE","label":"Synthetic expense","amount":1.01,"dueDate":"2026-10-20",
                     "status":"UPCOMING","flexible":false,"protectedExpense":true}
                    """)).andExpect(status().isOk()).andReturn();
        assertThat(users.findById(a.getId()).orElseThrow().getExpenseCoverageConfirmed()).isFalse();
        long id = EngineClient.mapper().readTree(response.getResponse().getContentAsString()).get("id").longValue();
        cover(a);
        mvc.perform(delete("/api/records/" + id).with(user(a.getEmail())).with(csrf())).andExpect(status().isOk());
        assertThat(users.findById(a.getId()).orElseThrow().getExpenseCoverageConfirmed()).isFalse();
    }
    @Test void salaryAndUnsupportedOrUnconfirmedCreditsKeepTheirExplicitClassification() {
        event(a, RecordKind.INCOME, DAY.plusDays(3), CashState.SCHEDULED, Confirmation.CONFIRMED, IncomeKind.SALARY);
        event(a, RecordKind.INCOME, DAY.plusDays(4), CashState.SCHEDULED, Confirmation.UNCONFIRMED, IncomeKind.SALARY);
        event(a, RecordKind.INCOME, DAY.plusDays(5), CashState.SCHEDULED, Confirmation.CONFIRMED, IncomeKind.BONUS);
        cover(a);
        var snapshot = assembler.assemble(auth(a), purchase()).snapshot();
        assertThat(snapshot.events()).extracting(Event::incomeKind).containsExactly("salary", "salary", "bonus");
        assertThat(snapshot.events()).extracting(Event::confirmation).containsExactly("confirmed", "unconfirmed", "confirmed");
        assertThat(snapshot.coverage().recurrenceInference()).isFalse();
    }
    @Test void knownHorizonBoundaryIsInclusiveButUndatedLegacyRowsAreNeverSilentlyDropped() {
        FinancialRecord boundary = event(a, RecordKind.EXPENSE, DAY.plusDays(90), CashState.SCHEDULED, Confirmation.CONFIRMED, null);
        event(a, RecordKind.EXPENSE, DAY.plusDays(91), CashState.SCHEDULED, Confirmation.CONFIRMED, null);
        cover(a);
        assertThat(assembler.assemble(auth(a), purchase()).snapshot().events()).extracting(Event::eventId)
                .containsExactly("record-" + boundary.getId());
        records.saveAndFlush(new FinancialRecord(a, RecordKind.EXPENSE, "Undated legacy row", BigDecimal.ONE,
                DAY.plusDays(200), RecordStatus.UPCOMING, false, false));
        assertThat(assembler.assemble(auth(a), purchase()).ready()).isFalse();
    }
    @Test void cappedDatabaseReadDoesNotReturnAPartialReadySnapshot() {
        jdbc.update("insert into financial_record(owner_id,kind,label,amount,due_date,record_status) " +
                "select ?,'EXPENSE','Synthetic capped row',1,'2026-10-20','UPCOMING' from generate_series(1,1001)", a.getId());
        assertThat(assembler.assemble(auth(a), purchase()).missingInputs())
                .contains(new FieldIssue("events", "too_many_relevant_records"));
    }
    @Test void storesOnlyValidatedVersionedHistoricalResultsWithoutCredentialsOrLegacyReinterpretation() {
        var prepared = assembler.assemble(auth(a), purchase());
        Response prototype = EngineFixtures.completed("now");
        Response result = new Response("1.0", "structured-v1.1.0", prepared.snapshot().requestId(), prepared.snapshot().snapshotId(),
                Outcome.COMPLETED, DAY.plusDays(90), prototype.decision(), prototype.limitations(), prototype.warnings(),
                prototype.normalization(), null);
        var decision = storage.saveValidated(prepared, result);
        assertThat(stored.findByIdAndOwnerId(decision.getId(), a.getId())).isPresent();
        assertThat(stored.findByIdAndOwnerId(decision.getId(), b.getId())).isEmpty();
        String data = jdbc.queryForObject("select request_snapshot::text || validated_result::text from engine_decision where id=?",
                String.class, decision.getId());
        assertThat(data).contains("15000.00", "structured-v1.1.0").doesNotContain(a.getEmail(), "Private synthetic", "password", "session", "token");
        assertThat(decision.getInputFingerprint()).isEqualTo(prepared.inputFingerprint());
        assertThatThrownBy(() -> storage.saveValidated(prepared, prototype)).isInstanceOf(EngineClientException.class);
        assertThat(jdbc.queryForObject("select count(*) from purchase_decision where owner_id=?", Long.class, a.getId())).isZero();
    }
    @Test void repeatableReadKeepsProfileAndEventsConsistentAcrossConcurrentCommitAndEndsBeforeReturn() throws Exception {
        CountDownLatch afterProfile = new CountDownLatch(1), resume = new CountDownLatch(1);
        gate.pending.set(() -> {
            afterProfile.countDown();
            try { if (!resume.await(3, TimeUnit.SECONDS)) throw new AssertionError("Concurrent writer did not complete."); }
            catch (InterruptedException failure) { Thread.currentThread().interrupt(); throw new AssertionError(failure); }
        });
        ExecutorService executor = Executors.newSingleThreadExecutor();
        AtomicBoolean transactionAfterReturn = new AtomicBoolean(true);
        try {
            var future = executor.submit(() -> {
                var prepared = assembler.assemble(auth(a), purchase());
                transactionAfterReturn.set(TransactionSynchronizationManager.isActualTransactionActive());
                return prepared;
            });
            assertThat(afterProfile.await(3, TimeUnit.SECONDS)).isTrue();
            new TransactionTemplate(transactions).executeWithoutResult(status -> {
                jdbc.update("update app_user set current_balance=60000.99 where id=?", a.getId());
                jdbc.update("insert into financial_record(owner_id,kind,label,amount,due_date,record_status,settlement_date,event_currency," +
                        "cash_state,confirmation,included_in_opening_balance,inclusion_observation_id) " +
                        "values(?,'EXPENSE','Synthetic concurrent bill',1,'2026-10-21','UPCOMING','2026-10-21','INR','SCHEDULED','CONFIRMED',false,?)",
                        a.getId(), a.getBalanceObservationId());
            });
            resume.countDown();
            var prepared = future.get(4, TimeUnit.SECONDS);
            assertThat(prepared.ready()).isTrue();
            assertThat(prepared.snapshot().profile().currentAvailableBalance().value().toPlainString()).isEqualTo("50000.00");
            assertThat(prepared.snapshot().events()).isEmpty();
            assertThat(transactionAfterReturn).isFalse();
            var next = assembler.assemble(auth(a), purchase());
            assertThat(next.snapshot().profile().currentAvailableBalance().value().toPlainString()).isEqualTo("60000.99");
            assertThat(next.snapshot().events()).hasSize(1);
        } finally { resume.countDown(); executor.shutdownNow(); }
    }
    static class QueryGate implements StatementInspector {
        final AtomicReference<Runnable> pending = new AtomicReference<>();
        @Override public String inspect(String sql) {
            if (sql.toLowerCase(java.util.Locale.ROOT).contains("from financial_record")) {
                Runnable hook = pending.getAndSet(null);
                if (hook != null) hook.run();
            }
            return sql;
        }
    }
    @TestConfiguration(proxyBeanMethods = false)
    static class ConsistencyConfiguration {
        @Bean QueryGate queryGate() { return new QueryGate(); }
        @Bean HibernatePropertiesCustomizer snapshotInspector(QueryGate gate) {
            return properties -> properties.put("hibernate.session_factory.statement_inspector", gate);
        }
    }
}
