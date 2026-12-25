-- P2.2: Extend external_source_snapshots dataset whitelist with 8 non-PII Blacklake operational datasets.
ALTER TABLE external_source_snapshots
    DROP CONSTRAINT ck_ess_dataset,
    ADD CONSTRAINT ck_ess_dataset CHECK (dataset IN (
        'report_output',
        'project_cost',
        'production_issue',
        'project_cost_process',
        'sales_order',
        'finished_receipt',
        'stock_balance',
        'stock_movement',
        'work_order',
        'purchase_order_ext',
        'sale_order_ext',
        'bom_item',
        'partner_ledger'
    ));
