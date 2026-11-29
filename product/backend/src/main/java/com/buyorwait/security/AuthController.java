package com.buyorwait.security;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import jakarta.validation.constraints.Pattern;
import java.util.Map;
import org.springframework.beans.factory.ObjectProvider;
import org.hibernate.exception.ConstraintViolationException;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.authentication.session.SessionAuthenticationStrategy;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/auth")
public class AuthController {
    private static final org.slf4j.Logger log = org.slf4j.LoggerFactory.getLogger(AuthController.class);
    private final UserRepository users;
    private final PasswordEncoder passwordEncoder;
    private final AuthenticationManager authenticationManager;
    private final SecurityContextRepository contextRepository;
    private final SessionAuthenticationStrategy sessionStrategy;
    private final EmailVerificationService verification;
    private final LoginOtpService loginOtp;
    private final ObjectProvider<GoogleLoginSupport> google;
    private final SessionAdmission admission;
    private final BrowserTokens tokens;
    @org.springframework.beans.factory.annotation.Value("${app.auth.email-codes-enabled:true}")
    private boolean emailCodesEnabled = true;

    public AuthController(
            UserRepository users,
            PasswordEncoder passwordEncoder,
            AuthenticationManager authenticationManager,
            SecurityContextRepository contextRepository,
            SessionAuthenticationStrategy sessionStrategy,
            EmailVerificationService verification,
            LoginOtpService loginOtp,
            ObjectProvider<GoogleLoginSupport> google,
            SessionAdmission admission, BrowserTokens tokens) {
        this.users = users;
        this.passwordEncoder = passwordEncoder;
        this.authenticationManager = authenticationManager;
        this.contextRepository = contextRepository;
        this.sessionStrategy = sessionStrategy;
        this.verification = verification;
        this.loginOtp = loginOtp;
        this.google = google;
        this.admission = admission;
        this.tokens = tokens;
    }

    @GetMapping("/csrf")
    Map<String, String> csrf(CsrfToken token) {
        return Map.of("token", token.getToken());
    }

    @PostMapping("/register")
    ResponseEntity<Map<String, Object>> register(@Valid @RequestBody RegisterRequest body) {
        String email = body.email().trim().toLowerCase(java.util.Locale.ROOT);
        if (users.existsByEmailIgnoreCase(email)) {
            throw new DuplicateEmailException();
        }
        try {
            // Flush here so a concurrent registration's constraint failure is handled here.
            if (body.password().getBytes(java.nio.charset.StandardCharsets.UTF_8).length > 72) {
                return ResponseEntity.badRequest().body(Map.of("message", "Choose a password no longer than 72 UTF-8 bytes."));
            }
            AppUser account = new AppUser(email, passwordEncoder.encode(body.password()), body.displayName().trim());
            if (!emailCodesEnabled) {
                users.saveAndFlush(account);
                return ResponseEntity.status(HttpStatus.CREATED).body(Map.of("verificationRequired", false,
                        "message", "Account created. Sign in with your password."));
            }
            verification.register(account);
            return ResponseEntity.accepted().body(Map.of("email", email,
                    "message", "Enter the six-digit verification code sent to your email. It expires in 5 minutes."));
        } catch (DataIntegrityViolationException exception) {
            for (Throwable cause = exception; cause != null; cause = cause.getCause()) {
                if (cause instanceof ConstraintViolationException violation
                        && "23505".equals(violation.getSQLState())
                        && "app_user_email_key".equals(violation.getConstraintName())) {
                    throw new DuplicateEmailException();
                }
            }
            throw exception;
        }
    }

    @PostMapping("/login")
    ResponseEntity<Map<String, Object>> login(
            @Valid @RequestBody LoginRequest body,
            HttpServletRequest request,
            HttpServletResponse response) {
        long passwordStarted = System.nanoTime();
        Authentication authentication;
        authentication = authenticationManager.authenticate(
                new UsernamePasswordAuthenticationToken(body.email().trim().toLowerCase(java.util.Locale.ROOT), body.password()));
        log.info("Login password check completed in {} ms", (System.nanoTime() - passwordStarted) / 1_000_000);
        AppUser user = users.findByEmailIgnoreCase(authentication.getName()).orElseThrow();
        if (!emailCodesEnabled) return ResponseEntity.ok(openSession(user, request, response));
        if (!user.isEmailVerified()) {
            verification.resend(user.getEmail());
            return ResponseEntity.accepted().body(Map.of("verificationRequired", true, "email", user.getEmail(),
                    "message", "Verify your account first. Enter the six-digit code sent to your email. Allow a minute before requesting another code."));
        }
        long otpStarted = System.nanoTime();
        String challenge = loginOtp.begin(user.getEmail());
        log.info("Login OTP preparation and delivery completed in {} ms", (System.nanoTime() - otpStarted) / 1_000_000);
        request.getSession(true).setAttribute("LOGIN_OTP_CHALLENGE", challenge);
        return ResponseEntity.accepted().body(Map.of("otpRequired", true,
                "message", "Enter the six-digit code sent to your email. It expires in 5 minutes."));
    }

