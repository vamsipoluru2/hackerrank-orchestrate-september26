package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.time.Instant;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;

class EmailVerificationServiceTest {
    private UserRepository users;
    private VerificationMailer mail;
    private EmailVerificationService service;
    private AppUser user;

    @BeforeEach
    void setup() {
        users = mock(UserRepository.class);
        mail = mock(VerificationMailer.class);
        service = new EmailVerificationService(users, mail, new BCryptPasswordEncoder(4));
        user = new AppUser("verification@example.invalid", "test-hash", "Synthetic User");
        when(users.saveAndFlush(any(AppUser.class))).thenAnswer(invocation -> invocation.getArgument(0));
    }

    @Test
    void registrationSendsSixDigitCodeAndStoresOnlyItsBcryptHash() {
        Instant before = Instant.now();
        service.register(user);
        ArgumentCaptor<String> token = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(user.getEmail()), token.capture());
        assertThat(token.getValue()).matches("[0-9]{6}");
        assertThat(new BCryptPasswordEncoder().matches(token.getValue(), user.getEmailVerificationHash())).isTrue();
        assertThat(user.isEmailVerified()).isFalse();
        assertThat(user.getEmailVerificationExpiresAt()).isAfter(before.plusSeconds(299));
    }

    @Test
    void validConfirmationConsumesTokenAndRejectsReplay() {
        String token = "a".repeat(43);
        String hash = EmailVerificationService.hash(token);
        user.issueEmailVerification(hash, Instant.now().plusSeconds(30), Instant.now());
        when(users.findByVerificationHash(hash)).thenAnswer(invocation ->
                ReflectionTestUtils.getField(user, "emailVerificationHash") == null
                        ? Optional.empty() : Optional.of(user));
        service.confirm(token);
        assertThat(user.isEmailVerified()).isTrue();
        assertThat(ReflectionTestUtils.getField(user, "emailVerificationHash")).isNull();
        assertThatThrownBy(() -> service.confirm(token)).isInstanceOf(EmailVerificationService.InvalidLink.class);
    }

    @Test
    void expiredTokenCannotVerifyUser() {
        String token = "b".repeat(43);
        user.issueEmailVerification(EmailVerificationService.hash(token), Instant.now().minusSeconds(1), Instant.now());
        when(users.findByVerificationHash(any())).thenReturn(Optional.of(user));
        assertThatThrownBy(() -> service.confirm(token)).isInstanceOf(EmailVerificationService.InvalidLink.class);
        assertThat(user.isEmailVerified()).isFalse();
    }

    @Test
    void resendCooldownAndVerifiedAccountDoNotSendMail() {
        user.issueEmailVerification("hash", Instant.now().plusSeconds(100), Instant.now());
        when(users.findForEmailVerification(user.getEmail())).thenReturn(Optional.of(user));
        service.resend(user.getEmail());
        user.verifyEmail();
        service.resend(user.getEmail());
        verifyNoInteractions(mail);
    }

    @Test
    void resendAfterCooldownReplacesPreviousToken() {
        user.issueEmailVerification("old-hash", Instant.now().minusSeconds(1), Instant.now().minusSeconds(61));
        when(users.findForEmailVerification(user.getEmail())).thenReturn(Optional.of(user));
        service.resend(user.getEmail());
        ArgumentCaptor<String> token = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(user.getEmail()), token.capture());
        assertThat(ReflectionTestUtils.getField(user, "emailVerificationHash")).isNotEqualTo("old-hash")
                .asString().startsWith("$2");
    }

    @Test
    void registrationCodeConfirmsOnceAndDoesNotAuthenticate() {
        service.register(user);
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(user.getEmail()), code.capture());
        when(users.findForEmailVerification(user.getEmail())).thenReturn(Optional.of(user));
        service.confirmCode(user.getEmail(), code.getValue());
        assertThat(user.isEmailVerified()).isTrue();
        assertThat(user.getEmailVerificationHash()).isNull();
        assertThatThrownBy(() -> service.confirmCode(user.getEmail(), code.getValue()))
                .isInstanceOf(EmailVerificationService.InvalidCode.class);
    }

    @Test
    void fiveWrongCodesConsumeChallenge() {
        user.issueEmailVerification(new BCryptPasswordEncoder(4).encode("123456"), Instant.now().plusSeconds(300), Instant.now());
        when(users.findForEmailVerification(user.getEmail())).thenReturn(Optional.of(user));
        for (int attempt = 1; attempt <= 5; attempt++) {
            assertThatThrownBy(() -> service.confirmCode(user.getEmail(), "654321"))
                    .isInstanceOf(EmailVerificationService.InvalidCode.class);
            assertThat(user.getEmailVerificationAttempts()).isEqualTo(attempt);
        }
        assertThat(user.getEmailVerificationHash()).isNull();
        assertThatThrownBy(() -> service.confirmCode(user.getEmail(), "123456"))
                .isInstanceOf(EmailVerificationService.InvalidCode.class);
        assertThat(user.isEmailVerified()).isFalse();
    }

    @Test
    void expiredCodeAndUnknownEmailAreRejected() {
        user.issueEmailVerification(new BCryptPasswordEncoder(4).encode("123456"), Instant.now().minusSeconds(1), Instant.now());
        when(users.findForEmailVerification(user.getEmail())).thenReturn(Optional.of(user));
        assertThatThrownBy(() -> service.confirmCode(user.getEmail(), "123456"))
                .isInstanceOf(EmailVerificationService.InvalidCode.class);
        assertThatThrownBy(() -> service.confirmCode("unknown@example.invalid", "123456"))
                .isInstanceOf(EmailVerificationService.InvalidCode.class);
        assertThat(user.isEmailVerified()).isFalse();
    }

    @Test
    void resendResetsExhaustedAttempts() {
        user.issueEmailVerification(new BCryptPasswordEncoder(4).encode("123456"), Instant.now().plusSeconds(300), Instant.now().minusSeconds(61));
        when(users.findForEmailVerification(user.getEmail())).thenReturn(Optional.of(user));
        for (int i=0; i<5; i++) user.failEmailVerification();
        service.resend(user.getEmail());
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(user.getEmail()), code.capture());
        assertThat(user.getEmailVerificationAttempts()).isZero();
        service.confirmCode(user.getEmail(), code.getValue());
        assertThat(user.isEmailVerified()).isTrue();
    }
}
