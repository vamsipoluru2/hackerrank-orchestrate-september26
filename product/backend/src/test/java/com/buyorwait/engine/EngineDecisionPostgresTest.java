package com.buyorwait.engine;

import static com.buyorwait.engine.EngineContracts.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.buyorwait.finance.*;
import com.buyorwait.user.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.*;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.support.TransactionSynchronizationManager;

@EnabledIfEnvironmentVariable(named = "RUN_FINANCIAL_POSTGRES_TESTS", matches = "true")
@SpringBootTest(properties = {"app.engine.enabled=false", "app.google.client-id=", "app.google.client-secret=",
        "spring.mail.username=", "spring.mail.password=", "debug=false", "logging.level.root=WARN"})
@AutoConfigureMockMvc
class EngineDecisionPostgresTest {
    @DynamicPropertySource static void database(DynamicPropertyRegistry r) {
        r.add("spring.datasource.url", FinancialFactsDatabase::url); r.add("spring.datasource.username", FinancialFactsDatabase::user);
        r.add("spring.datasource.password", FinancialFactsDatabase::password);
    }
    @Autowired UserRepository users;
    @Autowired FinancialFactsService facts;
    @Autowired StoredEngineDecisionRepository stored;
    @Autowired JdbcTemplate jdbc;
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @MockitoBean EngineClient engine;
    AppUser a, b;
    static final String PATH = "/api/v1/engine-decisions";
    static final String INPUT = """
        {"itemName":"Synthetic purchase","amount":"15000.00","requestDate":"2026-10-19","desiredCompletionDate":"2026-11-18"}
        """;
    @BeforeEach void setup() {
        a = users.saveAndFlush(new AppUser("decision-a-"+UUID.randomUUID()+"@example.invalid", "unused-test-hash", "Synthetic A"));
        b = users.saveAndFlush(new AppUser("decision-b-"+UUID.randomUUID()+"@example.invalid", "unused-test-hash", "Synthetic B"));
        var auth = new UsernamePasswordAuthenticationToken(a.getEmail(), null);
        facts.updateProfile(auth, new FinancialFactsRequests.ProfileInput("INR", Money.of("50000.00"), Money.of("10000.00"), EngineFixtures.DAY, FinancialFactTypes.BALANCE_BASIS));
        facts.updateCoverage(auth, new FinancialFactsRequests.CoverageInput(
                EngineFixtures.DAY.plusDays(90), true, EngineContracts.Money.of("0.00")));
    }
    @AfterEach void cleanup() {
        if (a != null) users.findById(a.getId()).ifPresent(users::delete);
        if (b != null) users.findById(b.getId()).ifPresent(users::delete);
    }
    static Response correlated(Snapshot sent, String status) {
        var r = EngineFixtures.completed(status);
        return new Response(r.schemaVersion(), r.engineVersion(), sent.requestId(), sent.snapshotId(), r.outcome(),
                r.forecastEndDate(), r.decision(), r.limitations(), r.warnings(), r.normalization(), null);
    }
    @ParameterizedTest @CsvSource({"now,affordable_now", "later,affordable_later", "never,not_affordable"})
    void completedResponsesStoreExactSnapshotWithoutHoldingTransactionOrChangingLegacy(String variant, String expected) throws Exception {
        jdbc.update("insert into purchase_decision(owner_id,item_name,requested_amount,safe_to_pay_now,status,recommendation,explanation,created_at) values (?, 'Legacy synthetic',1,2,'AFFORDABLE_NOW','PAY_NOW','Legacy original',now())", a.getId());
        when(engine.evaluate(any())).thenAnswer(call -> {
            assertThat(TransactionSynchronizationManager.isActualTransactionActive()).isFalse();
            Snapshot snapshot = call.getArgument(0);
            // Concurrent financial changes must not replace the snapshot actually evaluated.
            if (variant.equals("now")) facts.updateProfile(new UsernamePasswordAuthenticationToken(a.getEmail(), null),
                    new FinancialFactsRequests.ProfileInput("INR", Money.of("1.00"), Money.of("0.00"), EngineFixtures.DAY, FinancialFactTypes.BALANCE_BASIS));
            return correlated(snapshot, variant);
        });
        var response = mvc.perform(post(PATH).with(user(a.getEmail())).with(csrf()).contentType("application/json").content(INPUT))
                .andExpect(status().isCreated()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.decision.summary.result.decision.affordability_status").value(expected))
                .andExpect(jsonPath("$.decision.snapshot.profile.current_available_balance").value("50000.00"))
                .andExpect(jsonPath("$.decision.summary.evaluatedAt").exists()).andReturn();
        var body = json.readTree(response.getResponse().getContentAsString());
        UUID id = UUID.fromString(body.at("/decision/summary/id").asText());
        var row = stored.findByIdAndOwnerId(id, a.getId()).orElseThrow();
        assertThat(row.getRequestSnapshot()).isEqualTo(body.at("/decision/snapshot"));
        assertThat(row.getValidatedResult()).isEqualTo(body.at("/decision/summary/result"));
        assertThat(row.getInputFingerprint()).isEqualTo(body.at("/decision/summary/inputFingerprint").asText());
        assertThat(row.getContractVersion()).isEqualTo("1.0");
        assertThat(jdbc.queryForObject("select explanation from purchase_decision where owner_id=?", String.class, a.getId())).isEqualTo("Legacy original");
        assertThat(TransactionSynchronizationManager.isActualTransactionActive()).isFalse();
        mvc.perform(get(PATH).with(user(a.getEmail()))).andExpect(status().isOk()).andExpect(jsonPath("$[0].id").value(id.toString()));
        mvc.perform(get(PATH+"/"+id).with(user(a.getEmail()))).andExpect(status().isOk()).andExpect(jsonPath("$.snapshot.purchase.requested_amount").value("15000.00"));
        mvc.perform(get(PATH).with(user(b.getEmail()))).andExpect(status().isOk()).andExpect(content().json("[]"));
        mvc.perform(get(PATH+"/"+id).with(user(b.getEmail()))).andExpect(status().isNotFound());
        mvc.perform(get(PATH+"/"+UUID.randomUUID()).with(user(b.getEmail()))).andExpect(status().isNotFound());
    }
    @Test void incompleteFactsReturnActionableIssuesAndNeverCallEngine() throws Exception {
        mvc.perform(post(PATH).with(user(b.getEmail())).with(csrf()).contentType("application/json").content(INPUT))
                .andExpect(status().isUnprocessableEntity()).andExpect(jsonPath("$.outcome").value("inputs_incomplete"))
                .andExpect(jsonPath("$.fields[0].path").exists()).andExpect(jsonPath("$.decision").isEmpty());
        verifyNoInteractions(engine);
    }
    @Test void csrfAuthenticationAndInvalidMoneyAreRejectedBeforeCallingEngine() throws Exception {
        mvc.perform(post(PATH).with(user(a.getEmail())).contentType("application/json").content(INPUT)).andExpect(status().isForbidden());
        mvc.perform(post(PATH).with(csrf()).contentType("application/json").content(INPUT)).andExpect(status().isForbidden());
        mvc.perform(get(PATH)).andExpect(status().isForbidden());
        mvc.perform(post(PATH).with(user(a.getEmail())).with(csrf()).contentType("application/json").content(INPUT.replace("\"15000.00\"", "15000"))).andExpect(status().isBadRequest());
        mvc.perform(get(PATH+"/invalid-id").with(user(a.getEmail()))).andExpect(status().isBadRequest());
        verifyNoInteractions(engine);
    }
    @Test void suppliedOwnerIdsCannotSelectAnotherAccount() throws Exception {
        when(engine.evaluate(any())).thenAnswer(call -> correlated(call.getArgument(0), "now"));
        mvc.perform(post(PATH).with(user(a.getEmail())).with(csrf()).contentType("application/json")
                .content(INPUT.trim().replaceFirst("}$", ",\"ownerId\":"+b.getId()+",\"userId\":"+b.getId()+"}")))
                .andExpect(status().isCreated());
        assertThat(stored.findTop20ByOwnerIdOrderByCreatedAtDescIdDesc(b.getId())).isEmpty();
        assertThat(stored.findTop20ByOwnerIdOrderByCreatedAtDescIdDesc(a.getId())).hasSize(1);
    }
    @ParameterizedTest @CsvSource({"RESPONSE_TIMEOUT,504", "REMOTE_TIMEOUT,504", "UNAVAILABLE,503", "INVALID_RESPONSE,502", "AUTHENTICATION,502", "CAPACITY_EXHAUSTED,503"})
    void failuresAreExplicitAndNeverPersistNegativeFinancialDecisions(EngineClientException.Kind kind, int status) throws Exception {
        when(engine.evaluate(any())).thenThrow(new EngineClientException(kind));
        mvc.perform(post(PATH).with(user(a.getEmail())).with(csrf()).contentType("application/json").content(INPUT))
                .andExpect(status().is(status)).andExpect(jsonPath("$.outcome").value("service_error"))
                .andExpect(jsonPath("$.code").value("engine_"+kind.name().toLowerCase(Locale.ROOT)));
        assertThat(stored.findTop20ByOwnerIdOrderByCreatedAtDescIdDesc(a.getId())).isEmpty();
    }
    @Test void invalidResultIsRevalidatedBeforeStorageAndUnexpectedFailureIsSanitized() throws Exception {
        when(engine.evaluate(any())).thenReturn(EngineFixtures.completed("now")); // wrong correlation
        mvc.perform(post(PATH).with(user(a.getEmail())).with(csrf()).contentType("application/json").content(INPUT))
                .andExpect(status().isBadGateway()).andExpect(jsonPath("$.code").value("engine_invalid_response"));
        when(engine.evaluate(any())).thenThrow(new IllegalStateException("sensitive-test-detail"));
        mvc.perform(post(PATH).with(user(a.getEmail())).with(csrf()).contentType("application/json").content(INPUT))
                .andExpect(status().isInternalServerError()).andExpect(content().string(org.hamcrest.Matchers.not(org.hamcrest.Matchers.containsString("sensitive-test-detail"))));
        assertThat(stored.findTop20ByOwnerIdOrderByCreatedAtDescIdDesc(a.getId())).isEmpty();
    }
}
