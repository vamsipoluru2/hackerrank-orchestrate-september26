package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

class AuthBoundaryFilterTest {
    @Test void authPostsShareThePeerBudgetAndReturnRetryAfterWhenExhausted() throws Exception {
        var filter = new AuthBoundaryFilter(null, null);
        for (int index = 0; index < 25; index++) {
            assertThat(post(filter, "/api/auth/login", "192.0.2.1").getStatus()).isEqualTo(200);
        }
        var limited = post(filter, "/api/auth/refresh", "192.0.2.1");
        assertThat(limited.getStatus()).isEqualTo(429);
        assertThat(limited.getHeader("Retry-After")).isEqualTo("60");
        assertThat(post(filter, "/api/auth/login", "192.0.2.2").getStatus()).isEqualTo(200);
    }

    private MockHttpServletResponse post(AuthBoundaryFilter filter, String path, String peer) throws Exception {
        var request = new MockHttpServletRequest("POST", path);
        request.setRemoteAddr(peer);
        var response = new MockHttpServletResponse();
        filter.doFilter(request, response, new MockFilterChain());
        return response;
    }
}