    @PostMapping("/login/otp")
    Map<String, Object> finishLogin(@Valid @RequestBody LoginOtpRequest body,
            HttpServletRequest request, HttpServletResponse response) {
        requireEmailCodes();
        HttpSession session = request.getSession(false);
        String challenge = session == null ? null : (String) session.getAttribute("LOGIN_OTP_CHALLENGE");
        AppUser user = loginOtp.confirm(challenge, body.code());
        if (session != null) session.removeAttribute("LOGIN_OTP_CHALLENGE");
        return openSession(user, request, response);
    }

    private Map<String, Object> openSession(AppUser user, HttpServletRequest request, HttpServletResponse response) {
        Authentication authentication = UsernamePasswordAuthenticationToken.authenticated(user, null, user.getAuthorities());
        admission.revoke(request.getSession(false));
        sessionStrategy.onAuthentication(authentication, request, response);
        tokens.start(user, request.getSession(true), response);
        SecurityContext context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(authentication);
        SecurityContextHolder.setContext(context);
        request.getSession(true);
        contextRepository.saveContext(context, request, response);
        return userView(user);
    }

    @GetMapping("/options")
    Map<String, Boolean> loginOptions(HttpServletRequest request) {
        GoogleLoginSupport support = google.getIfAvailable();
        HttpSession session = request.getSession(false);
        return Map.of("googleEnabled", support != null && support.enabled(),
                "otpPending", emailCodesEnabled && session != null && session.getAttribute("LOGIN_OTP_CHALLENGE") != null,
                "emailCodesEnabled", emailCodesEnabled);
    }

    @PostMapping("/verify-email")
    Map<String, String> verifyEmail(@Valid @RequestBody VerifyEmailRequest body) {
        requireEmailCodes();
        verification.confirm(body.token());
        return Map.of("message", "Email verified. You can now log in.");
    }

    @PostMapping("/resend-verification")
    Map<String, String> resendVerification(@Valid @RequestBody ResendRequest body) {
        requireEmailCodes();
        verification.resend(body.email().trim().toLowerCase(java.util.Locale.ROOT));
        return Map.of("message", "If this account needs verification, check your email for a code. Allow a minute before requesting another code.");
    }

    @PostMapping("/verify-email/otp")
    Map<String, String> verifyEmailCode(@Valid @RequestBody VerifyEmailCodeRequest body) {
        requireEmailCodes();
        verification.confirmCode(body.email().trim().toLowerCase(java.util.Locale.ROOT), body.code());
        return Map.of("message", "Email verified. Log in with your password to receive your login code.");
    }

    @GetMapping("/me")
    Map<String, Object> me(Authentication authentication) {
        return userView(users.findByEmailIgnoreCase(authentication.getName()).orElseThrow());
    }

