package com.buyorwait.finance;

import static com.buyorwait.finance.FinancialFactsRequests.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;
import com.buyorwait.engine.EngineContracts.FieldIssue;
import com.buyorwait.engine.EngineContracts.Money;
import com.buyorwait.user.UserRepository;
import jakarta.validation.Validation;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;

class FinancialFactsValidationTest {
    @Test void confirmingCoverageWithoutAnAllowanceIsRejectedBeforeWriting() {
        var users = mock(UserRepository.class);
        var records = mock(FinancialRecordRepository.class);
        var facts = new FinancialFactsService(users, records);
        var through = LocalDate.of(2027, 1, 17);
        assertThatThrownBy(() -> facts.updateCoverage(null, new CoverageInput(through, true, null)))
                .isInstanceOfSatisfying(FinancialFactsException.class, error ->
                        assertThat(error.fields()).containsExactly(
                                new FieldIssue("weeklyEssentialAllowance", "confirm_allowance_or_explicit_zero")));
        verifyNoInteractions(users, records);
    }
    @Test void javaOnlyDateYearsCannotBeMarkedEngineReady() {
        for (int year : java.util.List.of(0, -1, 10000)) {
            assertThatThrownBy(() -> FinancialDates.requireSupported(LocalDate.of(year, 1, 1), "requestDate"))
                    .isInstanceOf(FinancialFactsException.class);
        }
        FinancialDates.requireSupported(LocalDate.of(1, 1, 1), "requestDate");
        FinancialDates.requireSupported(LocalDate.of(9999, 12, 31), "settlementDate");
    }
    @Test void exactAmountsRejectNumericOverflowAndNegativeValuesButKeepIntentionalZero() {
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            var validator = factory.getValidator();
            LocalDate day = LocalDate.of(2026, 10, 19);
            assertThat(validator.validate(new ProfileInput("INR", Money.of("0.00"), Money.of("0.00"), day,
                    FinancialFactTypes.BALANCE_BASIS))).isEmpty();
            for (String value : java.util.List.of("100000000000000000.00", "-0.01")) {
                assertThat(validator.validate(new ProfileInput("INR", Money.of(value), Money.of("0.00"), day,
                        FinancialFactTypes.BALANCE_BASIS))).isNotEmpty();
            }
            assertThat(validator.validate(new SnapshotInput("Synthetic", Money.of("0.00"), day, day, null))).isNotEmpty();
            assertThat(validator.validate(new ProfileInput("ABC", Money.of("0.00"), Money.of("0.00"), day,
                    "unknown"))).hasSize(2);
        }
    }
}
