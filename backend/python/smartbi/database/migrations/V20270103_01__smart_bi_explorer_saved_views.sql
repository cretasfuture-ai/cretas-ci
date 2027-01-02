-- Factory Chart Explorer: factory-shared saved views (spec + visual viewOptions).
-- Forward-only, idempotent, PostgreSQL 13 compatible with strict tenant RLS.
CREATE TABLE IF NOT EXISTS smart_bi_explorer_saved_views (
    factory_id   VARCHAR(50)  NOT NULL CHECK (factory_id <> ''),
    dataset      VARCHAR(40)  NOT NULL CHECK (dataset <> ''),
    id           VARCHAR(64)  NOT NULL CHECK (id <> ''),
    name         VARCHAR(64)  NOT NULL CHECK (btrim(name) <> ''),
    spec         JSONB        NOT NULL,
    view_options JSONB        NOT NULL DEFAULT '{}'::jsonb,
    created_by   VARCHAR(64)  NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (factory_id, dataset, id)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_explorer_saved_views_name
    ON smart_bi_explorer_saved_views (factory_id, dataset, name);

CREATE INDEX IF NOT EXISTS idx_explorer_saved_views_lookup
    ON smart_bi_explorer_saved_views (factory_id, dataset, updated_at DESC);

ALTER TABLE smart_bi_explorer_saved_views ENABLE ROW LEVEL SECURITY;
ALTER TABLE smart_bi_explorer_saved_views FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation ON smart_bi_explorer_saved_views;
CREATE POLICY tenant_isolation ON smart_bi_explorer_saved_views FOR ALL
    USING (
        lower(btrim(current_setting('app.factory_id', true)))
            NOT IN ('', '__internal__', 'platform', '__platform__')
        AND factory_id = current_setting('app.factory_id', true)
    )
    WITH CHECK (
        lower(btrim(current_setting('app.factory_id', true)))
            NOT IN ('', '__internal__', 'platform', '__platform__')
        AND factory_id = current_setting('app.factory_id', true)
    );

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartbi_user') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON smart_bi_explorer_saved_views TO smartbi_user;
    END IF;
END
$$;
