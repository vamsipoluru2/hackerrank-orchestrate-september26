package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import com.buyorwait.user.AppUser;
import com.buyorwait.user.UserRepository;
import java.util.Optional;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.oauth2.core.OAuth2AuthenticationException;
import org.springframework.security.oauth2.core.oidc.user.OidcUser;

class GoogleAccountServiceTest {
    private UserRepository users;
    private OidcUser identity;
    private GoogleAccountService service;
    @BeforeEach void setup() {
        users = mock(UserRepository.class);
        identity = mock(OidcUser.class);
        service = new GoogleAccountService(users, new BCryptPasswordEncoder(4));
        when(identity.getSubject()).thenReturn("stable-google-subject");
        when(identity.getEmail()).thenReturn("Google-Test@example.invalid");
        when(identity.getEmailVerified()).thenReturn(true);
        when(users.saveAndFlush(any(AppUser.class))).thenAnswer(invocation -> invocation.getArgument(0));
    }
    @Test void createsVerifiedIdentityUsingStableSubject() {
        AppUser account = service.resolve(identity);
        assertThat(account.getEmail()).isEqualTo("google-test@example.invalid");
        assertThat(account.isEmailVerified()).isTrue();
        verify(users).findByGoogleSubject("stable-google-subject");
    }
    @Test void doesNotSilentlyLinkAnExistingEmail() {
        when(users.existsByEmailIgnoreCase("google-test@example.invalid")).thenReturn(true);
        assertThatThrownBy(() -> service.resolve(identity)).isInstanceOf(OAuth2AuthenticationException.class);
        verify(users, never()).saveAndFlush(any());
    }
    @Test void rejectsUnverifiedGoogleEmail() {
        when(identity.getEmailVerified()).thenReturn(false);
        assertThatThrownBy(() -> service.resolve(identity)).isInstanceOf(OAuth2AuthenticationException.class);
        verifyNoInteractions(users);
    }
    @Test void returningSubjectRetainsAccountWhenGoogleEmailChanges() {
        AppUser account = new AppUser("old@example.invalid", "test-hash", "Synthetic User");
        when(users.findByGoogleSubject("stable-google-subject")).thenReturn(Optional.of(account));
        assertThat(service.resolve(identity)).isSameAs(account);
        verify(users, never()).saveAndFlush(any());
    }
    @Test void rejectsMissingUsableEmailClaim() {
        when(identity.getEmail()).thenReturn(" ");
        assertThatThrownBy(() -> service.resolve(identity)).isInstanceOf(OAuth2AuthenticationException.class);
        verifyNoInteractions(users);
    }
}
