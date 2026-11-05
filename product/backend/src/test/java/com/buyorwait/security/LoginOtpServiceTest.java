package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.time.Instant;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.test.util.ReflectionTestUtils;

class LoginOtpServiceTest {
    private UserRepository users;
    private VerificationMailer mail;
    private BCryptPasswordEncoder encoder;
    private LoginOtpService service;
    private AppUser user;
    @BeforeEach void setup() {
        users = mock(UserRepository.class);
        mail = mock(VerificationMailer.class);
        encoder = new BCryptPasswordEncoder(4);
        service = new LoginOtpService(users, mail, encoder);
        user = new AppUser("otp@example.invalid", "test-hash", "Synthetic OTP");
        user.verifyEmail();
        when(users.findForEmailVerification(user.getEmail())).thenReturn(Optional.of(user));
        when(users.findByLoginOtpChallenge(anyString())).thenAnswer(invocation ->
                invocation.getArgument(0).equals(ReflectionTestUtils.getField(user, "loginOtpChallengeHash"))
                        ? Optional.of(user) : Optional.empty());
    }
    @Test void codeIsHashedAndSingleUse() {
        String challenge = service.begin(user.getEmail());
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendLoginOtp(eq(user.getEmail()), code.capture());
        assertThat(code.getValue().length()).isEqualTo(6);
        assertThat(encoder.matches(code.getValue(), user.getLoginOtpHash())).isTrue();
        assertThat(service.confirm(challenge, code.getValue())).isSameAs(user);
        assertThatThrownBy(() -> service.confirm(challenge, code.getValue())).isInstanceOf(LoginOtpService.InvalidOtp.class);
    }
    @Test void expiresAndRejectsAnotherBrowserChallenge() {
        String challenge = service.begin(user.getEmail());
        assertThatThrownBy(() -> service.confirm("another-browser", "123456")).isInstanceOf(LoginOtpService.InvalidOtp.class);
        ReflectionTestUtils.setField(user, "loginOtpExpiresAt", Instant.now().minusSeconds(1));
        assertThatThrownBy(() -> service.confirm(challenge, "123456")).isInstanceOf(LoginOtpService.InvalidOtp.class);
    }
    @Test void fiveWrongAttemptsInvalidateCode() {
        String challenge = service.begin(user.getEmail());
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendLoginOtp(anyString(), code.capture());
        String wrong = code.getValue().equals("000000") ? "999999" : "000000";
        for (int i=0; i<5; i++) {
            assertThatThrownBy(() -> service.confirm(challenge, wrong)).isInstanceOf(LoginOtpService.InvalidOtp.class);
        }
        assertThat(user.getLoginOtpAttempts()).isEqualTo(5);
        assertThatThrownBy(() -> service.confirm(challenge, code.getValue())).isInstanceOf(LoginOtpService.InvalidOtp.class);
    }
    @Test void requestingAgainHasCooldown() {
        service.begin(user.getEmail());
        assertThatThrownBy(() -> service.begin(user.getEmail())).isInstanceOf(LoginOtpService.Cooldown.class);
        verify(mail, times(1)).sendLoginOtp(anyString(), anyString());
    }

    @Test void laterLoginRequiresNewChallengeWithoutRepeatingEmailVerification() {
        String firstChallenge = service.begin(user.getEmail());
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendLoginOtp(anyString(), code.capture());
        service.confirm(firstChallenge, code.getValue());
        ReflectionTestUtils.setField(user, "loginOtpSentAt", Instant.now().minusSeconds(61));
        String nextChallenge = service.begin(user.getEmail());
        assertThat(nextChallenge).isNotEqualTo(firstChallenge);
        assertThat(user.isEmailVerified()).isTrue();
        assertThatThrownBy(() -> service.confirm(firstChallenge, code.getValue()))
                .isInstanceOf(LoginOtpService.InvalidOtp.class);
        verify(mail, times(2)).sendLoginOtp(anyString(), anyString());
        verify(mail, never()).sendRegistrationOtp(anyString(), anyString());
    }
}
