-- Retain existing link hashes until expiry; all new verification emails use OTPs.
ALTER TABLE app_user ALTER COLUMN email_verification_hash TYPE VARCHAR(100);
ALTER TABLE app_user ADD COLUMN email_verification_attempts INTEGER NOT NULL DEFAULT 0;
