package com.buyorwait.security;

import com.buyorwait.user.AppUser;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;
import java.io.IOException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.config.oauth2.client.CommonOAuth2Provider;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.client.registration.ClientRegistration;
import org.springframework.security.oauth2.core.oidc.user.OidcUser;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.stereotype.Component;

@Component
public class GoogleLoginSupport {
    @org.springframework.beans.factory.annotation.Autowired(required = false)
    private BrowserTokens tokens;
    private final GoogleAccountService accounts;
    private final SecurityContextRepository contexts;
    private final String clientId;
    private final String clientSecret;
    private final String redirectUri;
    private final String frontend;

    public GoogleLoginSupport(GoogleAccountService accounts, SecurityContextRepository contexts,
            @Value("${app.google.client-id:}") String clientId,
            @Value("${app.google.client-secret:}") String clientSecret,
            @Value("${app.google.redirect-uri:http://127.0.0.1:5173/api/login/oauth2/code/google}") String redirectUri,
            @Value("${app.verification.frontend-url:http://127.0.0.1:5173}") String frontend) {
        this.accounts = accounts;
        this.contexts = contexts;
        this.clientId = clientId;
        this.clientSecret = clientSecret;
        this.redirectUri = redirectUri;
        this.frontend = frontend.replaceAll("/+$", "");
    }

    public boolean enabled() { return !clientId.isBlank() && !clientSecret.isBlank(); }

    public ClientRegistration registration() {
        return CommonOAuth2Provider.GOOGLE.getBuilder("google").clientId(clientId).clientSecret(clientSecret)
                .scope("openid", "profile", "email").redirectUri(redirectUri).build();
    }

    public void success(HttpServletRequest request, HttpServletResponse response, Authentication authentication)
            throws IOException, ServletException {
        try {
            AppUser user = accounts.resolve((OidcUser) authentication.getPrincipal());
            var context = SecurityContextHolder.createEmptyContext();
            context.setAuthentication(UsernamePasswordAuthenticationToken.authenticated(user, null, user.getAuthorities()));
            SecurityContextHolder.setContext(context);
            request.getSession(true).removeAttribute("LOGIN_OTP_CHALLENGE");
            if (tokens != null) tokens.start(user, request.getSession(), response);
            contexts.saveContext(context, request, response);
            response.sendRedirect(frontend + "/");
        } catch (RuntimeException exception) {
            failure(request, response, null);
        }
    }

    public void failure(HttpServletRequest request, HttpServletResponse response, AuthenticationException exception)
            throws IOException {
        SecurityContextHolder.clearContext();
        HttpSession session = request.getSession(false);
        if (session != null) session.invalidate();
        response.sendRedirect(frontend + "/?authError=google");
    }
}
