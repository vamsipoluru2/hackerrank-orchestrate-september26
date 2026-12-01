package com.buyorwait.finance;

import static com.buyorwait.finance.FinancialFactsRequests.*;

import com.buyorwait.engine.EngineContracts.FieldIssue;
import com.buyorwait.engine.EngineContracts.Money;
import com.buyorwait.engine.FinancialSnapshotAssembler;
import com.buyorwait.user.AppUser;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.annotation.JsonUnwrapped;
import jakarta.validation.Valid;
import java.time.LocalDate;
import java.util.List;
import java.util.Objects;
import org.springframework.data.domain.Sort;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.server.ResponseStatusException;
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
    @GetMapping("/records/page")
    PageView<EntryView> page(Authentication auth, @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "12") int size, @RequestParam(defaultValue = "") String q,
            @RequestParam(required = false) RecordKind kind, @RequestParam(required = false) RecordStatus status,
            @RequestParam(defaultValue = "due") String sort) {
        Sort order = switch (sort) {
            case "due" -> Sort.by("dueDate", "id");
            case "due_desc" -> Sort.by(Sort.Direction.DESC, "dueDate", "id");
            case "newest" -> Sort.by(Sort.Direction.DESC, "createdAt", "id");
            case "amount" -> Sort.by(Sort.Order.asc("eventCurrency"), Sort.Order.desc("amount"), Sort.Order.desc("id"));
            default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Unsupported record sort.");
        };
        return facts.page(auth, PageView.search(q), kind, status, PageView.request(page, size, 12, order));
    }
    @GetMapping("/records/summary")
    FinancialFactsService.RecordSummary summary(Authentication auth) { return facts.summary(auth); }

    @GetMapping("/records/{id}")
    EntryView entry(Authentication auth, @PathVariable Long id) { return facts.entry(auth, id); }

    @PostMapping("/records")
    @ResponseStatus(HttpStatus.CREATED)
    EntryView create(Authentication auth, @Valid @RequestBody EntryInput input) {
        return facts.saveEntry(auth, null, input);
    }

    @PutMapping("/records/{id}/entry")
    EntryView update(Authentication auth, @PathVariable Long id, @Valid @RequestBody EntryInput input) {
        return facts.saveEntry(auth, id, input);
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
    public record EntryView(@JsonUnwrapped RecordView record, boolean flexible, boolean protectedExpense) {}
    static EntryView entryView(FinancialRecord row, AppUser owner) {
        return new EntryView(view(row, owner), row.isFlexible(), row.isProtectedExpense());
    }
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
