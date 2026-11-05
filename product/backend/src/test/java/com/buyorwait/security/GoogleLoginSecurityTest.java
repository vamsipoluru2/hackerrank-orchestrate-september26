package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.buyorwait.user.UserRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.autoconfigure.web.servlet.MockMvcPrint;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(value = AuthController.class, properties = {
        "app.google.client-id=synthetic-client", "app.google.client-secret=synthetic-secret"})
@Import({SecurityConfiguration.class, GoogleLoginSupport.class})
@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
class GoogleLoginSecurityTest {
    @Autowired MockMvc mvc;
    @MockitoBean UserRepository users;
    @MockitoBean GoogleAccountService accounts;
    @MockitoBean EmailVerificationService verification;
    @MockitoBean LoginOtpService loginOtp;

    @Test void configurationExposesGoogleOption() throws Exception {
        mvc.perform(get("/api/auth/options")).andExpect(status().isOk()).andExpect(jsonPath("$.googleEnabled").value(true));
    }

    @Test void beginsStateProtectedGoogleAuthorization() throws Exception {
        mvc.perform(get("/api/oauth2/authorization/google")).andExpect(status().isFound())
                .andExpect(result -> assertThat(result.getResponse().getHeader("Location"))
                        .startsWith("https://accounts.google.com/")
                        .contains("state=").contains("nonce=").contains("response_type=code"));
    }

    @Test void unsolicitedCallbackDoesNotAuthenticate() throws Exception {
        mvc.perform(get("/api/login/oauth2/code/google").param("code", "invalid-test-code").param("state", "wrong-state"))
                .andExpect(status().isFound())
                .andExpect(redirectedUrl("http://127.0.0.1:5173/?authError=google"));
    }
}
