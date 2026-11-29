package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.ServletException;
import java.sql.SQLException;
import java.util.Map;
import java.util.Optional;
import org.hibernate.exception.ConstraintViolationException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.autoconfigure.web.servlet.MockMvcPrint;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.MediaType;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(AuthController.class)
@Import({SecurityConfiguration.class, EmailVerificationService.class})
@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
class AuthControllerTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @Autowired PasswordEncoder encoder;
    @Autowired AuthController controller;
    @MockitoBean UserRepository users;
    @MockitoBean VerificationMailer mailer;
    @MockitoBean LoginOtpService loginOtp;

    private final String email = "auth-test@example.invalid";
    private final String password = "x".repeat(16);
    private AppUser stored;

    @BeforeEach
    void account() {
        stored = new AppUser(email, encoder.encode(password), "Synthetic User");
        stored.verifyEmail();
        ReflectionTestUtils.setField(stored, "id", 1L);
    }

    private String registration(String identifier) throws Exception {
        return json.writeValueAsString(Map.of(
                "email", identifier, "password", password, "displayName", " Synthetic User "));
    }

    private String login(String identifier, String suppliedPassword) throws Exception {
        return json.writeValueAsString(Map.of("email", identifier, "password", suppliedPassword));
    }

    @Test
    void normalRegistrationNormalizesAndHashes() throws Exception {
        when(users.saveAndFlush(any(AppUser.class))).thenAnswer(invocation -> {
            AppUser user = invocation.getArgument(0);
            assertThat(user.getEmail()).isEqualTo(email);
            assertThat(user.getDisplayName()).isEqualTo("Synthetic User");
            assertThat(encoder.matches(password, user.getPassword())).isTrue();
            ReflectionTestUtils.setField(user, "id", 1L);
            return user;
        });
        mvc.perform(post("/api/auth/register").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(registration(email.toUpperCase(java.util.Locale.ROOT))))
                .andExpect(status().isAccepted()).andExpect(jsonPath("$.email").value(email))
                .andExpect(jsonPath("$.password").doesNotExist());
        verify(users).existsByEmailIgnoreCase(email);
    }

    @Test
    void previewRegistrationAndPasswordSignInDoNotSendCodes() throws Exception {
        ReflectionTestUtils.setField(controller, "emailCodesEnabled", false);
        try {
            when(users.findByEmailIgnoreCase(email)).thenReturn(Optional.of(stored));
            mvc.perform(post("/api/auth/register").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                            .content(registration(email)))
                    .andExpect(status().isCreated()).andExpect(jsonPath("$.verificationRequired").value(false));
            mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                            .content(login(email, password)))
                    .andExpect(status().isOk()).andExpect(jsonPath("$.email").value(email))
                    .andExpect(jsonPath("$.otpRequired").doesNotExist());
            verifyNoInteractions(mailer, loginOtp);
        } finally {
            ReflectionTestUtils.setField(controller, "emailCodesEnabled", true);
        }
    }

    @Test
    void duplicateRegistrationReturnsStructuredConflict() throws Exception {
        when(users.existsByEmailIgnoreCase(email)).thenReturn(true);
        mvc.perform(post("/api/auth/register").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(registration(email.toUpperCase(java.util.Locale.ROOT))))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("duplicate_email"))
                .andExpect(jsonPath("$.message").value(
                        "An account with this email already exists. Log in instead."));
    }

    private DataIntegrityViolationException violation(String sqlState, String constraint) {
        return new DataIntegrityViolationException("Database write failed",
                new ConstraintViolationException("Constraint violation",
                        new SQLException("Database detail must not reach clients", sqlState), constraint));
    }

    @Test
    void concurrentEmailUniquenessFailureReturnsConflict() throws Exception {
        when(users.saveAndFlush(any(AppUser.class))).thenThrow(violation("23505", "app_user_email_key"));
        mvc.perform(post("/api/auth/register").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(registration(email)))
                .andExpect(status().isConflict()).andExpect(jsonPath("$.code").value("duplicate_email"));
    }

    @Test
    void unrelatedUniqueConstraintIsNotMisclassified() throws Exception {
        assertUnrelatedFailure("23505", "another_unique_key");
    }

    @Test
    void otherIntegrityFailuresAreNotMisclassified() throws Exception {
        assertUnrelatedFailure("23502", "app_user_email_key");
    }

    private void assertUnrelatedFailure(String state, String constraint) throws Exception {
        DataIntegrityViolationException failure = violation(state, constraint);
        when(users.saveAndFlush(any(AppUser.class))).thenThrow(failure);
        assertThatThrownBy(() -> mvc.perform(post("/api/auth/register").with(csrf())
                .contentType(MediaType.APPLICATION_JSON).content(registration(email))))
                .isInstanceOf(ServletException.class).hasCause(failure);
    }

    @Test
    void invalidStoredAccountLoginReturnsGenericUnauthorized() throws Exception {
        when(users.findByEmailIgnoreCase(email)).thenReturn(Optional.of(stored));
        mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(login(email, "y".repeat(16))))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("invalid_credentials"))
                .andExpect(jsonPath("$.message").value("Email or password is incorrect."));
    }

    @Test
    void unknownAccountLoginHasSameGenericResponse() throws Exception {
        when(users.findByEmailIgnoreCase(email)).thenReturn(Optional.empty());
        mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(login(email, password)))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("invalid_credentials"))
                .andExpect(jsonPath("$.message").value("Email or password is incorrect."));
    }

    @Test
    void validLoginAuthenticatesStoredAccount() throws Exception {
        when(users.findByEmailIgnoreCase(email)).thenReturn(Optional.of(stored));
        when(loginOtp.begin(email)).thenReturn("mock-challenge");
        var result = mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(login(email.toUpperCase(java.util.Locale.ROOT), password)))
                .andExpect(status().isAccepted()).andExpect(jsonPath("$.otpRequired").value(true)).andReturn();
        var session = (org.springframework.mock.web.MockHttpSession) result.getRequest().getSession(false);
        assertThat(session.getAttribute("SPRING_SECURITY_CONTEXT")).isNull();
        mvc.perform(get("/api/auth/me").session(session)).andExpect(status().isForbidden());
        when(loginOtp.confirm("mock-challenge", "123456")).thenReturn(stored);
        mvc.perform(post("/api/auth/login/otp").session(session).with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(Map.of("code", "123456"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.email").value(email));
        mvc.perform(get("/api/auth/me").session(session)).andExpect(status().isOk());
    }

    @Test
    void registrationWithoutCsrfIsForbiddenBeforeRepositoryAccess() throws Exception {
        mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content(registration(email)))
                .andExpect(status().isForbidden());
        verifyNoInteractions(users);
    }

    @Test
    void registrationWithInvalidCsrfIsForbidden() throws Exception {
        mvc.perform(post("/api/auth/register").with(csrf().useInvalidToken())
                        .contentType(MediaType.APPLICATION_JSON).content(registration(email)))
                .andExpect(status().isForbidden());
        verifyNoInteractions(users);
    }

    @Test
    void loginWithoutCsrfRemainsForbidden() throws Exception {
        mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content(login(email, password)))
                .andExpect(status().isForbidden());
        verifyNoInteractions(users);
    }

    @Test
    void unverifiedAccountReceivesVerificationPromptWithoutLoginSession() throws Exception {
        AppUser unverified = new AppUser(email, encoder.encode(password), "Synthetic User");
        ReflectionTestUtils.setField(unverified, "id", 2L);
        when(users.findByEmailIgnoreCase(email)).thenReturn(Optional.of(unverified));
        when(users.findForEmailVerification(email)).thenReturn(Optional.of(unverified));
        mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(login(email, password)))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.verificationRequired").value(true))
                .andExpect(result -> assertThat(result.getRequest().getSession(false)).isNull());
        verify(mailer).sendRegistrationOtp(org.mockito.ArgumentMatchers.eq(email), any(String.class));
        verifyNoInteractions(loginOtp);
    }

    @Test
    void verificationRequiresCsrf() throws Exception {
        mvc.perform(post("/api/auth/verify-email").contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(Map.of("token", "v".repeat(43)))))
                .andExpect(status().isForbidden());
        verifyNoInteractions(users);
    }

    @Test
    void invalidVerificationLinkHasSafeStructuredError() throws Exception {
        mvc.perform(post("/api/auth/verify-email").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(Map.of("token", "v".repeat(43)))))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("invalid_verification_link"));
    }

    @Test
    void missingVerificationTokenIsBadRequest() throws Exception {
        mvc.perform(post("/api/auth/verify-email").with(csrf()).contentType(MediaType.APPLICATION_JSON).content("{}"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("invalid_input"));
    }

    @Test
    void resendDoesNotRevealWhetherAccountExists() throws Exception {
        mvc.perform(post("/api/auth/resend-verification").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(json.writeValueAsString(Map.of("email", email))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.message").isString());
        org.mockito.Mockito.verifyNoInteractions(mailer);
    }

    @Test
    void mailFailureHasSafeResponse() throws Exception {
        when(users.saveAndFlush(any(AppUser.class))).thenReturn(stored);
        org.mockito.Mockito.doThrow(new VerificationMailer.DeliveryUnavailable()).when(mailer)
                .sendRegistrationOtp(org.mockito.ArgumentMatchers.eq(email), any(String.class));
        mvc.perform(post("/api/auth/register").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                        .content(registration(email)))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value("email_unavailable"));
    }

    @Test
    void authDtosDoNotExposeSecretsThroughDebugToString() {
        assertThat(new AuthController.RegisterRequest(email, password, "Synthetic User").toString())
                .isEqualTo("RegisterRequest[redacted]");
        assertThat(new AuthController.LoginRequest(email, password).toString()).isEqualTo("LoginRequest[redacted]");
        assertThat(new AuthController.VerifyEmailRequest("v".repeat(43)).toString()).isEqualTo("VerifyEmailRequest[redacted]");
        assertThat(new AuthController.LoginOtpRequest("123456").toString()).isEqualTo("LoginOtpRequest[redacted]");
        assertThat(new AuthController.VerifyEmailCodeRequest(email, "123456").toString()).isEqualTo("VerifyEmailCodeRequest[redacted]");
    }

    @Test
    void otpWithoutCsrfIsForbidden() throws Exception {
        mvc.perform(post("/api/auth/login/otp").contentType(MediaType.APPLICATION_JSON).content("{\"code\":\"123456\"}"))
                .andExpect(status().isForbidden());
        verifyNoInteractions(loginOtp);
    }

    @Test
    void invalidOtpHasSafeError() throws Exception {
        when(loginOtp.confirm(null, "123456")).thenThrow(new LoginOtpService.InvalidOtp());
        mvc.perform(post("/api/auth/login/otp").with(csrf()).contentType(MediaType.APPLICATION_JSON).content("{\"code\":\"123456\"}"))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("invalid_login_code"));
    }

    @Test
    void otpCooldownIsTooManyRequests() throws Exception {
        when(users.findByEmailIgnoreCase(email)).thenReturn(Optional.of(stored));
        when(loginOtp.begin(email)).thenThrow(new LoginOtpService.Cooldown());
        mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON).content(login(email, password)))
                .andExpect(status().isTooManyRequests()).andExpect(jsonPath("$.code").value("login_code_cooldown"));
    }

    @Test
    void googleIsDisabledWithoutConfiguration() throws Exception {
        mvc.perform(get("/api/auth/options")).andExpect(status().isOk()).andExpect(jsonPath("$.googleEnabled").value(false));
    }

    @Test
    @org.junit.jupiter.api.extension.ExtendWith(org.springframework.boot.test.system.OutputCaptureExtension.class)
    void registrationCodeRequiresCsrfAndSixDigits(org.springframework.boot.test.system.CapturedOutput output) throws Exception {
        mvc.perform(post("/api/auth/verify-email/otp").contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(Map.of("email", email, "code", "123456"))))
                .andExpect(status().isForbidden());
        mvc.perform(post("/api/auth/verify-email/otp").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(Map.of("email", email, "code", "12345"))))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("invalid_input"));
        verifyNoInteractions(users);
        assertThat(output.getAll()).doesNotContain("rejected value [12345]");
    }

    @Test
    void registrationVerificationDoesNotCreateAuthenticatedSession() throws Exception {
        var unverified = new AppUser(email, "test-hash", "Synthetic User");
        unverified.issueEmailVerification(encoder.encode("123456"), java.time.Instant.now().plusSeconds(300), java.time.Instant.now());
        when(users.findForEmailVerification(email)).thenReturn(Optional.of(unverified));
        mvc.perform(post("/api/auth/verify-email/otp").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(Map.of("email", email.toUpperCase(java.util.Locale.ROOT), "code", "123456"))))
                .andExpect(status().isOk()).andExpect(jsonPath("$.message").isString())
                .andExpect(result -> assertThat(result.getRequest().getSession(false)).isNull());
        assertThat(unverified.isEmailVerified()).isTrue();
        verifyNoInteractions(loginOtp);
    }

    @Test
    void incorrectRegistrationCodeHasSafeError() throws Exception {
        mvc.perform(post("/api/auth/verify-email/otp").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(Map.of("email", email, "code", "123456"))))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("invalid_verification_code"));
    }

    @Test
    void failedLoginMailDoesNotCreateOtpSessionOrClaimCodeWasSent() throws Exception {
        when(users.findByEmailIgnoreCase(email)).thenReturn(Optional.of(stored));
        when(loginOtp.begin(email)).thenThrow(new VerificationMailer.DeliveryUnavailable());
        mvc.perform(post("/api/auth/login").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content(login(email, password)))
                .andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("email_unavailable"))
                .andExpect(jsonPath("$.otpRequired").doesNotExist())
                .andExpect(result -> assertThat(result.getRequest().getSession(false)).isNull());
    }
}
