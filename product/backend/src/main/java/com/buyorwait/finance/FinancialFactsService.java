package com.buyorwait.finance;

import static com.buyorwait.finance.FinancialFactsRequests.*;
import static com.buyorwait.finance.FinancialFactTypes.*;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.time.LocalDate;
import java.util.List;
import org.springframework.data.domain.Pageable;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class FinancialFactsService {
    private final UserRepository users;
    private final FinancialRecordRepository records;
    public FinancialFactsService(UserRepository users, FinancialRecordRepository records) {
        this.users = users; this.records = records;
    }
    @Transactional(readOnly = true, timeout = 5)
    public AppUser profile(Authentication auth) { return reader(auth); }

    @Transactional(timeout = 5)
    public AppUser updateProfile(Authentication auth, ProfileInput input) {
        FinancialDates.requireSupported(input.balanceAsOfDate(), "balanceAsOfDate");
        if (input.balanceAsOfDate().isAfter(LocalDate.of(9999, 10, 2)))
            throw new FinancialFactsException("balanceAsOfDate", "forecast_date_out_of_range");
        AppUser owner = writer(auth);
        owner.updateProfile(input.homeCurrency(), input.currentBalance().value(), input.minimumReserve().value());
        owner.confirmFinancialProfile(input.balanceAsOfDate(), input.balanceBasis());
        return owner;
    }
    @Transactional(readOnly = true, timeout = 5)
    public List<FinancialRecord> listRecords(Authentication auth) {
        // An owner-filtered list; snapshot assembly uses its separate capped query.
        return records.findByOwnerIdOrderByDueDateAsc(reader(auth).getId());
    }
    public record UpcomingTotal(RecordKind kind, String currency, String amount, long count) {}
    public record RecordSummary(long totalRecords, List<UpcomingTotal> upcoming) {}

    @Transactional(readOnly = true, timeout = 5)
    public PageView<FinancialFactsController.EntryView> page(Authentication auth, String query, RecordKind kind,
                                                           RecordStatus status, Pageable page) {
        AppUser owner = reader(auth);
        return PageView.of(records.search(owner.getId(), query, kind, status, page)
                .map(row -> FinancialFactsController.entryView(row, owner)));
    }

    @Transactional(readOnly = true, timeout = 5)
    public RecordSummary summary(Authentication auth) {
        Long ownerId = reader(auth).getId();
        return new RecordSummary(records.countByOwnerId(ownerId),
                records.groupByKindAndCurrency(ownerId, RecordStatus.UPCOMING).stream()
                        .map(r -> new UpcomingTotal(r.getKind(), r.getCurrency(),
                                r.getCurrency() == null ? null : r.getAmount().toPlainString(), r.getCount())).toList());
    }

    @Transactional(readOnly = true, timeout = 5)
    public FinancialFactsController.EntryView entry(Authentication auth, Long id) {
        AppUser owner = reader(auth);
        return FinancialFactsController.entryView(findRecord(owner, id), owner);
    }

    @Transactional(timeout = 5)
    public FinancialFactsController.EntryView saveEntry(Authentication auth, Long id, EntryInput input) {
        AppUser owner = writer(auth);
        var base = input.record();
        FinancialDates.requireSupported(base.dueDate(), "dueDate");
        validateRecord(owner, base.kind(), input.facts());
        FinancialRecord row;
        if (id == null) {
            row = new FinancialRecord(owner, base.kind(), base.label().trim(), base.amount(), base.dueDate(),
                    base.status(), base.flexible(), base.protectedExpense());
        } else {
            row = findRecord(owner, id);
            row.updateEntry(base.kind(), base.label().trim(), base.amount(), base.dueDate(),
                    base.status(), base.flexible(), base.protectedExpense());
        }
        applyRecordFacts(owner, row, input.facts());
        if (id == null) row = records.save(row);
        return FinancialFactsController.entryView(row, owner);
    }

    @Transactional(timeout = 5)
    public FinancialRecord updateRecord(Authentication auth, Long recordId, RecordFactsInput input) {
        AppUser owner = writer(auth);
        FinancialRecord record = findRecord(owner, recordId);
        validateRecord(owner, record.getKind(), input);
        applyRecordFacts(owner, record, input);
        return record;
    }

    private static void validateRecord(AppUser owner, RecordKind kind, RecordFactsInput input) {
        FinancialDates.requireSupported(input.settlementDate(), "settlementDate");
        if (owner.getBalanceObservationId() == null)
            throw new FinancialFactsException("profile.balanceAsOfDate", "confirm_profile_before_balance_inclusion");
        if (!owner.getHomeCurrency().equals(input.currency()))
            throw new FinancialFactsException("currency", "fx_not_supported");
        if ((input.cashState() == CashState.SETTLED) != input.includedInOpeningBalance())
            throw new FinancialFactsException("includedInOpeningBalance", "contradicts_settled_cash_basis");
        if (input.cashState() == CashState.SETTLED && input.settlementDate().isAfter(owner.getBalanceAsOfDate()))
            throw new FinancialFactsException("settlementDate", "settled_after_balance_observation");
        if (kind != RecordKind.INCOME && input.incomeKind() != null)
            throw new FinancialFactsException("incomeKind", "only_applicable_to_income");
        if (kind == RecordKind.INCOME && input.cashState() == CashState.SCHEDULED &&
                input.confirmation() == Confirmation.CONFIRMED && input.incomeKind() == null)
            throw new FinancialFactsException("incomeKind", "required_for_confirmed_scheduled_credit");
    }

    private static void applyRecordFacts(AppUser owner, FinancialRecord record, RecordFactsInput input) {
        record.updateEngineFacts(input.settlementDate(), input.currency(), input.cashState(), input.confirmation(),
                input.incomeKind(), input.includedInOpeningBalance(), owner.getBalanceObservationId());
        owner.invalidateExpenseCoverage();
    }

    private FinancialRecord findRecord(AppUser owner, Long id) {
        return records.findByIdAndOwnerId(id, owner.getId()).orElseThrow(
                () -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Financial record not found"));
    }

    @Transactional(timeout = 5)
    public AppUser updateCoverage(Authentication auth, CoverageInput input) {
        FinancialDates.requireSupported(input.expectedDebitsCompleteThrough(), "expectedDebitsCompleteThrough");
        if (Boolean.TRUE.equals(input.confirmedByUser()) && input.weeklyEssentialAllowance() == null)
            throw new FinancialFactsException("weeklyEssentialAllowance", "confirm_allowance_or_explicit_zero");
        AppUser owner = writer(auth);
        owner.confirmExpenseCoverage(input.expectedDebitsCompleteThrough(), input.confirmedByUser(),
                input.weeklyEssentialAllowance() == null ? null : input.weeklyEssentialAllowance().value());
        return owner;
    }
    private AppUser reader(Authentication auth) {
        return users.findByEmailIgnoreCase(auth.getName()).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.UNAUTHORIZED));
    }
    private AppUser writer(Authentication auth) {
        return users.findForFinancialUpdate(auth.getName()).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.UNAUTHORIZED));
    }
}
