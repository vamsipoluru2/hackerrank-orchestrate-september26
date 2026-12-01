package com.buyorwait.finance;

import com.buyorwait.engine.EngineContracts.Money;
import com.buyorwait.finance.FinancialFactTypes.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.time.LocalDate;

public final class FinancialFactsRequests {
    private FinancialFactsRequests() {}
    public record ProfileInput(
            @NotNull @Pattern(regexp = "INR|USD|EUR|ZAR|IDR") String homeCurrency,
            @NotNull @ExactMoney Money currentBalance,
            @NotNull @ExactMoney Money minimumReserve,
            @NotNull LocalDate balanceAsOfDate,
            @NotNull @Pattern(regexp = "settled_cash_excluding_unsettled_debits") String balanceBasis) {}
    public record RecordFactsInput(
            @NotNull LocalDate settlementDate,
            @NotNull @Pattern(regexp = "INR|USD|EUR|ZAR|IDR") String currency,
            @NotNull CashState cashState, @NotNull Confirmation confirmation,
            IncomeKind incomeKind, @NotNull Boolean includedInOpeningBalance) {}
    public record EntryInput(@NotNull @Valid FinanceController.RecordRequest record,
                             @NotNull @Valid RecordFactsInput facts) {}
    public record CoverageInput(@NotNull LocalDate expectedDebitsCompleteThrough,
                                @NotNull Boolean confirmedByUser, @ExactMoney Money weeklyEssentialAllowance) {
        public CoverageInput(LocalDate through, Boolean confirmed) { this(through, confirmed, null); }
    }
    public record SnapshotInput(@NotBlank @Size(max = 160) String itemName,
                                @NotNull @ExactMoney(positive = true) Money amount,
                                @NotNull LocalDate requestDate,
                                @NotNull LocalDate desiredCompletionDate,
                                SameDayOrdering sameDayCashFlowOrdering,
                                @Pattern(regexp = "earliest|flexibility|defer") String planningGoal) {
        public SnapshotInput(String itemName, Money amount, LocalDate requestDate, LocalDate desiredCompletionDate,
                             SameDayOrdering sameDayCashFlowOrdering) {
            this(itemName, amount, requestDate, desiredCompletionDate, sameDayCashFlowOrdering, null);
        }
    }
}
