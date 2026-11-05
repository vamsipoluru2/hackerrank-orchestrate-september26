ALTER TABLE app_user
    ADD COLUMN login_otp_hash VARCHAR(100),
    ADD COLUMN login_otp_challenge_hash VARCHAR(64) UNIQUE,
    ADD COLUMN login_otp_expires_at TIMESTAMPTZ,
    ADD COLUMN login_otp_sent_at TIMESTAMPTZ,
    ADD COLUMN login_otp_attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN google_subject VARCHAR(255) UNIQUE;
