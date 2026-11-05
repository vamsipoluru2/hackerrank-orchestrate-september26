package com.buyorwait.security;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.boot.autoconfigure.AutoConfigurations;
import org.springframework.boot.autoconfigure.mail.MailSenderAutoConfiguration;
import org.springframework.boot.test.context.ConfigDataApplicationContextInitializer;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.mail.javamail.JavaMailSenderImpl;

class MailConfigurationTest {
    private final ApplicationContextRunner context = new ApplicationContextRunner()
            .withInitializer(new ConfigDataApplicationContextInitializer())
            .withConfiguration(AutoConfigurations.of(MailSenderAutoConfiguration.class))
            .withPropertyValues("GMAIL_USERNAME=sender@example.invalid", "GMAIL_APP_PASSWORD=synthetic-test-value");

    @Test
    void localMailUsesExplicitIdentityWithoutWeakeningTransportChecks() {
        context.run(application -> {
            assertThat(application).hasNotFailed();
            JavaMailSenderImpl sender = application.getBean(JavaMailSenderImpl.class);
            assertThat(sender.getPort()).isEqualTo(465);
            var properties = sender.getJavaMailProperties();
            assertThat(properties.getProperty("mail.smtp.localhost")).isEqualTo("[127.0.0.1]");
            assertThat(properties.getProperty("mail.from")).isEqualTo("sender@example.invalid");
            assertThat(properties.getProperty("mail.smtp.auth")).isEqualTo("true");
            assertThat(properties.getProperty("mail.smtp.auth.mechanisms")).isEqualTo("PLAIN");
            assertThat(properties.getProperty("mail.smtp.ssl.enable")).isEqualTo("true");
            assertThat(properties.getProperty("mail.smtp.starttls.required")).isEqualTo("true");
            assertThat(properties.getProperty("mail.smtp.ssl.checkserveridentity")).isEqualTo("true");
            // Exercise MIME preparation without SMTP or a real recipient. The domain
            // comes from mail.from rather than discovering this machine's hostname.
            var message = sender.createMimeMessage();
            message.setText("Synthetic configuration test; never sent");
            message.saveChanges();
            assertThat(message.getMessageID().endsWith("@example.invalid>")).isTrue();
        });
    }

    @Test
    void deploymentCanSetItsOwnSmtpGreetingHostname() {
        context.withPropertyValues("SMTP_HELO_HOSTNAME=mail.example.invalid").run(application -> {
            assertThat(application).hasNotFailed();
            assertThat(application.getBean(JavaMailSenderImpl.class).getJavaMailProperties()
                    .getProperty("mail.smtp.localhost")).isEqualTo("mail.example.invalid");
        });
    }

    @Test
    void starttlsFallbackStillRequiresVerifiedEncryption() {
        context.withPropertyValues("GMAIL_SMTP_PORT=587", "GMAIL_SMTP_SSL_ENABLE=false").run(application -> {
            assertThat(application).hasNotFailed();
            var sender = application.getBean(JavaMailSenderImpl.class);
            assertThat(sender.getPort()).isEqualTo(587);
            var properties = sender.getJavaMailProperties();
            assertThat(properties.getProperty("mail.smtp.ssl.enable")).isEqualTo("false");
            assertThat(properties.getProperty("mail.smtp.starttls.enable")).isEqualTo("true");
            assertThat(properties.getProperty("mail.smtp.starttls.required")).isEqualTo("true");
            assertThat(properties.getProperty("mail.smtp.ssl.checkserveridentity")).isEqualTo("true");
        });
    }
}
