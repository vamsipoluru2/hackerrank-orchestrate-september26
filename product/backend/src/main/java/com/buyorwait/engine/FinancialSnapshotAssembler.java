package com.buyorwait.engine;

import static com.buyorwait.engine.EngineContracts.*;
import static com.buyorwait.finance.FinancialFactTypes.*;

import com.buyorwait.finance.*;
import com.buyorwait.finance.FinancialFactsRequests.SnapshotInput;
import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.UUID;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class FinancialSnapshotAssembler {
    public record Prepared(Long ownerId, UUID balanceObservationId, Snapshot snapshot,
                           String inputFingerprint, List<FieldIssue> missingInputs) {
        public Prepared { missingInputs = List.copyOf(missingInputs); }
        public boolean ready() { return snapshot != null && missingInputs.isEmpty(); }
        public String outcome() {
            if (ready()) return "ready";
            return missingInputs.stream().anyMatch(field -> field.reason().equals("fx_not_supported")) ?
                    "unsupported_capability" : "inputs_incomplete";
        }
        public com.fasterxml.jackson.databind.JsonNode snapshotJson() {
            return snapshot == null ? null : EngineClient.mapper().valueToTree(snapshot);
        }
    }
    private final UserRepository users;
    private final FinancialRecordRepository records;
    public FinancialSnapshotAssembler(UserRepository users, FinancialRecordRepository records) {
        this.users = users; this.records = records;
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ,
            propagation = Propagation.REQUIRES_NEW, timeout = 5)
    public Prepared assemble(Authentication auth, SnapshotInput input) {
        FinancialDates.requireSupported(input.requestDate(), "requestDate");
        FinancialDates.requireSupported(input.desiredCompletionDate(), "desiredCompletionDate");
        if (input.requestDate().isAfter(LocalDate.of(9999, 10, 2)))
            throw new FinancialFactsException("requestDate", "forecast_date_out_of_range");
        LocalDate horizon = input.requestDate().plusDays(90);
        if (input.desiredCompletionDate().isBefore(input.requestDate()) || input.desiredCompletionDate().isAfter(horizon))
            throw new FinancialFactsException("desiredCompletionDate", "must_be_within_forecast");
        AppUser owner = users.findByEmailIgnoreCase(auth.getName()).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.UNAUTHORIZED));
        List<FieldIssue> missing = new ArrayList<>();
        if (!Boolean.TRUE.equals(owner.getFinancialProfileConfirmed()) || owner.getEngineSubjectRef() == null) {
            add(missing, "profile.current_available_balance", "not_confirmed");
            add(missing, "profile.minimum_balance_to_keep", "not_confirmed");
            add(missing, "profile.home_currency", "not_confirmed");
        }
        if (owner.getBalanceAsOfDate() == null) add(missing, "profile.balance_as_of_date", "required");
        else if (!owner.getBalanceAsOfDate().equals(input.requestDate()))
            add(missing, "profile.balance_as_of_date", "must_match_request_date");
        if (!BALANCE_BASIS.equals(owner.getBalanceBasis()) || owner.getBalanceObservationId() == null)
            add(missing, "profile.balance_basis", "settled_cash_basis_must_be_confirmed");
        if (!Boolean.TRUE.equals(owner.getExpenseCoverageConfirmed())) add(missing, "coverage.confirmed_by_user", "not_confirmed");
        if (owner.getExpectedDebitsCompleteThrough() == null || owner.getExpectedDebitsCompleteThrough().isBefore(horizon))
            add(missing, "coverage.expected_debits_complete_through", "does_not_cover_horizon");

        List<FinancialRecord> rows = records.findSnapshotRecords(owner.getId(), horizon, PageRequest.of(0, 1001));
        var allowance = owner.getWeeklyEssentialAllowance();
        if (Boolean.TRUE.equals(owner.getExpenseCoverageConfirmed()) && allowance == null)
            add(missing, "coverage.weekly_essential_allowance", "confirm_allowance_or_explicit_zero");
        int allowanceCount = allowance != null && allowance.signum() > 0 ? 13 : 0;
        if (rows.size() + allowanceCount > 1000) {
            add(missing, "events", "too_many_relevant_records");
            return new Prepared(owner.getId(), owner.getBalanceObservationId(), null, null, missing);
        }
        List<Event> events = new ArrayList<>();
        for (FinancialRecord row : rows) {
            String path = "records[" + row.getId() + "]";
            if (row.getSettlementDate() == null) add(missing, path + ".settlement_date", "required");
            if (row.getEventCurrency() == null) add(missing, path + ".currency", "required");
            else if (!row.getEventCurrency().equals(owner.getHomeCurrency())) add(missing, path + ".currency", "fx_not_supported");
            if (row.getCashState() == null) add(missing, path + ".cash_state", "required");
            if (row.getConfirmation() == null) add(missing, path + ".confirmation", "required");
            if (row.getIncludedInOpeningBalance() == null || owner.getBalanceObservationId() == null ||
                    !Objects.equals(owner.getBalanceObservationId(), row.getInclusionObservationId()))
                add(missing, path + ".included_in_opening_balance", "confirm_for_current_balance_observation");
            boolean inert = row.getCashState() == CashState.CANCELLED || row.getCashState() == CashState.FAILED ||
                    row.getCashState() == CashState.UNREALIZED || row.getCashState() == CashState.SETTLED;
            if (!inert && row.getConfirmation() == Confirmation.UNKNOWN)
                add(missing, path + ".confirmation", "cash_meaning_not_confirmed");
            if (!inert && row.getKind() != RecordKind.INCOME && row.getConfirmation() == Confirmation.UNCONFIRMED)
                add(missing, path + ".confirmation", "debit_obligation_must_be_confirmed");
            if (row.getCashState() == CashState.SETTLED && (row.getSettlementDate() == null ||
                    owner.getBalanceAsOfDate() == null || row.getSettlementDate().isAfter(owner.getBalanceAsOfDate()) ||
                    !Boolean.TRUE.equals(row.getIncludedInOpeningBalance())))
                add(missing, path, "settled_history_must_be_in_observed_balance");
            if (row.getCashState() != null && row.getCashState() != CashState.SETTLED &&
                    Boolean.TRUE.equals(row.getIncludedInOpeningBalance()))
                add(missing, path + ".included_in_opening_balance", "contradicts_declared_balance_basis");
            if (row.getKind() == RecordKind.INCOME && row.getCashState() == CashState.SCHEDULED &&
                    row.getConfirmation() == Confirmation.CONFIRMED && row.getSettlementDate() != null &&
                    row.getSettlementDate().isAfter(input.requestDate()) && row.getIncomeKind() == null)
                add(missing, path + ".income_kind", "future_income_type_required");
            events.add(new Event("record-" + row.getId(), row.getKind() == RecordKind.INCOME ? "Recorded income" : "Recorded expense",
                    row.getKind() == RecordKind.INCOME ? "credit" : "debit", new Money(row.getAmount()),
                    row.getEventCurrency(), row.getSettlementDate(), wire(row.getCashState()), wire(row.getConfirmation()),
                    row.getIncludedInOpeningBalance(), wire(row.getIncomeKind())));
        }
        if (!missing.isEmpty()) return new Prepared(owner.getId(), owner.getBalanceObservationId(), null, null, missing);
        for (int week = 0; week < allowanceCount; week++) {
            events.add(new Event("essential-allowance-" + week, "Weekly unlisted essentials", "debit",
                    new Money(allowance), owner.getHomeCurrency(), input.requestDate().plusWeeks(week),
                    "scheduled", "confirmed", false, null));
        }
        Snapshot snapshot = new Snapshot("1.0", "structured_full_payment_v1", "request-" + UUID.randomUUID(),
                "snapshot-" + UUID.randomUUID(), "subject-" + owner.getEngineSubjectRef(), Instant.now(),
                new Profile(owner.getHomeCurrency(), new Money(owner.getCurrentBalance()), new Money(owner.getMinimumReserve()),
                        owner.getBalanceAsOfDate(), owner.getBalanceBasis()),
                new Coverage(owner.getExpectedDebitsCompleteThrough(), true, false, wire(input.sameDayCashFlowOrdering())),
                events, new Purchase(input.itemName().trim(), input.requestDate(), input.amount(),
                        input.desiredCompletionDate(), input.planningGoal()));
        return new Prepared(owner.getId(), owner.getBalanceObservationId(), snapshot,
                SnapshotFingerprint.compute(snapshot, owner.getBalanceObservationId()), List.of());
    }
    private static void add(List<FieldIssue> fields, String path, String reason) { fields.add(new FieldIssue(path, reason)); }
}
