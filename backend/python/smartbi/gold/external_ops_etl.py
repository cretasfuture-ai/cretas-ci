"""Publish the 8 extended Blacklake operational snapshot datasets into SmartBI Gold tables."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import asyncpg

from .external_production_etl import DEMO_FACTORY_PREFIX, _quantity

OPS_DATASETS = (
    "finished_receipt",
    "stock_balance",
    "stock_movement",
    "work_order",
    "purchase_order_ext",
    "sale_order_ext",
    "bom_item",
    "partner_ledger",
    "invoicing_detail",
    "process_task",
    "work_order_audit",
    "purchase_requirement",
    "outsource_task",
    "outsource_movement",
    "partner_price",
    "ar_document",
)

# Point-in-time datasets replace factory rows atomically so deleted/zeroed entries do not linger.
_REPLACE_DATASETS = frozenset({
    "stock_balance",
    "bom_item",
    "partner_ledger",
    "work_order_audit",
    "purchase_requirement",
    "partner_price",
    "ar_document",
})

_LATEST_SQL = """
    SELECT DISTINCT ON (s.dataset)
        s.id, s.dataset, s.collected_at AT TIME ZONE 'UTC' AS collected_at, s.row_count, s.payload
    FROM external_source_snapshots AS s
    JOIN factory_external_integrations AS i USING (factory_id, external_system)
    WHERE s.factory_id = $1 AND s.external_system = 'blacklake' AND i.status = 'ACTIVE'
      AND s.dataset = ANY($2::text[])
    ORDER BY s.dataset, s.collected_at DESC, s.id DESC
