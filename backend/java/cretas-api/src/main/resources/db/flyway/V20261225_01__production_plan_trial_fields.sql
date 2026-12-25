ALTER TABLE production_plans ADD COLUMN IF NOT EXISTS is_trial BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE production_plans ADD COLUMN IF NOT EXISTS trial_sample_id VARCHAR(191);
CREATE INDEX IF NOT EXISTS idx_production_plans_factory_trial
    ON production_plans (factory_id, is_trial) WHERE is_trial = TRUE;
