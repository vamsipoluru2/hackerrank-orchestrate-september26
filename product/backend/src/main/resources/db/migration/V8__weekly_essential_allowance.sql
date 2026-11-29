ALTER TABLE app_user ADD COLUMN weekly_essential_allowance numeric(19,2)
    CHECK (weekly_essential_allowance >= 0);
