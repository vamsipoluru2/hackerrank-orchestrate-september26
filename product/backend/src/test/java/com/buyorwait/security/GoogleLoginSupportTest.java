package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.buyorwait.user.AppUser;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.authentication.TestingAuthenticationToken;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.core.oidc.user.OidcUser;
import org.springframework.security.web.context.SecurityContextRepository;

class GoogleLoginSupportTest {
    @AfterEach void clearContext() { SecurityContextHolder.clearContext(); }

    @Test void successStoresAppPrincipalInServerSession() throws Exception {
        GoogleAccountService accounts = mock(GoogleAccountService.class);
        SecurityContextRepository contexts = mock(SecurityContextRepository.class);
        OidcUser identity = mock(OidcUser.class);
        AppUser user = new AppUser("google@example.invalid", "test-hash", "Synthetic Google");
        when(accounts.resolve(identity)).thenReturn(user);
        GoogleLoginSupport support = new GoogleLoginSupport(accounts, contexts, "fixture-id", "fixture-secret",
                "http://127.0.0.1:5173/api/login/oauth2/code/google", "http://127.0.0.1:5173");
        var request = new MockHttpServletRequest();
        request.getSession().setAttribute("LOGIN_OTP_CHALLENGE", "old-pending-login");
        var response = new MockHttpServletResponse();
        support.success(request, response, new TestingAuthenticationToken(identity, null));
        verify(contexts).saveContext(argThat(context -> context.getAuthentication().getPrincipal() == user
                && context.getAuthentication().isAuthenticated()), eq(request), eq(response));
        assertThat(request.getSession().getAttribute("LOGIN_OTP_CHALLENGE")).isNull();
        assertThat(response.getRedirectedUrl()).isEqualTo("http://127.0.0.1:5173/");
    }

    @Test void accountFailureClearsAuthenticationAndSession() throws Exception {
        GoogleAccountService accounts = mock(GoogleAccountService.class);
        SecurityContextRepository contexts = mock(SecurityContextRepository.class);
        when(accounts.resolve(any())).thenThrow(new IllegalStateException("private internal detail"));
        GoogleLoginSupport support = new GoogleLoginSupport(accounts, contexts, "fixture-id", "fixture-secret", "http://example.invalid/callback", "http://127.0.0.1:5173");
        var request = new MockHttpServletRequest();
        request.getSession();
        var response = new MockHttpServletResponse();
        support.success(request, response, new TestingAuthenticationToken(mock(OidcUser.class), null));
        assertThat(request.getSession(false)).isNull();
        assertThat(SecurityContextHolder.getContext().getAuthentication()).isNull();
        verify(contexts, never()).saveContext(any(SecurityContext.class), any(), any());
        assertThat(response.getRedirectedUrl()).isEqualTo("http://127.0.0.1:5173/?authError=google");
    }
}
