CREATE TABLE app_user (
    id BIGSERIAL PRIMARY KEY,
    email VARCHAR(320) NOT NULL UNIQUE,
    password_hash VARCHAR(100) NOT NULL,
    display_name VARCHAR(120) NOT NULL,
    home_currency CHAR(3) NOT NULL DEFAULT 'INR',
    current_balance NUMERIC(19, 2) NOT NULL DEFAULT 0,
    minimum_reserve NUMERIC(19, 2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_app_user_balance CHECK (current_balance >= 0),
    CONSTRAINT ck_app_user_reserve CHECK (minimum_reserve >= 0)
);

CREATE TABLE financial_record (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    kind VARCHAR(16) NOT NULL,
    label VARCHAR(160) NOT NULL,
    amount NUMERIC(19, 2) NOT NULL,
    due_date DATE NOT NULL,
    record_status VARCHAR(16) NOT NULL,
    flexible BOOLEAN NOT NULL DEFAULT FALSE,
    protected_expense BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_financial_record_amount CHECK (amount > 0)
);
CREATE INDEX ix_financial_record_owner_date ON financial_record(owner_id, due_date);

CREATE TABLE purchase_decision (
    id BIGSERIAL PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    item_name VARCHAR(160) NOT NULL,
    requested_amount NUMERIC(19, 2) NOT NULL,
    safe_to_pay_now NUMERIC(19, 2) NOT NULL,
    status VARCHAR(24) NOT NULL,
    recommendation VARCHAR(24) NOT NULL,
    explanation VARCHAR(600) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_purchase_amount CHECK (requested_amount > 0 AND safe_to_pay_now >= 0)
);
CREATE INDEX ix_purchase_decision_owner_created ON purchase_decision(owner_id, created_at DESC);