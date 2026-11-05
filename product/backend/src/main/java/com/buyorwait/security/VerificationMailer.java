package com.buyorwait.security;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.mail.MailException;
import org.springframework.mail.MailAuthenticationException;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.stereotype.Component;

@Component
public class VerificationMailer {
    private static final org.slf4j.Logger log = org.slf4j.LoggerFactory.getLogger(VerificationMailer.class);
    private final JavaMailSender mail;
    private final String from;
    private final String frontendUrl;

    public VerificationMailer(JavaMailSender mail,
            @Value("${app.verification.from:}") String from,
            @Value("${app.verification.frontend-url:http://127.0.0.1:5173}") String frontendUrl) {
        this.mail = mail;
        this.from = from;
        this.frontendUrl = frontendUrl.replaceAll("/+$", "");
    }

    public void send(String email, String token) {
        if (from.isBlank()) throw new DeliveryUnavailable();
        SimpleMailMessage message = new SimpleMailMessage();
        message.setFrom(from);
        message.setTo(email);
        message.setSubject("Verify your Buy / Wait email");
        // A fragment keeps the credential out of HTTP access logs and referrers.
        message.setText("Confirm your email for Buy / Wait:\n\n" + frontendUrl
                + "/#verify-email=" + token
                + "\n\nOpen the link and select Confirm email. It expires in 30 minutes and works once."
                + "\nIf you did not request this account, ignore this email.");
        deliver(message);
    }

    public void sendLoginOtp(String email, String code) {
        if (from.isBlank()) throw new DeliveryUnavailable();
        SimpleMailMessage message = new SimpleMailMessage();
        message.setFrom(from);
        message.setTo(email);
        message.setSubject("Your Buy / Wait login code");
        message.setText("Your Buy / Wait login code is " + code
                + ". It expires in 5 minutes and works once. Never share it."
                + "\nIf you did not attempt to log in, ignore this email.");
        deliver(message);
    }

    public void sendRegistrationOtp(String email, String code) {
        if (from.isBlank()) throw new DeliveryUnavailable();
        SimpleMailMessage message = new SimpleMailMessage();
        message.setFrom(from);
        message.setTo(email);
        message.setSubject("Verify your Buy / Wait account");
        message.setText("Your Buy / Wait account verification code is " + code
                + ". It expires in 5 minutes and works once. Enter it on the account verification screen."
                + "\nNever share this code. If you did not create an account, ignore this email.");
        deliver(message);
    }

    private void deliver(SimpleMailMessage message) {
        long started = System.nanoTime();
        try {
            mail.send(message);
            log.info("Email accepted by SMTP in {} ms", (System.nanoTime() - started) / 1_000_000);
        } catch (MailException exception) {
            String reason = "smtp_delivery_failed";
            for (Throwable cause = exception; cause != null; cause = cause.getCause()) {
                if (cause instanceof MailAuthenticationException || cause instanceof jakarta.mail.AuthenticationFailedException) {
                    reason = "smtp_authentication_failed";
                    break;
                }
                if (cause instanceof javax.net.ssl.SSLException) {
                    reason = "smtp_tls_failed";
                    break;
                }
                if (cause instanceof java.io.IOException) reason = "smtp_connection_failed";
            }
            // Log only a fixed category, never exception text, recipients, passwords or codes.
            log.warn("Email delivery failed [{}]. Check the backend sender configuration.", reason);
            throw new DeliveryUnavailable();
        }
    }

    public static class DeliveryUnavailable extends RuntimeException {}
}
