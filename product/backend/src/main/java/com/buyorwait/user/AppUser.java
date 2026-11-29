package com.buyorwait.user;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

@Entity
@Table(name = "app_user")
public class AppUser implements UserDetails {
    private static final long serialVersionUID = -4692019161026479324L;

    @Column(name = "login_otp_hash", length = 100)
    private String loginOtpHash;
    @Column(name = "login_otp_challenge_hash", length = 64)
    private String loginOtpChallengeHash;
    @Column(name = "login_otp_expires_at")
    private Instant loginOtpExpiresAt;
    @Column(name = "login_otp_sent_at")
    private Instant loginOtpSentAt;
    @Column(name = "login_otp_attempts", nullable = false)
    private int loginOtpAttempts;
    @Column(name = "google_subject", length = 255, unique = true)
    private String googleSubject;

    public String getLoginOtpHash() { return loginOtpHash; }
    public Instant getLoginOtpExpiresAt() { return loginOtpExpiresAt; }
    public Instant getLoginOtpSentAt() { return loginOtpSentAt; }
    public int getLoginOtpAttempts() { return loginOtpAttempts; }
    public void setGoogleSubject(String subject) { googleSubject = subject; }
    public void issueLoginOtp(String hash, String challengeHash, Instant now) {
        loginOtpHash = hash;
        loginOtpChallengeHash = challengeHash;
        loginOtpExpiresAt = now.plusSeconds(300);
        loginOtpSentAt = now;
        loginOtpAttempts = 0;
    }
    public void failLoginOtp() {
        loginOtpAttempts++;
        if (loginOtpAttempts >= 5) clearLoginOtp();
    }
    public void clearLoginOtp() {
        loginOtpHash = null;
        loginOtpChallengeHash = null;
        loginOtpExpiresAt = null;
    }

    @Column(name = "email_verified", nullable = false)
    private boolean emailVerified;

    @Column(name = "email_verification_hash", length = 100)
    private String emailVerificationHash;

    @Column(name = "email_verification_attempts", nullable = false)
    private int emailVerificationAttempts;

    @Column(name = "email_verification_expires_at")
    private Instant emailVerificationExpiresAt;

