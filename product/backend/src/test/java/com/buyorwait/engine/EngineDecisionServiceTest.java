package com.buyorwait.engine;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;

class EngineDecisionServiceTest {
    @SuppressWarnings("unchecked")
    @Test void disabledIntegrationStillReturnsMissingFactsWithoutConsultingClient() {
        var assembler = mock(FinancialSnapshotAssembler.class);
        var provider = (ObjectProvider<EngineClient>) mock(ObjectProvider.class);
        var storage = mock(EngineDecisionStorage.class);
        when(assembler.assemble(null, null)).thenReturn(new FinancialSnapshotAssembler.Prepared(1L, null, null, null,
                List.of(new EngineContracts.FieldIssue("coverage.confirmed_by_user", "not_confirmed"))));
        var result = new EngineDecisionService(assembler, provider, storage, null, null).evaluate(null, null);
        assertThat(result.outcome()).isEqualTo("inputs_incomplete");
        verifyNoInteractions(provider, storage);
    }
    @SuppressWarnings("unchecked")
    @Test void readySnapshotWhenDisabledIsServiceErrorNotFinancialResult() {
        var assembler = mock(FinancialSnapshotAssembler.class);
        var provider = (ObjectProvider<EngineClient>) mock(ObjectProvider.class);
        var storage = mock(EngineDecisionStorage.class);
        when(assembler.assemble(null, null)).thenReturn(new FinancialSnapshotAssembler.Prepared(1L, UUID.randomUUID(), EngineFixtures.snapshot(), "unused", List.of()));
        assertThatThrownBy(() -> new EngineDecisionService(assembler, provider, storage, null, null).evaluate(null, null))
                .isInstanceOfSatisfying(EngineClientException.class, e -> assertThat(e.kind()).isEqualTo(EngineClientException.Kind.DISABLED));
        verifyNoInteractions(storage);
    }
    @SuppressWarnings("unchecked")
    @Test void pythonInputIssuesAreReturnedWithoutPersistence() {
        var assembler = mock(FinancialSnapshotAssembler.class);
        var provider = (ObjectProvider<EngineClient>) mock(ObjectProvider.class);
        var engine = mock(EngineClient.class); var storage = mock(EngineDecisionStorage.class);
        when(assembler.assemble(null, null)).thenReturn(new FinancialSnapshotAssembler.Prepared(1L, UUID.randomUUID(), EngineFixtures.snapshot(), "unused", List.of()));
        when(provider.getIfAvailable()).thenReturn(engine);
        when(engine.evaluate(any())).thenReturn(EngineFixtures.problem(EngineContracts.Outcome.INPUTS_INCOMPLETE, "inputs_incomplete", true, true));
        var result = new EngineDecisionService(assembler, provider, storage, null, null).evaluate(null, null);
        assertThat(result.outcome()).isEqualTo("inputs_incomplete"); assertThat(result.fields()).hasSize(1); assertThat(result.decision()).isNull();
        verifyNoInteractions(storage);
    }
}
