-- P2.2: Gold tables for full Blacklake operational snapshots (PG 13 compatible, B655 RLS-isolated).

CREATE TABLE fact_external_finished_receipt (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    line_id               TEXT NOT NULL,
    receipt_date          DATE NOT NULL,
    order_no              TEXT NOT NULL,
    work_order_code       TEXT,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    warehouse_name        TEXT,
    unit                  TEXT,
    quantity              NUMERIC NOT NULL,
    cost_unit_price       NUMERIC,
    cost_amount           NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, line_id)
);

CREATE TABLE fact_external_stock_balance (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    balance_key           TEXT NOT NULL,
    as_of_date            DATE NOT NULL,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    warehouse_code        TEXT,
    warehouse_name        TEXT,
    unit                  TEXT,
    quantity              NUMERIC NOT NULL,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, balance_key)
);

CREATE TABLE fact_external_stock_movement (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    movement_key          TEXT NOT NULL,
    biz_date              DATE NOT NULL,
    direction             TEXT NOT NULL,
    biz_type              TEXT NOT NULL,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    warehouse_name        TEXT,
    unit                  TEXT,
    quantity              NUMERIC NOT NULL,
    order_count           NUMERIC NOT NULL,
    amount                NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, movement_key)
);

CREATE TABLE fact_external_work_order (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    work_order_code       TEXT NOT NULL,
    order_date            DATE NOT NULL,
    status                TEXT NOT NULL,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    unit                  TEXT,
    plan_end_date         TEXT,
    actual_end_date       TEXT,
    plan_qty              NUMERIC,
    good_qty              NUMERIC,
    defect_qty            NUMERIC,
    storage_qty           NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, work_order_code)
);

CREATE TABLE fact_external_purchase_order (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    order_code            TEXT NOT NULL,
    order_date            DATE NOT NULL,
    status                TEXT NOT NULL,
    vendor_code           TEXT,
    vendor_name           TEXT,
    plan_arrival_date     TEXT,
    item_count            NUMERIC,
    total_qty             NUMERIC,
    received_qty          NUMERIC,
    total_amount          NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, order_code)
);

CREATE TABLE fact_external_sale_order (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    order_no              TEXT NOT NULL,
    order_date            DATE NOT NULL,
    status                TEXT NOT NULL,
    customer_code         TEXT,
    customer_name         TEXT,
    is_overdue            TEXT,
    item_count            NUMERIC,
    total_qty             NUMERIC,
    shipped_qty           NUMERIC,
    return_qty            NUMERIC,
    total_amount          NUMERIC,
    tax_exclusive_amount  NUMERIC,
    invoiced_amount       NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, order_no)
);

CREATE TABLE fact_external_bom_item (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    bom_id                TEXT NOT NULL,
    updated_date          DATE NOT NULL,
    parent_product_code   TEXT NOT NULL,
    child_product_code    TEXT NOT NULL,
    feed_process_code     TEXT,
    unit_qty              NUMERIC NOT NULL,
    parent_base_qty       NUMERIC,
    loss_rate             NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, bom_id)
);

CREATE TABLE fact_external_partner_ledger (
    factory_id             VARCHAR(50) NOT NULL,
    source_system          VARCHAR(30) NOT NULL,
    partner_key            TEXT NOT NULL,
    as_of_date             DATE NOT NULL,
    partner_type           TEXT NOT NULL CHECK (partner_type IN ('customer', 'vendor')),
    partner_code           TEXT NOT NULL,
    partner_name           TEXT,
    contract_amount        NUMERIC,
    pending_invoice_amount NUMERIC,
    pending_amount         NUMERIC,
    settled_amount         NUMERIC,
    snapshot_id            BIGINT NOT NULL,
    snapshot_collected_at  TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, partner_key)
);

CREATE TABLE external_ops_snapshot_state (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    dataset               TEXT NOT NULL CHECK (dataset IN (
        'finished_receipt', 'stock_balance', 'stock_movement', 'work_order',
        'purchase_order_ext', 'sale_order_ext', 'bom_item', 'partner_ledger'
    )),
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, dataset)
);

DO $rls$
DECLARE
    tbl text;
    rule CONSTANT text := $$(
        (current_setting('app.factory_id', true) = '__platform__'
         AND current_setting('app.smartbi_platform_scope', true) = 'on')
        OR (lower(btrim(current_setting('app.factory_id', true)))
            NOT IN ('', '__internal__', 'platform', '__platform__')
            AND factory_id = current_setting('app.factory_id', true))
    )$$;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'fact_external_finished_receipt',
        'fact_external_stock_balance',
        'fact_external_stock_movement',
        'fact_external_work_order',
        'fact_external_purchase_order',
        'fact_external_sale_order',
        'fact_external_bom_item',
        'fact_external_partner_ledger',
        'external_ops_snapshot_state'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL USING %s WITH CHECK %s', tbl, rule, rule);
    END LOOP;
END
$rls$;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    fact_external_finished_receipt,
    fact_external_stock_balance,
    fact_external_stock_movement,
    fact_external_work_order,
    fact_external_purchase_order,
    fact_external_sale_order,
    fact_external_bom_item,
    fact_external_partner_ledger
TO smartbi_user;
GRANT SELECT, INSERT, UPDATE ON external_ops_snapshot_state TO smartbi_user;