    @Column(name = "email_verification_sent_at")
    private Instant emailVerificationSentAt;

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, unique = true, length = 320)
    private String email;

    @Column(name = "password_hash", nullable = false, length = 100)
    private String passwordHash;

    @Column(name = "display_name", nullable = false, length = 120)
    private String displayName;

    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "home_currency", nullable = false, length = 3)
    private String homeCurrency = "INR";

    @Column(name = "current_balance", nullable = false, precision = 19, scale = 2)
    private BigDecimal currentBalance = BigDecimal.ZERO;

    @Column(name = "minimum_reserve", nullable = false, precision = 19, scale = 2)
    private BigDecimal minimumReserve = BigDecimal.ZERO;

    @Column(name = "financial_profile_confirmed") private Boolean financialProfileConfirmed;
    @Column(name = "balance_as_of_date") private LocalDate balanceAsOfDate;
    @Column(name = "balance_basis", length = 64) private String balanceBasis;
    @Column(name = "balance_observation_id") private UUID balanceObservationId;
    @Column(name = "engine_subject_ref") private UUID engineSubjectRef;
    @Column(name = "expense_coverage_confirmed") private Boolean expenseCoverageConfirmed;
    @Column(name = "expected_debits_complete_through") private LocalDate expectedDebitsCompleteThrough;
    @Column(name = "weekly_essential_allowance", precision = 19, scale = 2) private BigDecimal weeklyEssentialAllowance;
    @Column(nullable = false, length = 16) private String role = "USER";

    public Boolean getFinancialProfileConfirmed() { return financialProfileConfirmed; }
    public LocalDate getBalanceAsOfDate() { return balanceAsOfDate; }
    public String getBalanceBasis() { return balanceBasis; }
    public UUID getBalanceObservationId() { return balanceObservationId; }
    public UUID getEngineSubjectRef() { return engineSubjectRef; }
    public Boolean getExpenseCoverageConfirmed() { return expenseCoverageConfirmed; }
    public LocalDate getExpectedDebitsCompleteThrough() { return expectedDebitsCompleteThrough; }
    public BigDecimal getWeeklyEssentialAllowance() { return weeklyEssentialAllowance; }
    public void confirmFinancialProfile(LocalDate observed, String basis) {
        financialProfileConfirmed = true;
        balanceAsOfDate = observed;
        balanceBasis = basis;
        balanceObservationId = UUID.randomUUID();
        if (engineSubjectRef == null) engineSubjectRef = UUID.randomUUID();
        invalidateExpenseCoverage();
    }
    public void confirmExpenseCoverage(LocalDate through, boolean confirmed) {
        confirmExpenseCoverage(through, confirmed, null);
    }
    public void confirmExpenseCoverage(LocalDate through, boolean confirmed, BigDecimal allowance) {
        expectedDebitsCompleteThrough = through;
        expenseCoverageConfirmed = confirmed;
        weeklyEssentialAllowance = allowance;
    }
    public void invalidateExpenseCoverage() { expenseCoverageConfirmed = false; }

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt = Instant.now();

    protected AppUser() {}

    public AppUser(String email, String passwordHash, String displayName) {
        this.email = email;
        this.passwordHash = passwordHash;
        this.displayName = displayName;
    }

    public Long getId() { return id; }
    public boolean isEmailVerified() { return emailVerified; }
    public Instant getEmailVerificationExpiresAt() { return emailVerificationExpiresAt; }
    public Instant getEmailVerificationSentAt() { return emailVerificationSentAt; }
    public String getEmailVerificationHash() { return emailVerificationHash; }
    public int getEmailVerificationAttempts() { return emailVerificationAttempts; }
    public void failEmailVerification() {
        emailVerificationAttempts++;
        if (emailVerificationAttempts >= 5) {
            emailVerificationHash = null;
            emailVerificationExpiresAt = null;
        }
    }

    public void issueEmailVerification(String hash, Instant expiresAt, Instant sentAt) {
        this.emailVerificationHash = hash;
        this.emailVerificationExpiresAt = expiresAt;
        this.emailVerificationSentAt = sentAt;
        this.emailVerificationAttempts = 0;
    }

    public void verifyEmail() {
        emailVerified = true;
        emailVerificationHash = null;
        emailVerificationExpiresAt = null;
    }
    public String getEmail() { return email; }
    public String getRole() { return role; }
    public String getDisplayName() { return displayName; }
    public String getHomeCurrency() { return homeCurrency; }
    public BigDecimal getCurrentBalance() { return currentBalance; }
    public BigDecimal getMinimumReserve() { return minimumReserve; }

    public void updateProfile(String homeCurrency, BigDecimal currentBalance, BigDecimal minimumReserve) {
        this.homeCurrency = homeCurrency;
        this.currentBalance = currentBalance;
        this.minimumReserve = minimumReserve;
        // Legacy writes cannot silently inherit a previous V1 observation/acknowledgement.
        financialProfileConfirmed = null;
        balanceAsOfDate = null;
        balanceBasis = null;
        balanceObservationId = null;
        invalidateExpenseCoverage();
    }

    @Override
    public String getUsername() { return email; }

    @Override
    public String getPassword() { return passwordHash; }

    @Override
    public java.util.Collection<? extends GrantedAuthority> getAuthorities() {
        return java.util.List.of(new org.springframework.security.core.authority.SimpleGrantedAuthority("ROLE_" + role));
    }

    @Override
    public boolean isAccountNonExpired() { return true; }

    @Override
    public boolean isAccountNonLocked() { return true; }

    @Override
    public boolean isCredentialsNonExpired() { return true; }

    @Override
    public boolean isEnabled() { return true; }
}