    @PostMapping("/refresh")
    ResponseEntity<Void> refresh(Authentication authentication, HttpServletRequest request, HttpServletResponse response) {
        if (authentication == null || !(authentication.getPrincipal() instanceof AppUser user) ||
                !tokens.rotate(user, request.getSession(false), request, response)) {
            tokens.clear(response);
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED).header("Cache-Control", "no-store").build();
        }
        return ResponseEntity.noContent().header("Cache-Control", "no-store").build();
    }

    @PostMapping("/logout")
    Map<String, String> logout(HttpServletRequest request, HttpServletResponse response) {
        SecurityContextHolder.clearContext();
        HttpSession session = request.getSession(false);
        if (session != null) {
            admission.revoke(session);
            session.invalidate();
        }
        tokens.clear(response);
        return Map.of("status", "signed_out");
    }

    private Map<String, Object> userView(AppUser user) {
        return Map.of("id", user.getId(), "email", user.getEmail(), "displayName", user.getDisplayName(), "role", user.getRole());
    }

    private void requireEmailCodes() {
        if (!emailCodesEnabled) throw new org.springframework.web.server.ResponseStatusException(HttpStatus.NOT_FOUND);
    }

    @ExceptionHandler(DuplicateEmailException.class)
    ResponseEntity<Map<String, String>> duplicateEmail() {
        return ResponseEntity.status(HttpStatus.CONFLICT).body(Map.of(
                "code", "duplicate_email",
                "message", "An account with this email already exists. Log in instead."));
    }

    @ExceptionHandler(BadCredentialsException.class)
    ResponseEntity<Map<String, String>> invalidCredentials() {
        return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(Map.of(
                "code", "invalid_credentials", "message", "Email or password is incorrect."));
    }

    private static class DuplicateEmailException extends RuntimeException {}
    private static class EmailNotVerifiedException extends RuntimeException {}

    @ExceptionHandler(EmailNotVerifiedException.class)
    ResponseEntity<Map<String, String>> emailNotVerified() {
        return ResponseEntity.status(HttpStatus.FORBIDDEN).body(Map.of(
                "code", "email_not_verified", "message", "Verify your email before logging in. Use Verify email / resend code below."));
    }

    @ExceptionHandler(EmailVerificationService.InvalidLink.class)
    ResponseEntity<Map<String, String>> invalidVerificationLink() {
        return ResponseEntity.badRequest().body(Map.of("code", "invalid_verification_link",
                "message", "This verification link is invalid, expired, or already used. Request a new link."));
    }

    @ExceptionHandler(VerificationMailer.DeliveryUnavailable.class)
    ResponseEntity<Map<String, String>> deliveryUnavailable() {
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE).body(Map.of(
                "code", "email_unavailable", "message", "Email could not be sent. Please try again later."));
    }

    @ExceptionHandler(EmailVerificationService.InvalidCode.class)
    ResponseEntity<Map<String, String>> invalidVerificationCode() {
        return ResponseEntity.badRequest().body(Map.of("code", "invalid_verification_code",
                "message", "The verification code is invalid, expired, or already used. Request a new code if needed."));
    }

    @ExceptionHandler(LoginOtpService.InvalidOtp.class)
    ResponseEntity<Map<String, String>> invalidLoginCode() {
        return ResponseEntity.badRequest().body(Map.of("code", "invalid_login_code",
                "message", "The code is invalid, expired, or already used. Return to login to request a new code."));
    }

    @ExceptionHandler(LoginOtpService.Cooldown.class)
    ResponseEntity<Map<String, String>> loginCodeCooldown() {
        return ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS).header("Retry-After", "60").body(Map.of(
                "code", "login_code_cooldown", "message", "Wait one minute before requesting another login code."));
    }

    @ExceptionHandler(org.springframework.web.bind.MethodArgumentNotValidException.class)
    ResponseEntity<Map<String, String>> invalidInput() {
        return ResponseEntity.badRequest().body(Map.of("code", "invalid_input",
                "message", "Check your email address and all required fields, then try again."));
    }

    record RegisterRequest(
            @NotBlank @Email @Size(max = 320) String email,
            @NotBlank @Size(min = 12, max = 128) String password,
            @NotBlank @Size(max = 120) String displayName) {
        @Override public String toString() { return "RegisterRequest[redacted]"; }
    }

    record LoginRequest(@NotBlank @Email String email, @NotBlank String password) {
        @Override public String toString() { return "LoginRequest[redacted]"; }
    }
    record VerifyEmailRequest(@NotBlank @Size(min = 43, max = 43) String token) {
        @Override public String toString() { return "VerifyEmailRequest[redacted]"; }
    }
    record ResendRequest(@NotBlank @Email @Size(max = 320) String email) {
        @Override public String toString() { return "ResendRequest[redacted]"; }
    }
    record VerifyEmailCodeRequest(@NotBlank @Email @Size(max = 320) String email,
            @NotBlank @Pattern(regexp = "[0-9]{6}") String code) {
        @Override public String toString() { return "VerifyEmailCodeRequest[redacted]"; }
    }
    record LoginOtpRequest(@NotBlank @Pattern(regexp = "[0-9]{6}") String code) {
        @Override public String toString() { return "LoginOtpRequest[redacted]"; }
    }
}
