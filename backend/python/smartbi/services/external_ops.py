"""Tenant-scoped read-only loaders for extended Blacklake operational Gold tables (P2.2).

Gracefully returns ``None`` when tables have not yet been migrated so older environments
continue serving core metrics without 500s.
"""
from __future__ import annotations

from datetime import date

import asyncpg

from smartbi import config
from smartbi.gold.external_production_etl import DEMO_FACTORY_PREFIX


async def _query_rows(factory_id: str, sql: str, *args) -> list[asyncpg.Record] | None:
    if factory_id.startswith(DEMO_FACTORY_PREFIX):
        return None
    pool = await config.get_pg_pool()
    if pool is None:
        return None
    try:
        async with pool.acquire() as conn, conn.transaction(readonly=True):
            await conn.execute("SELECT set_config('app.factory_id', $1, true)", factory_id)
            return await conn.fetch(sql, *args)
    except asyncpg.UndefinedTableError:
        return None


async def load_finished_receipts(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT receipt_date, order_no, work_order_code, product_code, product_name,
                  warehouse_name, unit, quantity, snapshot_collected_at
           FROM fact_external_finished_receipt
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND receipt_date BETWEEN $2 AND $3
           ORDER BY receipt_date, order_no""",
        factory_id, start, end,
    )


async def load_stock_balance(factory_id: str) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT as_of_date, product_code, product_name, warehouse_code, warehouse_name,
                  unit, quantity, snapshot_collected_at
           FROM fact_external_stock_balance
           WHERE factory_id = $1 AND source_system = 'blacklake'
           ORDER BY quantity ASC, product_code ASC""",
        factory_id,
    )


async def load_stock_movements(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT biz_date, direction, biz_type, product_code, product_name,
                  warehouse_name, unit, quantity, order_count, amount
           FROM fact_external_stock_movement
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND biz_date BETWEEN $2 AND $3""",
        factory_id, start, end,
    )


async def load_work_orders(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT work_order_code, order_date, status, product_code, product_name,
                  unit, plan_end_date, actual_end_date, plan_qty, good_qty, defect_qty, storage_qty
           FROM fact_external_work_order
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND order_date BETWEEN $2 AND $3""",
        factory_id, start, end,
    )


async def load_purchase_orders(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT order_code, order_date, status, vendor_code, vendor_name,
                  plan_arrival_date, item_count, total_qty, received_qty, total_amount
           FROM fact_external_purchase_order
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND order_date BETWEEN $2 AND $3""",
        factory_id, start, end,
    )


async def load_sale_orders(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT order_no, order_date, status, customer_code, customer_name, is_overdue,
                  item_count, total_qty, shipped_qty, return_qty, total_amount,
                  tax_exclusive_amount, invoiced_amount
           FROM fact_external_sale_order
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND order_date BETWEEN $2 AND $3""",
        factory_id, start, end,
    )


async def load_bom_items(factory_id: str) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT bom_id, updated_date, parent_product_code, child_product_code,
                  feed_process_code, unit_qty, parent_base_qty, loss_rate
           FROM fact_external_bom_item
           WHERE factory_id = $1 AND source_system = 'blacklake'""",
        factory_id,
    )


async def load_partner_ledger(factory_id: str) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT partner_key, as_of_date, partner_type, partner_code, partner_name,
                  contract_amount, pending_invoice_amount, pending_amount, settled_amount
           FROM fact_external_partner_ledger
           WHERE factory_id = $1 AND source_system = 'blacklake'""",
        factory_id,
    )


async def load_process_costs(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT pc.work_order_code, wc.cost_date, wc.product_code, wc.product_name,
                  pc.process_name, pc.process_seq, pc.labor_amount, pc.duration_seconds
           FROM fact_external_work_order_process_cost pc
           JOIN fact_external_work_order_cost wc
             ON wc.factory_id = pc.factory_id
            AND wc.source_system = pc.source_system
            AND wc.work_order_code = pc.work_order_code
           WHERE pc.factory_id = $1 AND pc.source_system = 'blacklake'
             AND wc.cost_date BETWEEN $2 AND $3
           ORDER BY wc.cost_date DESC, pc.work_order_code, pc.process_seq""",
        factory_id, start, end,
    )


async def load_material_issues(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT line_id, issue_date, work_order_code, material_code, material_name,
                  unit, quantity, issue_cost
           FROM fact_external_material_issue
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND issue_date BETWEEN $2 AND $3
           ORDER BY issue_date DESC, line_id""",
        factory_id, start, end,
    )


