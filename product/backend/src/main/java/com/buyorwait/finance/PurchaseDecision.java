package com.buyorwait.finance;

import com.buyorwait.user.AppUser;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.math.BigDecimal;
import java.time.Instant;

@Entity
@Table(name = "purchase_decision")
public class PurchaseDecision {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(optional = false)
    @JoinColumn(name = "owner_id", nullable = false)
    private AppUser owner;

    @Column(name = "item_name", nullable = false, length = 160)
    private String itemName;

    @Column(name = "requested_amount", nullable = false, precision = 19, scale = 2)
    private BigDecimal requestedAmount;

    @Column(name = "safe_to_pay_now", nullable = false, precision = 19, scale = 2)
    private BigDecimal safeToPayNow;

    @Column(nullable = false, length = 24)
    private String status;

    @Column(nullable = false, length = 24)
    private String recommendation;

    @Column(nullable = false, length = 600)
    private String explanation;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt = Instant.now();

    protected PurchaseDecision() {}

    public PurchaseDecision(AppUser owner, String itemName, BigDecimal requestedAmount, BigDecimal safeToPayNow,
            String status, String recommendation, String explanation) {
        this.owner = owner;
        this.itemName = itemName;
        this.requestedAmount = requestedAmount;
        this.safeToPayNow = safeToPayNow;
        this.status = status;
        this.recommendation = recommendation;
        this.explanation = explanation;
    }

    public Long getId() { return id; }
    public String getItemName() { return itemName; }
    public BigDecimal getRequestedAmount() { return requestedAmount; }
    public BigDecimal getSafeToPayNow() { return safeToPayNow; }
    public String getStatus() { return status; }
    public String getRecommendation() { return recommendation; }
    public String getExplanation() { return explanation; }
    public Instant getCreatedAt() { return createdAt; }
}