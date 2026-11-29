ALTER TABLE app_user ADD COLUMN role varchar(16) NOT NULL DEFAULT 'USER'
    CHECK (role IN ('USER', 'ADMIN'));

CREATE TABLE auth_refresh_token (
    digest char(64) PRIMARY KEY,
    session_id varchar(128) NOT NULL REFERENCES session_admission(session_id) ON DELETE CASCADE,
    spent boolean NOT NULL DEFAULT false
);

CREATE UNIQUE INDEX auth_refresh_one_active ON auth_refresh_token(session_id) WHERE NOT spent;
CREATE INDEX auth_refresh_by_session ON auth_refresh_token(session_id);
