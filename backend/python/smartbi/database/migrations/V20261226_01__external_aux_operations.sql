-- P2.4: Gold tables for auxiliary Blacklake operational snapshots (PG 13 compatible, B655 RLS-isolated).

CREATE TABLE fact_external_invoicing_detail (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    line_id               TEXT NOT NULL,
    biz_date              DATE NOT NULL,
    order_no              TEXT NOT NULL,
    biz_type              TEXT NOT NULL,
    partner_type          TEXT,
    partner_name          TEXT,
    warehouse_name        TEXT,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    unit                  TEXT,
    associated_order_code TEXT,
    qty                   NUMERIC NOT NULL,
    total_invoice_qty     NUMERIC,
    real_invoice_qty      NUMERIC,
    rest_invoice_qty      NUMERIC,
    rest_invoice_amount   NUMERIC,
    unit_price            NUMERIC,
    tax_rate              NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, line_id)
);

CREATE TABLE fact_external_process_task (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    task_id               TEXT NOT NULL,
    updated_date          DATE NOT NULL,
    work_order_code       TEXT,
    process_name          TEXT NOT NULL,
    process_status        TEXT NOT NULL,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    unit                  TEXT,
    is_current_stage      TEXT,
    plan_qty              NUMERIC,
    good_qty              NUMERIC,
    defect_qty            NUMERIC,
    duration_seconds      NUMERIC,
    effective_seconds     NUMERIC,
    output_salary         NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, task_id)
);

CREATE TABLE fact_external_work_order_audit (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    audit_key             TEXT NOT NULL,
    as_of_date            DATE NOT NULL,
    audit_type            TEXT NOT NULL CHECK (audit_type IN ('unreturned_project', 'current_stage')),
    work_order_code       TEXT NOT NULL,
    status                TEXT,
    current_process_name  TEXT,
    last_seen_date        TEXT,
    action_note           TEXT,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, audit_key)
);

CREATE TABLE fact_external_purchase_requirement (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    req_code              TEXT NOT NULL,
    created_date          DATE NOT NULL,
    arrival_plan_date     TEXT,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    product_spec          TEXT,
    unit                  TEXT,
    vendor_name           TEXT,
    approve_status        TEXT NOT NULL,
    lack_status           TEXT NOT NULL,
    req_qty               NUMERIC NOT NULL,
    released_qty          NUMERIC,
    received_qty          NUMERIC,
    lack_qty              NUMERIC,
    loss_rate             NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, req_code)
);

CREATE TABLE fact_external_outsource_task (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    task_id               TEXT NOT NULL,
    outsource_date        DATE NOT NULL,
    order_code            TEXT NOT NULL,
    task_code             TEXT NOT NULL,
    work_order_code       TEXT,
    vendor_code           TEXT,
    vendor_name           TEXT,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    process_name          TEXT NOT NULL,
    unit                  TEXT,
    order_status          TEXT,
    task_status           TEXT,
    expect_end_date       TEXT,
    plan_qty              NUMERIC,
    issued_qty            NUMERIC,
    received_good_qty     NUMERIC,
    received_defect_qty   NUMERIC,
    pending_issue_qty     NUMERIC,
    pending_receive_qty   NUMERIC,
    return_qty            NUMERIC,
    return_material_qty   NUMERIC,
    unit_price            NUMERIC,
    total_amount          NUMERIC,
    tax_exclusive_amount  NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, task_id)
);

CREATE TABLE fact_external_outsource_movement (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    movement_id           TEXT NOT NULL,
    biz_date              DATE NOT NULL,
    direction             TEXT NOT NULL CHECK (direction IN ('deliver_return', 'receive_return')),
    post_type_name        TEXT NOT NULL,
    order_code            TEXT NOT NULL,
    task_code             TEXT,
    work_order_code       TEXT,
    vendor_name           TEXT,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    process_name          TEXT,
    unit                  TEXT,
    qty                   NUMERIC NOT NULL,
    unit_price            NUMERIC,
    task_amount           NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, movement_id)
);

CREATE TABLE fact_external_partner_price (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    price_key             TEXT NOT NULL,
    updated_date          DATE NOT NULL,
    partner_type          TEXT NOT NULL CHECK (partner_type IN ('customer', 'vendor')),
    partner_name          TEXT,
    product_code          TEXT NOT NULL,
    product_name          TEXT,
    product_spec          TEXT,
    price                 NUMERIC,
    last_price            NUMERIC,
    avg_price             NUMERIC,
    min_price             NUMERIC,
    max_price             NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, price_key)
);

CREATE TABLE fact_external_ar_document (
    factory_id            VARCHAR(50) NOT NULL,
    source_system         VARCHAR(30) NOT NULL,
    doc_key               TEXT NOT NULL,
    doc_date              DATE NOT NULL,
    doc_type              TEXT NOT NULL CHECK (doc_type IN ('receipt', 'receivable')),
    doc_no                TEXT NOT NULL,
    customer_name         TEXT,
    pay_mode              TEXT,
    type_desc             TEXT,
    due_date              TEXT,
    overdue_status        TEXT,
    overdue_days          NUMERIC,
    amount                NUMERIC,
    pending_amount        NUMERIC,
    settled_amount        NUMERIC,
    snapshot_id           BIGINT NOT NULL,
    snapshot_collected_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (factory_id, source_system, doc_key)
);

ALTER TABLE external_ops_snapshot_state
    DROP CONSTRAINT IF EXISTS external_ops_snapshot_state_dataset_check,
    ADD CONSTRAINT external_ops_snapshot_state_dataset_check CHECK (dataset IN (
        'finished_receipt', 'stock_balance', 'stock_movement', 'work_order',
        'purchase_order_ext', 'sale_order_ext', 'bom_item', 'partner_ledger',
        'invoicing_detail', 'process_task', 'work_order_audit', 'purchase_requirement',
        'outsource_task', 'outsource_movement', 'partner_price', 'ar_document'
    ));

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
        'fact_external_invoicing_detail',
        'fact_external_process_task',
        'fact_external_work_order_audit',
        'fact_external_purchase_requirement',
        'fact_external_outsource_task',
        'fact_external_outsource_movement',
        'fact_external_partner_price',
        'fact_external_ar_document'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', tbl);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL USING %s WITH CHECK %s', tbl, rule, rule);
    END LOOP;
END
$rls$;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    fact_external_invoicing_detail,
    fact_external_process_task,
    fact_external_work_order_audit,
    fact_external_purchase_requirement,
    fact_external_outsource_task,
    fact_external_outsource_movement,
    fact_external_partner_price,
    fact_external_ar_document
TO smartbi_user;
