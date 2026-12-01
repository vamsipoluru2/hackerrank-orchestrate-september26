package com.buyorwait.finance;

import com.buyorwait.user.AppUser;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;
import com.buyorwait.finance.FinancialFactTypes.*;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "financial_record")
public class FinancialRecord {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(optional = false)
    @JoinColumn(name = "owner_id", nullable = false)
    private AppUser owner;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 16)
    private RecordKind kind;

    @Column(nullable = false, length = 160)
    private String label;

    @Column(nullable = false, precision = 19, scale = 2)
    private BigDecimal amount;

    @Column(name = "due_date", nullable = false)
    private LocalDate dueDate;

    @Enumerated(EnumType.STRING)
    @Column(name = "record_status", nullable = false, length = 16)
    private RecordStatus status;

    @Column(nullable = false)
    private boolean flexible;

    @Column(name = "protected_expense", nullable = false)
    private boolean protectedExpense;

    @Column(name = "settlement_date") private LocalDate settlementDate;
    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "event_currency", length = 3) private String eventCurrency;
    @Enumerated(EnumType.STRING) @Column(name = "cash_state", length = 16) private CashState cashState;
    @Enumerated(EnumType.STRING) @Column(name = "confirmation", length = 16) private Confirmation confirmation;
    @Enumerated(EnumType.STRING) @Column(name = "income_kind", length = 24) private IncomeKind incomeKind;
    @Column(name = "included_in_opening_balance") private Boolean includedInOpeningBalance;
    @Column(name = "inclusion_observation_id") private UUID inclusionObservationId;

    public LocalDate getSettlementDate() { return settlementDate; }
    public String getEventCurrency() { return eventCurrency; }
    public CashState getCashState() { return cashState; }
    public Confirmation getConfirmation() { return confirmation; }
    public IncomeKind getIncomeKind() { return incomeKind; }
    public Boolean getIncludedInOpeningBalance() { return includedInOpeningBalance; }
    public UUID getInclusionObservationId() { return inclusionObservationId; }
    public void updateEngineFacts(LocalDate settlementDate, String currency, CashState state,
            Confirmation confirmation, IncomeKind incomeKind, Boolean included, UUID observation) {
        this.settlementDate = settlementDate;
        this.eventCurrency = currency;
        this.cashState = state;
        this.confirmation = confirmation;
        this.incomeKind = incomeKind;
        this.includedInOpeningBalance = included;
        this.inclusionObservationId = observation;
    }

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt = Instant.now();

    protected FinancialRecord() {}

    public FinancialRecord(AppUser owner, RecordKind kind, String label, BigDecimal amount, LocalDate dueDate,
            RecordStatus status, boolean flexible, boolean protectedExpense) {
        this.owner = owner;
        updateEntry(kind, label, amount, dueDate, status, flexible, protectedExpense);
    }

    void updateEntry(RecordKind kind, String label, BigDecimal amount, LocalDate dueDate,
            RecordStatus status, boolean flexible, boolean protectedExpense) {
        this.kind = kind;
        this.label = label;
        this.amount = amount;
        this.dueDate = dueDate;
        this.status = status;
        this.flexible = flexible;
        this.protectedExpense = protectedExpense;
    }

    public Long getId() { return id; }
    public RecordKind getKind() { return kind; }
    public String getLabel() { return label; }
    public BigDecimal getAmount() { return amount; }
    public LocalDate getDueDate() { return dueDate; }
    public RecordStatus getStatus() { return status; }
    public boolean isFlexible() { return flexible; }
    public boolean isProtectedExpense() { return protectedExpense; }
}