"""


def _opt_dec(value) -> Decimal | None:
    return None if value is None else _quantity(value)


def _finished_receipt_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["lineId"],
            date.fromisoformat(row["receiptDate"]),
            row["orderNo"],
            row.get("workOrderCode"),
            row["productCode"],
            row.get("productName"),
            row.get("warehouseName"),
            row.get("unit"),
            _quantity(row["quantity"]),
            _opt_dec(row.get("costUnitPrice")),
            _opt_dec(row.get("costAmount")),
        )
        for row in payload
    ]


def _stock_balance_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["balanceKey"],
            date.fromisoformat(row["asOfDate"]),
            row["productCode"],
            row.get("productName"),
            row.get("warehouseCode"),
            row.get("warehouseName"),
            row.get("unit"),
            _quantity(row["quantity"]),
        )
        for row in payload
    ]


def _stock_movement_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["movementKey"],
            date.fromisoformat(row["bizDate"]),
            row["direction"],
            row["bizType"],
            row["productCode"],
            row.get("productName"),
            row.get("warehouseName"),
            row.get("unit"),
            _quantity(row["quantity"]),
            _quantity(row["orderCount"]),
            _opt_dec(row.get("amount")),
        )
        for row in payload
    ]


def _work_order_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["workOrderCode"],
            date.fromisoformat(row["orderDate"]),
            row["status"],
            row["productCode"],
            row.get("productName"),
            row.get("unit"),
            row.get("planEndDate"),
            row.get("actualEndDate"),
            _opt_dec(row.get("planQty")),
            _opt_dec(row.get("goodQty")),
            _opt_dec(row.get("defectQty")),
            _opt_dec(row.get("storageQty")),
        )
        for row in payload
    ]


def _purchase_order_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["orderCode"],
            date.fromisoformat(row["orderDate"]),
            row["status"],
            row.get("vendorCode"),
            row.get("vendorName"),
            row.get("planArrivalDate"),
            _opt_dec(row.get("itemCount")),
            _opt_dec(row.get("totalQty")),
            _opt_dec(row.get("receivedQty")),
            _opt_dec(row.get("totalAmount")),
        )
        for row in payload
    ]


def _sale_order_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["orderNo"],
            date.fromisoformat(row["orderDate"]),
            row["status"],
            row.get("customerCode"),
            row.get("customerName"),
            row.get("isOverdue"),
            _opt_dec(row.get("itemCount")),
            _opt_dec(row.get("totalQty")),
            _opt_dec(row.get("shippedQty")),
            _opt_dec(row.get("returnQty")),
            _opt_dec(row.get("totalAmount")),
            _opt_dec(row.get("taxExclusiveAmount")),
            _opt_dec(row.get("invoicedAmount")),
        )
        for row in payload
    ]


def _bom_item_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["bomId"],
            date.fromisoformat(row["updatedDate"]),
            row["parentProductCode"],
            row["childProductCode"],
            row.get("feedProcessCode"),
            _quantity(row["unitQty"]),
            _opt_dec(row.get("parentBaseQty")),
            _opt_dec(row.get("lossRate")),
        )
        for row in payload
    ]


def _partner_ledger_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["partnerKey"],
            date.fromisoformat(row["asOfDate"]),
            row["partnerType"],
            row["partnerCode"],
            row.get("partnerName"),
            _opt_dec(row.get("contractAmount")),
            _opt_dec(row.get("pendingInvoiceAmount")),
            _opt_dec(row.get("pendingAmount")),
            _opt_dec(row.get("settledAmount")),
        )
        for row in payload
    ]


def _invoicing_detail_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["lineId"],
            date.fromisoformat(row["bizDate"]),
            row["orderNo"],
            row["bizType"],
            row.get("partnerType"),
            row.get("partnerName"),
            row.get("warehouseName"),
            row["productCode"],
            row.get("productName"),
            row.get("unit"),
            row.get("associatedOrderCode"),
            _quantity(row["qty"]),
            _opt_dec(row.get("totalInvoiceQty")),
            _opt_dec(row.get("realInvoiceQty")),
            _opt_dec(row.get("restInvoiceQty")),
            _opt_dec(row.get("restInvoiceAmount")),
            _opt_dec(row.get("unitPrice")),
            _opt_dec(row.get("taxRate")),
        )
        for row in payload
    ]


def _process_task_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["taskId"],
            date.fromisoformat(row["updatedDate"]),
            row.get("workOrderCode"),
            row["processName"],
            row["processStatus"],
            row["productCode"],
            row.get("productName"),
            row.get("unit"),
            row.get("isCurrentStage"),
            _opt_dec(row.get("planQty")),
            _opt_dec(row.get("goodQty")),
            _opt_dec(row.get("defectQty")),
            _opt_dec(row.get("durationSeconds")),
            _opt_dec(row.get("effectiveSeconds")),
            _opt_dec(row.get("outputSalary")),
        )
        for row in payload
    ]


def _work_order_audit_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["auditKey"],
            date.fromisoformat(row["asOfDate"]),
            row["auditType"],
            row["workOrderCode"],
            row.get("status"),
            row.get("currentProcessName"),
            row.get("lastSeenDate"),
            row.get("actionNote"),
        )
        for row in payload
    ]


def _purchase_requirement_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["reqCode"],
            date.fromisoformat(row["createdDate"]),
            row.get("arrivalPlanDate"),
            row["productCode"],
            row.get("productName"),
            row.get("productSpec"),
            row.get("unit"),
            row.get("vendorName"),
            row["approveStatus"],
            row["lackStatus"],
            _quantity(row["reqQty"]),
            _opt_dec(row.get("releasedQty")),
            _opt_dec(row.get("receivedQty")),
            _opt_dec(row.get("lackQty")),
            _opt_dec(row.get("lossRate")),
        )
        for row in payload
    ]


def _outsource_task_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["taskId"],
            date.fromisoformat(row["outsourceDate"]),
            row["orderCode"],
            row["taskCode"],
            row.get("workOrderCode"),
            row.get("vendorCode"),
            row.get("vendorName"),
            row["productCode"],
            row.get("productName"),
            row["processName"],
            row.get("unit"),
            row.get("orderStatus"),
            row.get("taskStatus"),
            row.get("expectEndDate"),
            _opt_dec(row.get("planQty")),
            _opt_dec(row.get("issuedQty")),
            _opt_dec(row.get("receivedGoodQty")),
            _opt_dec(row.get("receivedDefectQty")),
            _opt_dec(row.get("pendingIssueQty")),
            _opt_dec(row.get("pendingReceiveQty")),
            _opt_dec(row.get("returnQty")),
            _opt_dec(row.get("returnMaterialQty")),
            _opt_dec(row.get("unitPrice")),
            _opt_dec(row.get("totalAmount")),
            _opt_dec(row.get("taxExclusiveAmount")),
        )
        for row in payload
    ]


def _outsource_movement_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["movementId"],
            date.fromisoformat(row["bizDate"]),
            row["direction"],
            row["postTypeName"],
            row["orderCode"],
            row.get("taskCode"),
            row.get("workOrderCode"),
            row.get("vendorName"),
            row["productCode"],
            row.get("productName"),
            row.get("processName"),
            row.get("unit"),
            _quantity(row["qty"]),
            _opt_dec(row.get("unitPrice")),
            _opt_dec(row.get("taskAmount")),
        )
        for row in payload
    ]


def _partner_price_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["priceKey"],
            date.fromisoformat(row["updatedDate"]),
            row["partnerType"],
            row.get("partnerName"),
            row["productCode"],
            row.get("productName"),
            row.get("productSpec"),
            _opt_dec(row.get("price")),
            _opt_dec(row.get("lastPrice")),
            _opt_dec(row.get("avgPrice")),
            _opt_dec(row.get("minPrice")),
            _opt_dec(row.get("maxPrice")),
        )
        for row in payload
    ]


def _ar_document_rows(payload: list[dict]) -> list[tuple]:
    return [
        (
            row["docKey"],
            date.fromisoformat(row["docDate"]),
            row["docType"],
            row["docNo"],
            row.get("customerName"),
            row.get("payMode"),
            row.get("typeDesc"),
            row.get("dueDate"),
            row.get("overdueStatus"),
            _opt_dec(row.get("overdueDays")),
            _opt_dec(row.get("amount")),
            _opt_dec(row.get("pendingAmount")),
            _opt_dec(row.get("settledAmount")),
        )
        for row in payload
    ]


_SPECS = {
    "finished_receipt": (
        "fact_external_finished_receipt",
        "line_id",
        ("line_id", "receipt_date", "order_no", "work_order_code", "product_code", "product_name",
         "warehouse_name", "unit", "quantity", "cost_unit_price", "cost_amount"),
        _finished_receipt_rows,
    ),
    "stock_balance": (
        "fact_external_stock_balance",
        "balance_key",
        ("balance_key", "as_of_date", "product_code", "product_name", "warehouse_code",
         "warehouse_name", "unit", "quantity"),
        _stock_balance_rows,
    ),
    "stock_movement": (
        "fact_external_stock_movement",
        "movement_key",
        ("movement_key", "biz_date", "direction", "biz_type", "product_code", "product_name",
         "warehouse_name", "unit", "quantity", "order_count", "amount"),
        _stock_movement_rows,
    ),
    "work_order": (
        "fact_external_work_order",
        "work_order_code",
        ("work_order_code", "order_date", "status", "product_code", "product_name", "unit",
         "plan_end_date", "actual_end_date", "plan_qty", "good_qty", "defect_qty", "storage_qty"),
        _work_order_rows,
    ),
    "purchase_order_ext": (
        "fact_external_purchase_order",
        "order_code",
        ("order_code", "order_date", "status", "vendor_code", "vendor_name", "plan_arrival_date",
         "item_count", "total_qty", "received_qty", "total_amount"),
        _purchase_order_rows,
    ),
    "sale_order_ext": (
        "fact_external_sale_order",
        "order_no",
        ("order_no", "order_date", "status", "customer_code", "customer_name", "is_overdue",
         "item_count", "total_qty", "shipped_qty", "return_qty", "total_amount",
         "tax_exclusive_amount", "invoiced_amount"),
        _sale_order_rows,
    ),
    "bom_item": (
        "fact_external_bom_item",
        "bom_id",
        ("bom_id", "updated_date", "parent_product_code", "child_product_code", "feed_process_code",
         "unit_qty", "parent_base_qty", "loss_rate"),
        _bom_item_rows,
    ),
    "partner_ledger": (
        "fact_external_partner_ledger",
        "partner_key",
        ("partner_key", "as_of_date", "partner_type", "partner_code", "partner_name",
         "contract_amount", "pending_invoice_amount", "pending_amount", "settled_amount"),
        _partner_ledger_rows,
    ),
    "invoicing_detail": (
        "fact_external_invoicing_detail",
        "line_id",
        ("line_id", "biz_date", "order_no", "biz_type", "partner_type", "partner_name",
         "warehouse_name", "product_code", "product_name", "unit", "associated_order_code",
         "qty", "total_invoice_qty", "real_invoice_qty", "rest_invoice_qty",
         "rest_invoice_amount", "unit_price", "tax_rate"),
        _invoicing_detail_rows,
    ),
    "process_task": (
        "fact_external_process_task",
        "task_id",
        ("task_id", "updated_date", "work_order_code", "process_name", "process_status",
         "product_code", "product_name", "unit", "is_current_stage", "plan_qty", "good_qty",
         "defect_qty", "duration_seconds", "effective_seconds", "output_salary"),
        _process_task_rows,
    ),
    "work_order_audit": (
        "fact_external_work_order_audit",
        "audit_key",
        ("audit_key", "as_of_date", "audit_type", "work_order_code", "status",
         "current_process_name", "last_seen_date", "action_note"),
        _work_order_audit_rows,
    ),
    "purchase_requirement": (
        "fact_external_purchase_requirement",
        "req_code",
        ("req_code", "created_date", "arrival_plan_date", "product_code", "product_name",
         "product_spec", "unit", "vendor_name", "approve_status", "lack_status", "req_qty",
         "released_qty", "received_qty", "lack_qty", "loss_rate"),
        _purchase_requirement_rows,
    ),
    "outsource_task": (
        "fact_external_outsource_task",
        "task_id",
        ("task_id", "outsource_date", "order_code", "task_code", "work_order_code",
         "vendor_code", "vendor_name", "product_code", "product_name", "process_name",
         "unit", "order_status", "task_status", "expect_end_date", "plan_qty", "issued_qty",
         "received_good_qty", "received_defect_qty", "pending_issue_qty",
         "pending_receive_qty", "return_qty", "return_material_qty", "unit_price",
         "total_amount", "tax_exclusive_amount"),
        _outsource_task_rows,
    ),
    "outsource_movement": (
        "fact_external_outsource_movement",
        "movement_id",
        ("movement_id", "biz_date", "direction", "post_type_name", "order_code", "task_code",
         "work_order_code", "vendor_name", "product_code", "product_name", "process_name",
         "unit", "qty", "unit_price", "task_amount"),
        _outsource_movement_rows,
    ),
    "partner_price": (
        "fact_external_partner_price",
        "price_key",
        ("price_key", "updated_date", "partner_type", "partner_name", "product_code",
         "product_name", "product_spec", "price", "last_price", "avg_price", "min_price", "max_price"),
        _partner_price_rows,
    ),
    "ar_document": (
        "fact_external_ar_document",
        "doc_key",
        ("doc_key", "doc_date", "doc_type", "doc_no", "customer_name", "pay_mode",
         "type_desc", "due_date", "overdue_status", "overdue_days", "amount",
         "pending_amount", "settled_amount"),
        _ar_document_rows,
    ),
}


async def _publish(conn: asyncpg.Connection, factory: str, snapshot: asyncpg.Record) -> None:
    dataset = snapshot["dataset"]
    snapshot_id, collected_at = snapshot["id"], snapshot["collected_at"]
    current = await conn.fetchrow(
        """SELECT snapshot_id, snapshot_collected_at FROM external_ops_snapshot_state
           WHERE factory_id = $1 AND source_system = 'blacklake' AND dataset = $2""",
        factory, dataset,
    )
    if current and (collected_at, snapshot_id) <= (current["snapshot_collected_at"], current["snapshot_id"]):
        return
    payload = json.loads(snapshot["payload"], parse_float=Decimal)
    if not isinstance(payload, list) or len(payload) != snapshot["row_count"]:
        raise ValueError(f"{dataset} row_count does not match payload")

    table, pk_col, cols, builder = _SPECS[dataset]
    data_rows = builder(payload)
    if len({r[0] for r in data_rows}) != len(data_rows):
        raise ValueError(f"{dataset} contains duplicate row keys")

    all_cols = (*cols, "snapshot_id", "snapshot_collected_at")
    if dataset in _REPLACE_DATASETS:
        await conn.execute(
            f"DELETE FROM {table} WHERE factory_id = $1 AND source_system = 'blacklake'",
            factory,
        )
    if data_rows:
        params = ", ".join(f"${i}" for i in range(3, len(all_cols) + 3))
        if dataset in _REPLACE_DATASETS:
            sql = f"INSERT INTO {table} (factory_id, source_system, {', '.join(all_cols)}) VALUES ($1, 'blacklake', {params})"
        else:
            updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in all_cols if c != pk_col)
            sql = (
                f"INSERT INTO {table} (factory_id, source_system, {', '.join(all_cols)}) "
                f"VALUES ($1, 'blacklake', {params}) "
                f"ON CONFLICT (factory_id, source_system, {pk_col}) DO UPDATE SET {updates}"
            )
        await conn.executemany(sql, [(factory, *r, snapshot_id, collected_at) for r in data_rows])

    await conn.execute(
        """INSERT INTO external_ops_snapshot_state
               (factory_id, source_system, dataset, snapshot_id, snapshot_collected_at)
           VALUES ($1, 'blacklake', $2, $3, $4)
           ON CONFLICT (factory_id, source_system, dataset) DO UPDATE
           SET snapshot_id = EXCLUDED.snapshot_id, snapshot_collected_at = EXCLUDED.snapshot_collected_at""",
        factory, dataset, snapshot_id, collected_at,
    )


async def sync_external_ops(source: asyncpg.Pool, target: asyncpg.Pool, factory: str) -> dict:
    if factory.startswith(DEMO_FACTORY_PREFIX):
        return {"snapshots": 0, "errors": []}
    async with source.acquire() as conn, conn.transaction(readonly=True):
        snapshots = await conn.fetch(_LATEST_SQL, factory, list(OPS_DATASETS))
    if snapshots:
        async with target.acquire() as conn, conn.transaction():
            await conn.execute("SELECT set_config('app.factory_id', $1, true)", factory)
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtext('external_ops'), hashtext($1))", factory,
            )
            for snapshot in snapshots:
                await _publish(conn, factory, snapshot)
    return {"snapshots": len(snapshots), "errors": []}
