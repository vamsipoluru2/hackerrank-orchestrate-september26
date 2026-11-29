CREATE TABLE session_admission (
    session_id varchar(128) PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
    admitted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX session_admission_by_owner ON session_admission(user_id, admitted_at DESC);
