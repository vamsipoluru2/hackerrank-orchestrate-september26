-- Do not backfill financial meaning from legacy defaults, due dates or statuses.
ALTER TABLE app_user
    ADD COLUMN financial_profile_confirmed BOOLEAN,
    ADD COLUMN balance_as_of_date DATE,
    ADD COLUMN balance_basis VARCHAR(64),
    ADD COLUMN balance_observation_id UUID,
    ADD COLUMN engine_subject_ref UUID UNIQUE,
    ADD COLUMN expense_coverage_confirmed BOOLEAN,
    ADD COLUMN expected_debits_complete_through DATE,
    ADD CONSTRAINT ck_balance_basis CHECK (balance_basis IS NULL OR
        balance_basis = 'settled_cash_excluding_unsettled_debits');

ALTER TABLE financial_record
    ADD COLUMN settlement_date DATE,
    ADD COLUMN event_currency CHAR(3),
    ADD COLUMN cash_state VARCHAR(16),
    ADD COLUMN confirmation VARCHAR(16),
    ADD COLUMN income_kind VARCHAR(24),
    ADD COLUMN included_in_opening_balance BOOLEAN,
    ADD COLUMN inclusion_observation_id UUID,
    ADD CONSTRAINT ck_event_cash_state CHECK (cash_state IS NULL OR cash_state IN
        ('SETTLED','PENDING','SCHEDULED','CANCELLED','FAILED','UNREALIZED')),
    ADD CONSTRAINT ck_event_confirmation CHECK (confirmation IS NULL OR confirmation IN
        ('CONFIRMED','UNCONFIRMED','UNKNOWN')),
    ADD CONSTRAINT ck_event_income_kind CHECK (income_kind IS NULL OR income_kind IN
        ('SALARY','BONUS','COMMISSION','REFUND','INVESTMENT_GAIN','OTHER')),
    ADD CONSTRAINT ck_event_currency CHECK (event_currency IS NULL OR event_currency IN
        ('INR','USD','EUR','ZAR','IDR'));
CREATE INDEX ix_record_owner_settlement ON financial_record(owner_id, settlement_date);
