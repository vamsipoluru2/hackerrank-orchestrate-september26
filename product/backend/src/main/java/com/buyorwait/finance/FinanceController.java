package com.buyorwait.finance;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Digits;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api")
public class FinanceController {
    private final UserRepository users;
    private final FinancialRecordRepository records;
    private final PurchaseDecisionRepository decisions;

    public FinanceController(UserRepository users, FinancialRecordRepository records, PurchaseDecisionRepository decisions) {
        this.users = users;
        this.records = records;
        this.decisions = decisions;
    }

    @GetMapping("/profile")
    Map<String, Object> profile(Authentication auth) {
        return profileView(user(auth));
    }

    @PutMapping("/profile")
    @Transactional
    Map<String, Object> updateProfile(Authentication auth, @Valid @RequestBody ProfileRequest body) {
        AppUser owner = financialWriter(auth);
        owner.updateProfile(body.homeCurrency().toUpperCase(java.util.Locale.ROOT), body.currentBalance(), body.minimumReserve());
        return profileView(owner);
    }

    @GetMapping("/records")
    List<Map<String, Object>> listRecords(Authentication auth) {
        return records.findByOwnerIdOrderByDueDateAsc(user(auth).getId()).stream().map(this::recordView).toList();
    }

    @PostMapping("/records")
    @Transactional
    Map<String, Object> createRecord(Authentication auth, @Valid @RequestBody RecordRequest body) {
        AppUser owner = financialWriter(auth);
        owner.invalidateExpenseCoverage();
        FinancialRecord record = records.save(new FinancialRecord(owner, body.kind(), body.label().trim(), body.amount(),
                body.dueDate(), body.status(), body.flexible(), body.protectedExpense()));
        return recordView(record);
    }

    @DeleteMapping("/records/{id}")
    @Transactional
    Map<String, String> deleteRecord(Authentication auth, @PathVariable Long id) {
        AppUser owner = financialWriter(auth);
        if (records.deleteByIdAndOwnerId(id, owner.getId()) == 0) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Financial record not found");
        }
        owner.invalidateExpenseCoverage();
        return Map.of("status", "deleted");
    }

    @PostMapping("/decisions/check")
    @Transactional
    Map<String, Object> checkPurchase(Authentication auth, @Valid @RequestBody PurchaseRequest body) {
        throw new ResponseStatusException(HttpStatus.GONE, "Use the verified purchase forecast.");
    }

    @GetMapping("/decisions")
    List<Map<String, Object>> listDecisions(Authentication auth) {
        AppUser owner = user(auth);
        return decisions.findTop30ByOwnerIdOrderByCreatedAtDesc(owner.getId()).stream()
                .map(decision -> decisionView(decision, owner)).toList();
    }

    private AppUser user(Authentication auth) {
        return users.findByEmailIgnoreCase(auth.getName()).orElseThrow();
    }
    private AppUser financialWriter(Authentication auth) {
        return users.findForFinancialUpdate(auth.getName()).orElseThrow();
    }

    private Map<String, Object> profileView(AppUser user) {
        return Map.of("displayName", user.getDisplayName(), "homeCurrency", user.getHomeCurrency(),
                "currentBalance", user.getCurrentBalance(), "minimumReserve", user.getMinimumReserve());
    }

    private Map<String, Object> recordView(FinancialRecord record) {
        return Map.of("id", record.getId(), "kind", record.getKind(), "label", record.getLabel(), "amount", record.getAmount(),
                "dueDate", record.getDueDate(), "status", record.getStatus(), "flexible", record.isFlexible(),
                "protectedExpense", record.isProtectedExpense());
    }

    private Map<String, Object> decisionView(PurchaseDecision decision, AppUser owner) {
        return Map.of("id", decision.getId(), "itemName", decision.getItemName(), "requestedAmount", decision.getRequestedAmount(),
                "safeToPayNow", decision.getSafeToPayNow(), "status", decision.getStatus(),
                "recommendation", decision.getRecommendation(), "explanation", decision.getExplanation(),
                "createdAt", decision.getCreatedAt(), "currency", owner.getHomeCurrency());
    }

    record ProfileRequest(
            @NotBlank @Pattern(regexp = "[A-Za-z]{3}") String homeCurrency,
            @NotNull @DecimalMin("0.00") @Digits(integer = 17, fraction = 2) BigDecimal currentBalance,
            @NotNull @DecimalMin("0.00") @Digits(integer = 17, fraction = 2) BigDecimal minimumReserve) {}

    record RecordRequest(
            @NotNull RecordKind kind,
            @NotBlank @Size(max = 160) String label,
            @NotNull @DecimalMin(value = "0.01") @Digits(integer = 17, fraction = 2) BigDecimal amount,
            @NotNull LocalDate dueDate,
            @NotNull RecordStatus status,
            boolean flexible,
            boolean protectedExpense) {}

    record PurchaseRequest(
            @NotBlank @Size(max = 160) String itemName,
            @NotNull @DecimalMin(value = "0.01") BigDecimal amount) {}
}
