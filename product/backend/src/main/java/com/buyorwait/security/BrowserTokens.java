package com.buyorwait.security;

import com.buyorwait.user.AppUser;
import com.nimbusds.jose.JOSEException;
import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.JOSEObjectType;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jose.crypto.MACVerifier;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;
import java.security.SecureRandom;
import java.text.ParseException;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.Date;
import java.util.List;
import org.springframework.core.env.Environment;
import org.springframework.core.env.Profiles;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseCookie;

final class BrowserTokens {
    static final String ACCESS = "BOW_ACCESS";
    static final String REFRESH = "BOW_REFRESH";
    private static final String ISSUER = "buy-or-wait";
    private static final String AUDIENCE = "buy-or-wait-web";
    private static final Duration ACCESS_LIFETIME = Duration.ofMinutes(5);
    private static final Duration REFRESH_LIFETIME = Duration.ofHours(8);
    private final SecureRandom random = new SecureRandom();
    private final SessionAdmission admission;
    private final byte[] key;
    private final boolean secure;

    BrowserTokens(SessionAdmission admission, Environment environment) {
        this.admission = admission;
        boolean local = environment.acceptsProfiles(Profiles.of("local-preview"))
                && "127.0.0.1".equals(environment.getProperty("server.address"));
        secure = environment.getProperty("server.servlet.session.cookie.secure", Boolean.class, false);
        String configured = environment.getProperty("app.auth.access-key", "");
        if (configured.isBlank()) {
            if (environment.getProperty("app.auth.require-jwt", Boolean.class, false)) {
                throw new IllegalStateException("Configure AUTH_ACCESS_TOKEN_KEY before starting this profile.");
            }
            key = local && admission.available() ? random.generateSeed(32) : null;
        } else {
            byte[] decoded;
            try { decoded = Base64.getDecoder().decode(configured); }
            catch (IllegalArgumentException e) { throw new IllegalStateException("Invalid JWT signing key encoding."); }
            if (decoded.length < 32 || !admission.available() || (!secure && !local)) {
                throw new IllegalStateException("JWT mode needs a 32-byte signing key, PostgreSQL and secure cookies outside local preview.");
            }
            key = decoded;
        }
    }

    boolean enabled() { return key != null; }

    void start(AppUser user, HttpSession session, HttpServletResponse response) {
        String refresh = enabled() ? newRefresh() : null;
        String jwt = enabled() ? issueAccess(user, session, Instant.now()) : null;
        admission.admit(user.getId(), session, refresh == null ? null : EmailVerificationService.hash(refresh));
        if (enabled()) write(response, jwt, refresh);
    }

    boolean rotate(AppUser user, HttpSession session, HttpServletRequest request, HttpServletResponse response) {
        String current = read(request, REFRESH);
        if (!enabled() || session == null || current == null || !current.matches("[A-Za-z0-9_-]{43}")) return false;
        String next = newRefresh();
        String jwt = issueAccess(user, session, Instant.now());
        if (!admission.rotateRefresh(user.getId(), session, EmailVerificationService.hash(current), EmailVerificationService.hash(next))) return false;
        write(response, jwt, next);
        return true;
    }

    boolean validAccess(AppUser user, HttpSession session, String compact, Instant now) {
        if (compact == null || compact.length() > 2048 || session == null || key == null) return false;
        try {
            SignedJWT jwt = SignedJWT.parse(compact);
            if (!JWSAlgorithm.HS256.equals(jwt.getHeader().getAlgorithm()) ||
                    !JOSEObjectType.JWT.equals(jwt.getHeader().getType()) ||
                    !jwt.verify(new MACVerifier(key))) return false;
            JWTClaimsSet claims = jwt.getJWTClaimsSet();
            Date issued = claims.getIssueTime();
            Date expiry = claims.getExpirationTime();
            return ISSUER.equals(claims.getIssuer()) && List.of(AUDIENCE).equals(claims.getAudience()) &&
                    user.getId().toString().equals(claims.getSubject()) &&
                    sessionBinding(session).equals(claims.getStringClaim("session")) &&
                    issued != null && !issued.toInstant().isAfter(now) &&
                    expiry != null && expiry.toInstant().isAfter(now) &&
                    expiry.toInstant().equals(issued.toInstant().plus(ACCESS_LIFETIME));
        } catch (ParseException | JOSEException | IllegalArgumentException ignored) {
            return false;
        }
    }

    String issueAccess(AppUser user, HttpSession session, Instant now) {
        var claims = new JWTClaimsSet.Builder().issuer(ISSUER).audience(AUDIENCE)
                .subject(user.getId().toString()).claim("session", sessionBinding(session))
                .issueTime(Date.from(now)).expirationTime(Date.from(now.plus(ACCESS_LIFETIME))).build();
        var jwt = new SignedJWT(new JWSHeader.Builder(JWSAlgorithm.HS256).type(JOSEObjectType.JWT).build(), claims);
        try {
            jwt.sign(new MACSigner(key));
            return jwt.serialize();
        } catch (JOSEException exception) {
            throw new IllegalStateException("Token signing failed.", exception);
        }
    }

    private static String sessionBinding(HttpSession session) {
        return EmailVerificationService.hash(session.getId());
    }

    private String newRefresh() {
        byte[] bytes = new byte[32];
        random.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    static String read(HttpServletRequest request, String name) {
        String value = null;
        Cookie[] cookies = request.getCookies();
        if (cookies != null) for (Cookie cookie : cookies) {
            if (!name.equals(cookie.getName())) continue;
            if (value != null) return null;
            value = cookie.getValue();
        }
        return value;
    }

    void clear(HttpServletResponse response) { write(response, "", ""); }

    private void write(HttpServletResponse response, String jwt, String refresh) {
        response.setHeader(HttpHeaders.CACHE_CONTROL, "no-store");
        cookie(response, ACCESS, jwt, "/", ACCESS_LIFETIME);
        cookie(response, REFRESH, refresh, "/api/auth", REFRESH_LIFETIME);
    }

    private void cookie(HttpServletResponse response, String name, String value, String path, Duration duration) {
        response.addHeader(HttpHeaders.SET_COOKIE, ResponseCookie.from(name, value).path(path)
                .httpOnly(true).secure(secure).sameSite("Lax")
                .maxAge(value.isEmpty() ? Duration.ZERO : duration).build().toString());
    }
}
