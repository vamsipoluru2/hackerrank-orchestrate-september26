package com.buyorwait.security;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.Base64;
import java.util.Locale;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class LoginOtpService {
    private final UserRepository users;
    private final VerificationMailer mail;
    private final PasswordEncoder encoder;
    private final SecureRandom random = new SecureRandom();

    public LoginOtpService(UserRepository users, VerificationMailer mail, PasswordEncoder encoder) {
        this.users = users;
        this.mail = mail;
        this.encoder = encoder;
    }

    @Transactional
    public String begin(String email) {
        AppUser user = users.findForEmailVerification(email).orElseThrow(InvalidOtp::new);
        Instant now = Instant.now();
        if (!user.isEmailVerified()) throw new InvalidOtp();
        if (user.getLoginOtpSentAt() != null && now.isBefore(user.getLoginOtpSentAt().plusSeconds(60))) {
            throw new Cooldown();
        }
        String code = String.format(Locale.ROOT, "%06d", random.nextInt(1_000_000));
        byte[] challengeBytes = new byte[32];
        random.nextBytes(challengeBytes);
        String challenge = Base64.getUrlEncoder().withoutPadding().encodeToString(challengeBytes);
        user.issueLoginOtp(encoder.encode(code), EmailVerificationService.hash(challenge), now);
        mail.sendLoginOtp(user.getEmail(), code);
        return challenge;
    }

    // Wrong-code attempts must commit, otherwise throwing would undo the counter.
    @Transactional(noRollbackFor = InvalidOtp.class)
    public AppUser confirm(String challenge, String code) {
        if (challenge == null) throw new InvalidOtp();
        AppUser user = users.findByLoginOtpChallenge(EmailVerificationService.hash(challenge)).orElseThrow(InvalidOtp::new);
        if (!user.isEmailVerified() || user.getLoginOtpHash() == null
                || user.getLoginOtpExpiresAt() == null || !Instant.now().isBefore(user.getLoginOtpExpiresAt())
                || user.getLoginOtpAttempts() >= 5) {
            user.clearLoginOtp();
            throw new InvalidOtp();
        }
        if (!encoder.matches(code, user.getLoginOtpHash())) {
            user.failLoginOtp();
            throw new InvalidOtp();
        }
        user.clearLoginOtp();
        return user;
    }

    public static class InvalidOtp extends RuntimeException {}
    public static class Cooldown extends RuntimeException {}
}
