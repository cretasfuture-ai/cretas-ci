-- P2.4: Extend external_source_snapshots dataset whitelist with 8 non-PII Blacklake auxiliary datasets (21 total).
ALTER TABLE external_source_snapshots
    DROP CONSTRAINT IF EXISTS ck_ess_dataset,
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
        'partner_ledger',
        'invoicing_detail',
        'process_task',
        'work_order_audit',
        'purchase_requirement',
        'outsource_task',
        'outsource_movement',
        'partner_price',
        'ar_document'
    ));
