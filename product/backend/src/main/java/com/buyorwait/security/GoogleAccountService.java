package com.buyorwait.security;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.Locale;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.oauth2.core.OAuth2AuthenticationException;
import org.springframework.security.oauth2.core.OAuth2Error;
import org.springframework.security.oauth2.core.oidc.user.OidcUser;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class GoogleAccountService {
    private final UserRepository users;
    private final PasswordEncoder encoder;

    public GoogleAccountService(UserRepository users, PasswordEncoder encoder) {
        this.users = users;
        this.encoder = encoder;
    }

    @Transactional
    public AppUser resolve(OidcUser identity) {
        if (!Boolean.TRUE.equals(identity.getEmailVerified()) || identity.getSubject() == null
                || identity.getSubject().isBlank() || identity.getSubject().length() > 255
                || identity.getEmail() == null || identity.getEmail().isBlank()
                || !identity.getEmail().contains("@") || identity.getEmail().length() > 320) {
            throw rejected();
        }
        var existing = users.findByGoogleSubject(identity.getSubject());
        if (existing.isPresent()) return existing.get();
        String email = identity.getEmail().trim().toLowerCase(Locale.ROOT);
        // Never silently link a password account based solely on an email claim.
        if (users.existsByEmailIgnoreCase(email)) throw rejected();
        byte[] bytes = new byte[32];
        new SecureRandom().nextBytes(bytes);
        String name = identity.getFullName();
        if (name == null || name.isBlank()) name = "Google user";
        AppUser user = new AppUser(email, encoder.encode(Base64.getEncoder().encodeToString(bytes)),
                name.substring(0, Math.min(name.length(), 120)));
        user.setGoogleSubject(identity.getSubject());
        user.verifyEmail();
        return users.saveAndFlush(user);
    }

    private OAuth2AuthenticationException rejected() {
        return new OAuth2AuthenticationException(new OAuth2Error("google_account_rejected"), "Google sign-in could not be completed.");
    }
}
