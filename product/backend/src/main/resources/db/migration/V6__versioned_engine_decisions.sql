-- Separate historical engine results; legacy purchase_decision remains unchanged.
CREATE TABLE engine_decision (
    id UUID PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    request_ref VARCHAR(128) NOT NULL,
    snapshot_ref VARCHAR(128) NOT NULL UNIQUE,
    contract_version VARCHAR(16) NOT NULL,
    engine_version VARCHAR(64) NOT NULL,
    capability VARCHAR(64) NOT NULL,
    input_fingerprint CHAR(64) NOT NULL,
    request_snapshot JSONB NOT NULL,
    validated_result JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_engine_owner_request UNIQUE(owner_id, request_ref),
    CONSTRAINT ck_engine_contract CHECK (contract_version = '1.0'),
    CONSTRAINT ck_engine_capability CHECK (capability = 'structured_full_payment_v1'),
    CONSTRAINT ck_engine_fingerprint CHECK (input_fingerprint ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_engine_snapshot_object CHECK (jsonb_typeof(request_snapshot) = 'object'),
    CONSTRAINT ck_engine_result_object CHECK (jsonb_typeof(validated_result) = 'object'
        AND coalesce(validated_result->>'outcome' = 'completed', false))
);
CREATE INDEX ix_engine_decision_owner_created ON engine_decision(owner_id, created_at DESC);
