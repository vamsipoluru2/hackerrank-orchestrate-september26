package com.buyorwait.finance;

import static com.buyorwait.finance.FinancialFactsRequests.*;

import com.buyorwait.engine.EngineContracts.FieldIssue;
import com.buyorwait.engine.EngineContracts.Money;
import com.buyorwait.engine.FinancialSnapshotAssembler;
import com.buyorwait.user.AppUser;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.Valid;
import java.time.LocalDate;
import java.util.List;
import java.util.Objects;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/financial-facts")
public class FinancialFactsController {
    private final FinancialFactsService facts;
    private final FinancialSnapshotAssembler assembler;
    public FinancialFactsController(FinancialFactsService facts, FinancialSnapshotAssembler assembler) {
        this.facts = facts; this.assembler = assembler;
    }
    @GetMapping("/profile")
    ProfileView profile(Authentication auth) { return view(facts.profile(auth)); }
    @PutMapping("/profile")
    ProfileView profile(Authentication auth, @Valid @RequestBody ProfileInput input) { return view(facts.updateProfile(auth, input)); }
    @PutMapping("/coverage")
    ProfileView coverage(Authentication auth, @Valid @RequestBody CoverageInput input) { return view(facts.updateCoverage(auth, input)); }
    @GetMapping("/records")
    List<RecordView> records(Authentication auth) {
        AppUser owner = facts.profile(auth);
        return facts.listRecords(auth).stream().map(row -> view(row, owner)).toList();
    }
    @PutMapping("/records/{id}")
    RecordView record(Authentication auth, @PathVariable Long id, @Valid @RequestBody RecordFactsInput input) {
        FinancialRecord row = facts.updateRecord(auth, id, input);
        return view(row, facts.profile(auth));
    }
    @PostMapping("/snapshots")
    ResponseEntity<Preview> snapshot(Authentication auth, @Valid @RequestBody SnapshotInput input) {
        // The assembler's bounded transaction has ended before this response/future HTTP work.
        FinancialSnapshotAssembler.Prepared prepared = assembler.assemble(auth, input);
        return ResponseEntity.status(prepared.ready() ? 200 : 422).body(new Preview(
                prepared.outcome(), prepared.snapshotJson(),
                prepared.inputFingerprint(), prepared.missingInputs()));
    }
    public record Preview(String outcome, JsonNode snapshot, String inputFingerprint, List<FieldIssue> missingInputs) {}
    public record ProfileView(String homeCurrency, Money currentBalance, Money minimumReserve, LocalDate balanceAsOfDate,
                              String balanceBasis, Boolean financialProfileConfirmed,
                              Boolean expenseCoverageConfirmed, LocalDate expectedDebitsCompleteThrough,
                              Money weeklyEssentialAllowance) {}
    public record RecordView(Long id, RecordKind kind, String label, Money amount, LocalDate dueDate,
            RecordStatus status, LocalDate settlementDate, String currency, FinancialFactTypes.CashState cashState,
            FinancialFactTypes.Confirmation confirmation, FinancialFactTypes.IncomeKind incomeKind,
            Boolean includedInOpeningBalance, boolean balanceInclusionCurrent) {}
    private static ProfileView view(AppUser owner) {
        return new ProfileView(owner.getHomeCurrency(), new Money(owner.getCurrentBalance()), new Money(owner.getMinimumReserve()),
                owner.getBalanceAsOfDate(), owner.getBalanceBasis(), owner.getFinancialProfileConfirmed(),
                owner.getExpenseCoverageConfirmed(), owner.getExpectedDebitsCompleteThrough(),
                owner.getWeeklyEssentialAllowance() == null ? null : new Money(owner.getWeeklyEssentialAllowance()));
    }
    private static RecordView view(FinancialRecord row, AppUser owner) {
        return new RecordView(row.getId(), row.getKind(), row.getLabel(), new Money(row.getAmount()), row.getDueDate(),
                row.getStatus(), row.getSettlementDate(), row.getEventCurrency(), row.getCashState(), row.getConfirmation(),
                row.getIncomeKind(), row.getIncludedInOpeningBalance(), owner.getBalanceObservationId() != null &&
                Objects.equals(owner.getBalanceObservationId(), row.getInclusionObservationId()));
    }
}
