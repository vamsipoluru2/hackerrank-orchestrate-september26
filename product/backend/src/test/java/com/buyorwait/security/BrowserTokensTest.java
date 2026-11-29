package com.buyorwait.security;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.buyorwait.user.AppUser;
import com.nimbusds.jwt.SignedJWT;
import jakarta.servlet.http.Cookie;
import java.time.Instant;
import java.util.Base64;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.test.util.ReflectionTestUtils;

class BrowserTokensTest {
    private final SessionAdmission admission = mock(SessionAdmission.class);
    private final MockEnvironment settings = new MockEnvironment()
            .withProperty("app.auth.access-key", Base64.getEncoder().encodeToString(new byte[32]))
            .withProperty("server.servlet.session.cookie.secure", "true");
    private final AppUser user = new AppUser("synthetic@example.invalid", "unused", "Synthetic");
    private final MockHttpSession session = new MockHttpSession();

    private BrowserTokens tokens() {
        ReflectionTestUtils.setField(user, "id", 42L);
        when(admission.available()).thenReturn(true);
        return new BrowserTokens(admission, settings);
    }

    @Test void accessRequiresValidSignatureExpiryAndSessionBinding() throws Exception {
        BrowserTokens tokens = tokens();
        Instant now = Instant.parse("2026-01-01T10:00:00Z");
        String value = tokens.issueAccess(user, session, now);
        assertThat(tokens.validAccess(user, session, value, now.plusSeconds(299))).isTrue();
        assertThat(tokens.validAccess(user, session, value, now.plusSeconds(300))).isFalse();
        assertThat(tokens.validAccess(user, new MockHttpSession(), value, now)).isFalse();
        String[] parts = value.split("\\.");
        char different = parts[2].charAt(0) == 'A' ? 'B' : 'A';
        assertThat(tokens.validAccess(user, session, parts[0] + "." + parts[1] + "." + different + parts[2].substring(1), now)).isFalse();
        assertThat(SignedJWT.parse(value).getJWTClaimsSet().toString()).doesNotContain(user.getEmail());
    }

    @Test void issueUsesHttpOnlyCookiesAndPersistsOnlyARefreshDigest() {
        var response = new MockHttpServletResponse();
        tokens().start(user, session, response);
        assertThat(response.getHeaders("Set-Cookie")).hasSize(2).allSatisfy(cookie ->
                assertThat(cookie).contains("HttpOnly", "Secure", "SameSite=Lax"));
        String refresh = response.getCookie(BrowserTokens.REFRESH).getValue();
        assertThat(response.getCookie(BrowserTokens.REFRESH).getPath()).isEqualTo("/api/auth");
        verify(admission).admit(42L, session, EmailVerificationService.hash(refresh));
        assertThat(response.getHeader("Cache-Control")).isEqualTo("no-store");
    }

    @Test void rejectedRefreshNeverIssuesCredentials() {
        var request = new MockHttpServletRequest();
        var response = new MockHttpServletResponse();
        request.setCookies(new Cookie(BrowserTokens.REFRESH, "X".repeat(43)));
        assertThat(tokens().rotate(user, session, request, response)).isFalse();
        assertThat(response.getHeaders("Set-Cookie")).isEmpty();
    }

    @Test void productionRequiresAKeyAndSecureTransport() {
        assertThatThrownBy(() -> new BrowserTokens(admission, new MockEnvironment().withProperty("app.auth.require-jwt", "true")))
                .isInstanceOf(IllegalStateException.class);
        settings.setProperty("server.servlet.session.cookie.secure", "false");
        when(admission.available()).thenReturn(true);
        assertThatThrownBy(() -> new BrowserTokens(admission, settings)).isInstanceOf(IllegalStateException.class);
    }
}
