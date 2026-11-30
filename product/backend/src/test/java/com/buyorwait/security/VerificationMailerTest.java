package com.buyorwait.security;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.slf4j.LoggerFactory;
import org.springframework.mail.MailSendException;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;

class VerificationMailerTest {
    @Test
    @org.junit.jupiter.api.extension.ExtendWith(org.springframework.boot.test.system.OutputCaptureExtension.class)
    void authenticationFailureLogsOnlySafeCategory(org.springframework.boot.test.system.CapturedOutput output) {
        JavaMailSender sender = mock(JavaMailSender.class);
        doThrow(new org.springframework.mail.MailAuthenticationException("private SMTP detail"))
                .when(sender).send(any(SimpleMailMessage.class));
        assertThatThrownBy(() -> new VerificationMailer(sender, "sender@example.invalid", "https://example.invalid")
                .sendLoginOtp("recipient@example.invalid", "012345"))
                .isInstanceOf(VerificationMailer.DeliveryUnavailable.class);
        assertThat(output.getAll()).contains("smtp_authentication_failed")
                .doesNotContain("private SMTP detail", "recipient@example.invalid", "012345");
    }
    @Test
    void registrationEmailContainsCodeAndExpiryInsteadOfLink() {
        JavaMailSender sender = mock(JavaMailSender.class);
        Logger logger = (Logger) LoggerFactory.getLogger(VerificationMailer.class);
        Level previousLevel = logger.getLevel();
        ListAppender<ILoggingEvent> events = new ListAppender<>();
        events.start();
        logger.addAppender(events);
        logger.setLevel(Level.INFO);
        try {
            new VerificationMailer(sender, "sender@example.invalid", "https://example.invalid")
                    .sendRegistrationOtp("recipient@example.invalid", "012345");
        } finally {
            logger.detachAppender(events);
            logger.setLevel(previousLevel);
            events.stop();
        }
        ArgumentCaptor<SimpleMailMessage> message = ArgumentCaptor.forClass(SimpleMailMessage.class);
        verify(sender).send(message.capture());
        assertThat(message.getValue().getText()).contains("012345", "5 minutes", "once").doesNotContain("verify-email=", "https://");
        assertThat(events.list).singleElement().satisfies(event -> {
            assertThat(event.getLevel()).isEqualTo(Level.INFO);
            assertThat(event.getFormattedMessage()).contains("Email accepted by SMTP in")
                    .doesNotContain("recipient@example.invalid", "012345");
        });
    }

    @Test
    void registrationDeliveryFailureDoesNotLeakDetails() {
        JavaMailSender sender = mock(JavaMailSender.class);
        doThrow(new MailSendException("private SMTP detail")).when(sender).send(any(SimpleMailMessage.class));
        assertThatThrownBy(() -> new VerificationMailer(sender, "sender@example.invalid", "https://example.invalid")
                .sendRegistrationOtp("recipient@example.invalid", "012345"))
                .isInstanceOf(VerificationMailer.DeliveryUnavailable.class).hasMessage(null).hasNoCause();
    }
    @Test
    void sendsFragmentLinkAndExpiryInstructions() {
        JavaMailSender sender = mock(JavaMailSender.class);
        new VerificationMailer(sender, "sender@example.invalid", "https://example.invalid/")
                .send("recipient@example.invalid", "mock-token");
        ArgumentCaptor<SimpleMailMessage> message = ArgumentCaptor.forClass(SimpleMailMessage.class);
        verify(sender).send(message.capture());
        assertThat(message.getValue().getText()).contains("https://example.invalid/#verify-email=mock-token")
                .contains("30 minutes").contains("Confirm email");
    }

    @Test
    void unconfiguredSenderDoesNotSend() {
        JavaMailSender sender = mock(JavaMailSender.class);
        assertThatThrownBy(() -> new VerificationMailer(sender, "", "http://127.0.0.1:5173").send("test@example.invalid", "mock"))
                .isInstanceOf(VerificationMailer.DeliveryUnavailable.class);
        verifyNoInteractions(sender);
    }

    @Test
    void smtpFailureDoesNotLeakItsDetails() {
        JavaMailSender sender = mock(JavaMailSender.class);
        doThrow(new MailSendException("private SMTP detail")).when(sender).send(any(SimpleMailMessage.class));
        assertThatThrownBy(() -> new VerificationMailer(sender, "sender@example.invalid", "https://example.invalid")
                .send("test@example.invalid", "mock-token"))
                .isInstanceOf(VerificationMailer.DeliveryUnavailable.class).hasMessage(null).hasNoCause();
    }
}
