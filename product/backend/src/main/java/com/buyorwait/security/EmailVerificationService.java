package com.buyorwait.security;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.Locale;
import java.util.HexFormat;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class EmailVerificationService {
    private final UserRepository users;
    private final VerificationMailer mailer;
    private final PasswordEncoder encoder;
    private final SecureRandom random = new SecureRandom();

    public EmailVerificationService(UserRepository users, VerificationMailer mailer, PasswordEncoder encoder) {
        this.users = users;
        this.mailer = mailer;
        this.encoder = encoder;
    }

    @Transactional
    public AppUser register(AppUser user) {
        AppUser saved = users.saveAndFlush(user);
        issue(saved, Instant.now());
        return saved;
    }

    @Transactional
    public void resend(String email) {
        users.findForEmailVerification(email).ifPresent(user -> {
            Instant now = Instant.now();
            if (!user.isEmailVerified() && (user.getEmailVerificationSentAt() == null
                    || !now.isBefore(user.getEmailVerificationSentAt().plusSeconds(60)))) {
                issue(user, now);
            }
        });
    }

    private void issue(AppUser user, Instant now) {
        String code = String.format(Locale.ROOT, "%06d", random.nextInt(1_000_000));
        user.issueEmailVerification(encoder.encode(code), now.plusSeconds(300), now);
        mailer.sendRegistrationOtp(user.getEmail(), code);
    }

    // Persist failed attempts even though a rejected code returns an error.
    @Transactional(noRollbackFor = InvalidCode.class)
    public void confirmCode(String email, String code) {
        AppUser user = users.findForEmailVerification(email).orElseThrow(InvalidCode::new);
        if (user.isEmailVerified() || user.getEmailVerificationHash() == null
                || !user.getEmailVerificationHash().startsWith("$2")
                || user.getEmailVerificationExpiresAt() == null
                || !Instant.now().isBefore(user.getEmailVerificationExpiresAt())
                || user.getEmailVerificationAttempts() >= 5) {
            throw new InvalidCode();
        }
        if (!encoder.matches(code, user.getEmailVerificationHash())) {
            user.failEmailVerification();
            throw new InvalidCode();
        }
        user.verifyEmail();
    }

    @Transactional
    public void confirm(String token) {
        AppUser user = users.findByVerificationHash(hash(token)).orElseThrow(InvalidLink::new);
        if (user.isEmailVerified() || user.getEmailVerificationExpiresAt() == null
                || !Instant.now().isBefore(user.getEmailVerificationExpiresAt())) {
            throw new InvalidLink();
        }
        user.verifyEmail();
    }

    static String hash(String token) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(token.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException("SHA-256 unavailable", exception);
        }
    }

    public static class InvalidLink extends RuntimeException {}
    public static class InvalidCode extends RuntimeException {}
}
