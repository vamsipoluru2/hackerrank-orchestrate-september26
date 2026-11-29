package com.buyorwait.security;

import com.buyorwait.user.AppUser;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.time.Instant;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

final class AuthBoundaryFilter extends OncePerRequestFilter {
    private static final Set<String> LIMITED = Set.of("/api/auth/login", "/api/auth/register",
            "/api/auth/login/otp", "/api/auth/verify-email", "/api/auth/verify-email/otp",
            "/api/auth/resend-verification", "/api/auth/refresh");
    static final Set<String> PUBLIC_AUTH = Set.of("/api/auth/csrf", "/api/auth/options",
            "/api/auth/login", "/api/auth/register", "/api/auth/login/otp", "/api/auth/verify-email",
            "/api/auth/verify-email/otp", "/api/auth/resend-verification", "/api/auth/refresh");
    private static final long MINUTE = Duration.ofMinutes(1).toNanos();
    private final Map<String, Integer> attempts = new HashMap<>();
    private final SessionAdmission admission;
    private final BrowserTokens tokens;
    private long windowStart = System.nanoTime();

    AuthBoundaryFilter(SessionAdmission admission, BrowserTokens tokens) {
        this.admission = admission;
        this.tokens = tokens;
    }

    private synchronized boolean allow(String address) {
        long now = System.nanoTime();
        if (now - windowStart >= MINUTE) { attempts.clear(); windowStart = now; }
        if (!attempts.containsKey(address) && attempts.size() >= 2048) return false;
        int previous = attempts.getOrDefault(address, 0);
        if (previous >= 25) return false;
        attempts.put(address, previous + 1);
        return true;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws IOException, ServletException {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        if ("POST".equals(request.getMethod()) && LIMITED.contains(path) &&
                !allow(request.getRemoteAddr())) {
            response.setHeader("Retry-After", "60");
            response.setStatus(429);
            return;
        }
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.getPrincipal() instanceof AppUser user) {
            var session = request.getSession(false);
            String role = admission.activeRole(user, session);
            boolean oauth = path.startsWith("/api/oauth2/authorization/") || path.startsWith("/api/login/oauth2/code/");
            if (role == null) {
                SecurityContextHolder.clearContext();
                if (session != null) session.invalidate();
                tokens.clear(response);
                if (!PUBLIC_AUTH.contains(path) && !oauth) {
                    response.setStatus(401);
                    return;
                }
            } else {
                if (tokens.enabled() && !PUBLIC_AUTH.contains(path) && !oauth && !path.equals("/api/auth/logout")
                        && !tokens.validAccess(user, session, BrowserTokens.read(request, BrowserTokens.ACCESS), Instant.now())) {
                    // Keep the admitted session so the CSRF-protected refresh route can rotate it.
                    response.setHeader("Cache-Control", "no-store");
                    response.setHeader("X-BOW-Refresh", "required");
                    response.setStatus(401);
                    return;
                }
                var context = SecurityContextHolder.createEmptyContext();
                context.setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                        user, null, java.util.List.of(new SimpleGrantedAuthority("ROLE_" + role))));
                SecurityContextHolder.setContext(context);
            }
        }
        chain.doFilter(request, response);
    }
}
