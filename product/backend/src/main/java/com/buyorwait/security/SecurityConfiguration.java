package com.buyorwait.security;

import com.buyorwait.user.UserRepository;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.security.oauth2.client.registration.InMemoryClientRegistrationRepository;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.dao.DaoAuthenticationProvider;
import org.springframework.security.config.annotation.authentication.configuration.AuthenticationConfiguration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.core.userdetails.UserDetailsService;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.security.web.csrf.CookieCsrfTokenRepository;
import org.springframework.security.web.csrf.CsrfTokenRequestAttributeHandler;
import org.springframework.security.web.authentication.session.ChangeSessionIdAuthenticationStrategy;
import org.springframework.security.web.authentication.session.SessionAuthenticationStrategy;

@Configuration
public class SecurityConfiguration {
    @Bean
    SessionAdmission sessionAdmission(ObjectProvider<org.springframework.jdbc.core.JdbcTemplate> database,
                                      ObjectProvider<org.springframework.transaction.PlatformTransactionManager> manager) {
        return new SessionAdmission(database, manager);
    }
    @Bean
    BrowserTokens browserTokens(SessionAdmission admission, org.springframework.core.env.Environment environment) {
        return new BrowserTokens(admission, environment);
    }
    @Bean
    UserDetailsService userDetailsService(UserRepository users) {
        return email -> users.findByEmailIgnoreCase(email)
                .orElseThrow(() -> new org.springframework.security.core.userdetails.UsernameNotFoundException("Account not found"));
    }

    @Bean
    PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder(12);
    }

    @Bean
    DaoAuthenticationProvider authenticationProvider(UserDetailsService users, PasswordEncoder encoder) {
        DaoAuthenticationProvider provider = new DaoAuthenticationProvider();
        provider.setUserDetailsService(users);
        provider.setPasswordEncoder(encoder);
        return provider;
    }

    @Bean
    AuthenticationManager authenticationManager(AuthenticationConfiguration configuration) throws Exception {
        return configuration.getAuthenticationManager();
    }

    @Bean
    SecurityContextRepository securityContextRepository() {
        return new HttpSessionSecurityContextRepository();
    }

    @Bean
    SessionAuthenticationStrategy sessionAuthenticationStrategy() {
        return new ChangeSessionIdAuthenticationStrategy();
    }

    @Bean
    CookieCsrfTokenRepository csrfTokenRepository(org.springframework.core.env.Environment environment) {
        CookieCsrfTokenRepository repository = new CookieCsrfTokenRepository();
        repository.setCookiePath("/");
        repository.setCookieCustomizer(cookie -> cookie.sameSite("Lax").secure(
                environment.getProperty("server.servlet.session.cookie.secure", Boolean.class, false)));
        return repository;
    }

    @Bean
    SecurityFilterChain securityFilterChain(
            HttpSecurity http,
            DaoAuthenticationProvider provider,
            SecurityContextRepository contextRepository,
            CookieCsrfTokenRepository csrfRepository,
            ObjectProvider<GoogleLoginSupport> googleProvider,
            SessionAdmission admission,
            BrowserTokens tokens,
            org.springframework.core.env.Environment environment) throws Exception {
        if (!environment.getProperty("app.auth.email-codes-enabled", Boolean.class, true) &&
                (!environment.acceptsProfiles(org.springframework.core.env.Profiles.of("local-preview")) ||
                 !"127.0.0.1".equals(environment.getProperty("server.address")))) {
            throw new IllegalStateException("Password-only preview requires the local-preview profile and loopback binding.");
        }
        http.authenticationProvider(provider)
                .addFilterAfter(new AuthBoundaryFilter(admission, tokens), org.springframework.security.web.csrf.CsrfFilter.class)
                .securityContext(context -> context.securityContextRepository(contextRepository))
                .csrf(csrf -> csrf
                        .csrfTokenRepository(csrfRepository)
                        .csrfTokenRequestHandler(new CsrfTokenRequestAttributeHandler()))
                .authorizeHttpRequests(auth -> auth
                        .requestMatchers(AuthBoundaryFilter.PUBLIC_AUTH.toArray(String[]::new)).permitAll()
                        .requestMatchers("/api/oauth2/authorization/**", "/api/login/oauth2/code/**", "/actuator/health/**").permitAll()
                        .requestMatchers("/api/admin/**", "/actuator/**", "/v3/api-docs/**", "/docs/**", "/swagger-ui/**").hasRole("ADMIN")
                        .requestMatchers("/api/**").hasAnyRole("USER", "ADMIN")
                        .anyRequest().authenticated())
                .logout(logout -> logout.disable())
                .formLogin(form -> form.disable())
                .httpBasic(basic -> basic.disable());
        GoogleLoginSupport google = googleProvider.getIfAvailable();
        if (google != null && google.enabled()) {
            http.oauth2Login(login -> login
                    .clientRegistrationRepository(new InMemoryClientRegistrationRepository(google.registration()))
                    .authorizationEndpoint(endpoint -> endpoint.baseUri("/api/oauth2/authorization"))
                    .redirectionEndpoint(endpoint -> endpoint.baseUri("/api/login/oauth2/code/*"))
                    .successHandler(google::success).failureHandler(google::failure));
        }
        return http.build();
    }
}
