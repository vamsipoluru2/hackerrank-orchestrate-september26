package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.*;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

/** Opt-in: uses the configured PostgreSQL and applies Flyway migrations. Never sends mail. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@EnabledIfEnvironmentVariable(named = "RUN_POSTGRES_TESTS", matches = "true")
class EmailVerificationPostgresTest {
    @Autowired EmailVerificationService verification;
    @Autowired UserRepository users;
    @Autowired JdbcTemplate jdbc;
    @Autowired LoginOtpService loginOtp;
    @MockitoBean VerificationMailer mail;
    private final String email = "verification-pg-" + UUID.randomUUID() + "@example.invalid";

    @AfterEach
    void removeOnlyThisTestsAccount() {
        users.findByEmailIgnoreCase(email).ifPresent(users::delete);
    }

    @Test
    void confirmationPersistsAndCodeCannotBeReplayed() {
        verification.register(new AppUser(email, "synthetic-test-hash", "Synthetic Verification Test"));
        ArgumentCaptor<String> token = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(email), token.capture());
        assertThat(users.findByEmailIgnoreCase(email).orElseThrow().isEmailVerified()).isFalse();
        String hash = jdbc.queryForObject("select email_verification_hash from app_user where email=?", String.class, email);
        assertThat(new org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder().matches(token.getValue(), hash)).isTrue();
        verification.confirmCode(email, token.getValue());
        assertThat(users.findByEmailIgnoreCase(email).orElseThrow().isEmailVerified()).isTrue();
        assertThatThrownBy(() -> verification.confirmCode(email, token.getValue())).isInstanceOf(EmailVerificationService.InvalidCode.class);
    }

    @Test
    void failedEmailDeliveryRollsBackRegistration() {
        doThrow(new VerificationMailer.DeliveryUnavailable()).when(mail).sendRegistrationOtp(anyString(), anyString());
        assertThatThrownBy(() -> verification.register(new AppUser(email, "synthetic-test-hash", "Synthetic Verification Test")))
                .isInstanceOf(VerificationMailer.DeliveryUnavailable.class);
        assertThat(users.existsByEmailIgnoreCase(email)).isFalse();
    }

    @Test
    void otpWrongAttemptsCommitAndLimitCannotBeBypassed() {
        AppUser user = new AppUser(email, "synthetic-test-hash", "Synthetic OTP Test");
        user.verifyEmail();
        users.saveAndFlush(user);
        String challenge = loginOtp.begin(email);
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendLoginOtp(eq(email), code.capture());
        String wrong = code.getValue().equals("000000") ? "999999" : "000000";
        for (int i=1; i<=5; i++) {
            assertThatThrownBy(() -> loginOtp.confirm(challenge, wrong)).isInstanceOf(LoginOtpService.InvalidOtp.class);
            assertThat(users.findByEmailIgnoreCase(email).orElseThrow().getLoginOtpAttempts()).isEqualTo(i);
        }
        assertThatThrownBy(() -> loginOtp.confirm(challenge, code.getValue())).isInstanceOf(LoginOtpService.InvalidOtp.class);
    }

    @Test
    void otpSuccessIsPersistentlySingleUse() {
        AppUser user = new AppUser(email, "synthetic-test-hash", "Synthetic OTP Test");
        user.verifyEmail();
        users.saveAndFlush(user);
        String challenge = loginOtp.begin(email);
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendLoginOtp(eq(email), code.capture());
        loginOtp.confirm(challenge, code.getValue());
        assertThat(users.findByEmailIgnoreCase(email).orElseThrow().getLoginOtpHash()).isNull();
        assertThatThrownBy(() -> loginOtp.confirm(challenge, code.getValue())).isInstanceOf(LoginOtpService.InvalidOtp.class);
    }

    @Test
    void registrationWrongAttemptsPersistAndCannotBeBypassed() {
        verification.register(new AppUser(email, "synthetic-test-hash", "Synthetic Verification Test"));
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(email), code.capture());
        String wrong = code.getValue().equals("000000") ? "999999" : "000000";
        for (int attempt=1; attempt<=5; attempt++) {
            assertThatThrownBy(() -> verification.confirmCode(email, wrong)).isInstanceOf(EmailVerificationService.InvalidCode.class);
            assertThat(users.findByEmailIgnoreCase(email).orElseThrow().getEmailVerificationAttempts()).isEqualTo(attempt);
        }
        assertThatThrownBy(() -> verification.confirmCode(email, code.getValue())).isInstanceOf(EmailVerificationService.InvalidCode.class);
        assertThat(users.findByEmailIgnoreCase(email).orElseThrow().isEmailVerified()).isFalse();
    }
}
