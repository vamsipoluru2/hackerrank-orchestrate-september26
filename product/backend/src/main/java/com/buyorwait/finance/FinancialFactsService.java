package com.buyorwait.finance;

import static com.buyorwait.finance.FinancialFactsRequests.*;
import static com.buyorwait.finance.FinancialFactTypes.*;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.time.LocalDate;
import java.util.List;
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
    @Transactional(timeout = 5)
    public FinancialRecord updateRecord(Authentication auth, Long recordId, RecordFactsInput input) {
        FinancialDates.requireSupported(input.settlementDate(), "settlementDate");
        AppUser owner = writer(auth);
        FinancialRecord record = records.findByIdAndOwnerId(recordId, owner.getId()).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.NOT_FOUND, "Financial record not found"));
        if (owner.getBalanceObservationId() == null)
            throw new FinancialFactsException("profile.balanceAsOfDate", "confirm_profile_before_balance_inclusion");
        if (!owner.getHomeCurrency().equals(input.currency()))
            throw new FinancialFactsException("currency", "fx_not_supported");
        if ((input.cashState() == CashState.SETTLED) != input.includedInOpeningBalance())
            throw new FinancialFactsException("includedInOpeningBalance", "contradicts_settled_cash_basis");
        if (input.cashState() == CashState.SETTLED && input.settlementDate().isAfter(owner.getBalanceAsOfDate()))
            throw new FinancialFactsException("settlementDate", "settled_after_balance_observation");
        if (record.getKind() != RecordKind.INCOME && input.incomeKind() != null)
            throw new FinancialFactsException("incomeKind", "only_applicable_to_income");
        if (record.getKind() == RecordKind.INCOME && input.cashState() == CashState.SCHEDULED &&
                input.confirmation() == Confirmation.CONFIRMED && input.incomeKind() == null)
            throw new FinancialFactsException("incomeKind", "required_for_confirmed_scheduled_credit");
        record.updateEngineFacts(input.settlementDate(), input.currency(), input.cashState(), input.confirmation(),
                input.incomeKind(), input.includedInOpeningBalance(), owner.getBalanceObservationId());
        owner.invalidateExpenseCoverage();
        return record;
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