async def load_invoicing_detail(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT line_id, biz_date, order_no, biz_type, partner_type, partner_name,
                  warehouse_name, product_code, product_name, unit, associated_order_code,
                  qty, total_invoice_qty, real_invoice_qty, rest_invoice_qty,
                  rest_invoice_amount, unit_price, tax_rate, snapshot_collected_at
           FROM fact_external_invoicing_detail
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND biz_date BETWEEN $2 AND $3
           ORDER BY biz_date DESC, order_no, line_id""",
        factory_id, start, end,
    )


async def load_process_tasks(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT task_id, updated_date, work_order_code, process_name, process_status,
                  product_code, product_name, unit, is_current_stage, plan_qty, good_qty,
                  defect_qty, duration_seconds, effective_seconds, output_salary,
                  snapshot_collected_at
           FROM fact_external_process_task
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND updated_date BETWEEN $2 AND $3
           ORDER BY updated_date DESC, task_id""",
        factory_id, start, end,
    )


async def load_work_order_audit(factory_id: str) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT audit_key, as_of_date, audit_type, work_order_code, status,
                  current_process_name, last_seen_date, action_note, snapshot_collected_at
           FROM fact_external_work_order_audit
           WHERE factory_id = $1 AND source_system = 'blacklake'
           ORDER BY audit_type, work_order_code""",
        factory_id,
    )


async def load_purchase_requirements(factory_id: str) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT req_code, created_date, arrival_plan_date, product_code, product_name,
                  product_spec, unit, vendor_name, approve_status, lack_status, req_qty,
                  released_qty, received_qty, lack_qty, loss_rate, snapshot_collected_at
           FROM fact_external_purchase_requirement
           WHERE factory_id = $1 AND source_system = 'blacklake'
           ORDER BY COALESCE(lack_qty, 0) DESC, created_date DESC, req_code""",
        factory_id,
    )


async def load_outsource_tasks(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT task_id, outsource_date, order_code, task_code, work_order_code,
                  vendor_code, vendor_name, product_code, product_name, process_name,
                  unit, order_status, task_status, expect_end_date, plan_qty, issued_qty,
                  received_good_qty, received_defect_qty, pending_issue_qty,
                  pending_receive_qty, return_qty, return_material_qty, unit_price,
                  total_amount, tax_exclusive_amount, snapshot_collected_at
           FROM fact_external_outsource_task
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND outsource_date BETWEEN $2 AND $3
           ORDER BY outsource_date DESC, task_code""",
        factory_id, start, end,
    )


async def load_outsource_movements(factory_id: str, start: date, end: date) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT movement_id, biz_date, direction, post_type_name, order_code, task_code,
                  work_order_code, vendor_name, product_code, product_name, process_name,
                  unit, qty, unit_price, task_amount, snapshot_collected_at
           FROM fact_external_outsource_movement
           WHERE factory_id = $1 AND source_system = 'blacklake'
             AND biz_date BETWEEN $2 AND $3
           ORDER BY biz_date DESC, movement_id""",
        factory_id, start, end,
    )


async def load_partner_prices(factory_id: str) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT price_key, updated_date, partner_type, partner_name, product_code,
                  product_name, product_spec, price, last_price, avg_price, min_price,
                  max_price, snapshot_collected_at
           FROM fact_external_partner_price
           WHERE factory_id = $1 AND source_system = 'blacklake'
           ORDER BY partner_type, partner_name NULLS LAST, product_code""",
        factory_id,
    )


async def load_ar_documents(factory_id: str) -> list[asyncpg.Record] | None:
    return await _query_rows(
        factory_id,
        """SELECT doc_key, doc_date, doc_type, doc_no, customer_name, pay_mode,
                  type_desc, due_date, overdue_status, overdue_days, amount,
                  pending_amount, settled_amount, snapshot_collected_at
           FROM fact_external_ar_document
           WHERE factory_id = $1 AND source_system = 'blacklake'
           ORDER BY doc_type, COALESCE(overdue_days, 0) DESC, doc_date DESC, doc_no""",
        factory_id,
    )
