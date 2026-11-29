package com.buyorwait.engine;

import static com.buyorwait.finance.FinancialFactTypes.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.buyorwait.finance.*;
import com.buyorwait.finance.FinancialFactsRequests.SnapshotInput;
import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.util.ReflectionTestUtils;

class FinancialSnapshotAssemblerTest {
    private static final LocalDate DAY = LocalDate.of(2026, 10, 19);
    private final UserRepository users = mock(UserRepository.class);
    private final FinancialRecordRepository records = mock(FinancialRecordRepository.class);
    private final FinancialSnapshotAssembler assembler = new FinancialSnapshotAssembler(users, records);
    private AppUser owner;
    private final org.springframework.security.core.Authentication auth =
            new UsernamePasswordAuthenticationToken("snapshot-unit@example.invalid", null);
    private SnapshotInput input() {
        return new SnapshotInput("Synthetic purchase", EngineContracts.Money.of("15.01"), DAY, DAY.plusDays(30), null);
    }
    @BeforeEach void setup() {
        owner = new AppUser(auth.getName(), "synthetic-unused-hash", "Private display name");
        ReflectionTestUtils.setField(owner, "id", 17L);
        owner.updateProfile("INR", new BigDecimal("50000.99"), new BigDecimal("10000.00"));
        owner.confirmFinancialProfile(DAY, BALANCE_BASIS);
        owner.confirmExpenseCoverage(DAY.plusDays(90), true, BigDecimal.ZERO);
        when(users.findByEmailIgnoreCase(auth.getName())).thenReturn(Optional.of(owner));
        when(records.findSnapshotRecords(eq(17L), any(), any())).thenReturn(List.of());
    }
    private FinancialRecord row(long id) {
        FinancialRecord row = new FinancialRecord(owner, RecordKind.EXPENSE, "Private bank/landlord label",
                new BigDecimal("20000.01"), DAY.minusDays(1), RecordStatus.UPCOMING, false, true);
        ReflectionTestUtils.setField(row, "id", id);
        row.updateEngineFacts(DAY.minusDays(1), "INR", CashState.PENDING, Confirmation.CONFIRMED,
                null, false, owner.getBalanceObservationId());
        return row;
    }
    @Test void assemblesExactOwnerScopedSnapshotWithoutNormalizingCashOrCallingEngine() {
        when(records.findSnapshotRecords(eq(17L), any(), any())).thenReturn(List.of(row(31)));
        var prepared = assembler.assemble(auth, input());
        assertThat(prepared.ready()).isTrue();
        assertThat(prepared.snapshot().profile().currentAvailableBalance().value().toPlainString()).isEqualTo("50000.99");
        assertThat(prepared.snapshot().events().getFirst().amount().value().toPlainString()).isEqualTo("20000.01");
        assertThat(prepared.snapshot().events().getFirst().settlementDate()).isEqualTo(DAY.minusDays(1));
        assertThat(prepared.snapshot().coverage().recurrenceInference()).isFalse();
        assertThat(prepared.snapshot().coverage().sameDayCashFlowOrdering()).isNull();
        String json = prepared.snapshotJson().toString();
        assertThat(json).contains("current_available_balance", "50000.99").doesNotContain(
                auth.getName(), "Private display name", "unused-hash", "landlord", "password", "token");
        verify(records).findSnapshotRecords(eq(17L), eq(DAY.plusDays(90)), argThat(page -> page.getPageSize() == 1001));
    }
    @Test void freshRequestIdsButStableFinancialFingerprintAndImmutableEvents() {
        var first = assembler.assemble(auth, input());
        var second = assembler.assemble(auth, input());
        assertThat(first.snapshot().requestId()).isNotEqualTo(second.snapshot().requestId());
        assertThat(first.snapshot().snapshotId()).isNotEqualTo(second.snapshot().snapshotId());
        assertThat(first.inputFingerprint()).isEqualTo(second.inputFingerprint());
        assertThatThrownBy(() -> first.snapshot().events().add(null)).isInstanceOf(UnsupportedOperationException.class);
        owner.updateProfile("INR", new BigDecimal("60000.99"), new BigDecimal("10000.00"));
        owner.confirmFinancialProfile(DAY, BALANCE_BASIS);
        owner.confirmExpenseCoverage(DAY.plusDays(90), true, BigDecimal.ZERO);
        assertThat(assembler.assemble(auth, input()).inputFingerprint()).isNotEqualTo(first.inputFingerprint());
    }
    @Test void legacyDefaultsAreUnknownRatherThanZeroConfirmed() {
        owner.updateProfile("INR", BigDecimal.ZERO, BigDecimal.ZERO);
        var prepared = assembler.assemble(auth, input());
        assertThat(prepared.ready()).isFalse(); assertThat(prepared.snapshot()).isNull();
        assertThat(prepared.missingInputs()).extracting(EngineContracts.FieldIssue::path).contains(
                "profile.current_available_balance", "profile.minimum_balance_to_keep", "profile.balance_as_of_date",
                "profile.balance_basis", "coverage.confirmed_by_user");
    }
    @Test void confirmedEssentialAllowanceReservesEveryForecastWeekOnce() {
        owner.confirmExpenseCoverage(DAY.plusDays(90), true, new BigDecimal("28.75"));
        var snapshot = assembler.assemble(auth, input()).snapshot();
        assertThat(snapshot.events()).hasSize(13).allSatisfy(event -> {
            assertThat(event.direction()).isEqualTo("debit");
            assertThat(event.amount().value()).isEqualByComparingTo("28.75");
            assertThat(event.includedInOpeningBalance()).isFalse();
        });
        assertThat(snapshot.events().getFirst().settlementDate()).isEqualTo(DAY);
        assertThat(snapshot.events().getLast().settlementDate()).isEqualTo(DAY.plusDays(84));
    }
    @Test void missingEssentialAllowanceRequiresClarificationEvenOnPreviouslyConfirmedCoverage() {
        owner.confirmExpenseCoverage(DAY.plusDays(90), true);
        var incomplete = assembler.assemble(auth, input());
        assertThat(incomplete.outcome()).isEqualTo("inputs_incomplete");
        assertThat(incomplete.snapshot()).isNull();
        assertThat(incomplete.missingInputs()).contains(
                new EngineContracts.FieldIssue("coverage.weekly_essential_allowance", "confirm_allowance_or_explicit_zero"));
        owner.confirmExpenseCoverage(DAY.plusDays(90), true, BigDecimal.ZERO);
        var confirmed = assembler.assemble(auth, input());
        assertThat(confirmed.ready()).isTrue();
        assertThat(confirmed.snapshot().events()).isEmpty();
    }
    @Test void legacyEventMetadataIsNotInferredFromDueDateOrStatus() {
        FinancialRecord legacy = new FinancialRecord(owner, RecordKind.INCOME, "Salary label alone is not proof",
                BigDecimal.TEN, DAY, RecordStatus.SETTLED, false, true);
        ReflectionTestUtils.setField(legacy, "id", 42L);
        when(records.findSnapshotRecords(eq(17L), any(), any())).thenReturn(List.of(legacy));
        var result = assembler.assemble(auth, input());
        assertThat(result.snapshot()).isNull();
        assertThat(result.missingInputs()).extracting(EngineContracts.FieldIssue::path).contains(
                "records[42].settlement_date", "records[42].currency", "records[42].cash_state", "records[42].confirmation");
    }
    @Test void changedObservationRequiresReconfirmingInclusionEvenOnSameDate() {
        FinancialRecord row = row(31);
        owner.confirmFinancialProfile(DAY, BALANCE_BASIS);
        owner.confirmExpenseCoverage(DAY.plusDays(90), true, BigDecimal.ZERO);
        when(records.findSnapshotRecords(eq(17L), any(), any())).thenReturn(List.of(row));
        assertThat(assembler.assemble(auth, input()).missingInputs()).extracting(EngineContracts.FieldIssue::path)
                .contains("records[31].included_in_opening_balance");
    }
    @Test void incompleteCoverageAndStaleBalanceReturnFieldSpecificIssues() {
        owner.confirmFinancialProfile(DAY.minusDays(1), BALANCE_BASIS);
        owner.confirmExpenseCoverage(DAY.plusDays(89), true, BigDecimal.ZERO);
        assertThat(assembler.assemble(auth, input()).missingInputs()).extracting(EngineContracts.FieldIssue::path)
                .contains("profile.balance_as_of_date", "coverage.expected_debits_complete_through");
    }
    @Test void eventLimitNeverTruncatesAndCertifiesAnIncompleteLedger() {
        when(records.findSnapshotRecords(eq(17L), any(), any())).thenReturn(java.util.Collections.nCopies(1001, row(31)));
        var result = assembler.assemble(auth, input());
        assertThat(result.ready()).isFalse();
        assertThat(result.missingInputs()).contains(new EngineContracts.FieldIssue("events", "too_many_relevant_records"));
    }
    @Test void invalidPurchaseHorizonFailsBeforeDatabaseAccess() {
        assertThatThrownBy(() -> assembler.assemble(auth, new SnapshotInput("Synthetic", EngineContracts.Money.of("1.00"),
                DAY, DAY.plusDays(91), null))).isInstanceOf(FinancialFactsException.class);
        verifyNoInteractions(users, records);
    }
    @Test void confirmedSalaryClassificationIsRequiredButUnconfirmedCreditsAreCarriedExplicitly() {
        FinancialRecord salary = new FinancialRecord(owner, RecordKind.INCOME, "Unknown income", BigDecimal.TEN,
                DAY.plusDays(3), RecordStatus.UPCOMING, false, false);
        ReflectionTestUtils.setField(salary, "id", 33L);
        salary.updateEngineFacts(DAY.plusDays(3), "INR", CashState.SCHEDULED, Confirmation.CONFIRMED, null,
                false, owner.getBalanceObservationId());
        when(records.findSnapshotRecords(eq(17L), any(), any())).thenReturn(List.of(salary));
        assertThat(assembler.assemble(auth, input()).missingInputs()).extracting(EngineContracts.FieldIssue::path)
                .contains("records[33].income_kind");
        salary.updateEngineFacts(DAY.plusDays(3), "INR", CashState.SCHEDULED, Confirmation.UNCONFIRMED, null,
                false, owner.getBalanceObservationId());
        assertThat(assembler.assemble(auth, input()).snapshot().events().getFirst().confirmation()).isEqualTo("unconfirmed");
    }
}
