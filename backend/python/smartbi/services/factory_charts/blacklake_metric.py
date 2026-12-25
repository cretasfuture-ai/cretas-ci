"""Structured Blacklake metric answers for the unified AI entry (B476).

The Java tool already has the decision model's structured parameters (metric, dates, scope), so
this module never reads the user's sentence: no ``recognize``. The numbers come from the same
functions as the factory-analysis ask flow (``production_totals`` / ``_report_answer`` /
``blacklake_yield``), so both entries give the same reading for the same period.

Metric conventions (data definitions, not sentence rules):
- ``defects`` defaults to every stage and lists only non-zero entries (``_defect_summary``).
- ``good`` and ``defect_rate`` default to finished goods receipt (成品入库); ``defect_rate`` for
  finished goods is the whole-period rate.
- ``yield`` is the factory-wide work order yield shown on the production cost page; scope is ignored.
- ``process`` and ``all_stages`` both mean the per-stage breakdown (it includes 成品入库 as a stage).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import partial

from common.ai_output_language import DEFAULT_AI_LOCALE
from smartbi.services import external_ops as ops_store
from smartbi.services import external_production as snapshots

from . import blacklake_ask, blacklake_gaps, blacklake_yield, configured_blacklake_ask

METRICS = (
    "good",
    "defects",
    "defect_rate",
    "yield",
    "finished_receipt",
    "stock",
    "stock_movement",
    "work_order",
    "purchase_order",
    "sale_order",
    "bom_variance",
    "partner_ledger",
    "process_cost",
    "overview",
)
SCOPES = ("finished", "process", "all_stages")
_DEFAULT_SCOPE = {
    "good": "finished",
    "defects": "all_stages",
    "defect_rate": "finished",
    "yield": "finished",
    "finished_receipt": "finished",
    "stock": "all_stages",
    "stock_movement": "all_stages",
    "work_order": "all_stages",
    "purchase_order": "all_stages",
    "sale_order": "all_stages",
    "bom_variance": "all_stages",
    "partner_ledger": "all_stages",
    "process_cost": "process",
    "overview": "all_stages",
}
_EXTENDED_METRICS = (
    "finished_receipt",
    "stock",
    "stock_movement",
    "work_order",
    "purchase_order",
    "sale_order",
    "bom_variance",
    "partner_ledger",
    "process_cost",
    "overview",
)
MAX_DAYS = 366


@dataclass(frozen=True)
class MetricQuery:
    metric: str
    start: date
    end: date
    scope: str | None = None
    unit: str = ""
    keyword: str = ""

    def resolved_scope(self) -> str:
        return self.scope or _DEFAULT_SCOPE[self.metric]

    def validate(self) -> None:
        if self.metric not in METRICS:
            raise ValueError(f"unsupported metric: {self.metric}")
        if self.scope is not None and self.scope not in SCOPES:
            raise ValueError(f"unsupported scope: {self.scope}")
        if self.start > self.end:
            raise ValueError("startDate must not be after endDate")
        if (self.end - self.start).days + 1 > MAX_DAYS:
            raise ValueError(f"date range longer than {MAX_DAYS} days")


@dataclass(frozen=True)
class MetricAnswer:
    status: str  # answered | no_data | denied | not_configured
    text: str
    scope: str
    collected_at: str | None = None
    stale: bool = False


def _engine_scope(start: date, end: date) -> dict:
    # Rows are already limited to [start, end]; the chart engine only needs a month window that covers them.
    if start.year == end.year:
        return {"source": "business", "period_type": "month_range", "year": start.year,
                "start_month": start.month, "end_month": end.month}
    return {"source": "business", "period_type": "all", "year": end.year, "start_month": 1, "end_month": 12}


def _period(start: date, end: date, tr) -> dict:
    scope = _engine_scope(start, end)
    label = tr(f"{start} 至 {end}", f"{start} to {end}", f"Dal {start} al {end}")
    return configured_blacklake_ask._period_metadata(scope, label, start, end)


async def answer(http_request, factory_id: str, query: MetricQuery, locale: str = DEFAULT_AI_LOCALE) -> MetricAnswer:
    query.validate()
    scope = query.resolved_scope()
    tr = partial(blacklake_ask.localized_text, locale)
    if not await snapshots.has_configured_blacklake(factory_id):
        return MetricAnswer("not_configured", tr("本厂未启用黑湖生产来源。", "This factory does not use Blacklake.",
                                                 "Questa fabbrica non usa Blacklake."), scope)
    period = _period(query.start, query.end, tr)
    label = blacklake_ask.period_name(period, locale, exact_dates=True)

    if query.metric == "yield":
        reading = await blacklake_yield.read(http_request, factory_id, query.start, query.end, configured_source=True)
        if isinstance(reading, blacklake_yield.Denied):
            return MetricAnswer("denied", blacklake_yield.denied_text(reading, locale), scope)
        if reading is None:
            return MetricAnswer("no_data", blacklake_ask.no_data_answer(label, locale), scope)
        collected = blacklake_yield.collected_at(reading)
        text, answered = blacklake_yield.answer(reading, label, None, locale)
        coverage = await blacklake_gaps.coverage_notice(factory_id, query.start, query.end, tr)
        return MetricAnswer("answered" if answered else "no_data",
                            text + configured_blacklake_ask._provenance(collected, reading["stale"], tr) + coverage, scope,
                            _iso(collected), bool(reading["stale"]))

    if query.metric in _EXTENDED_METRICS:
        return await _answer_extended(http_request, factory_id, query, scope, label, tr)

    data = await snapshots.load_external_production(factory_id, query.start, query.end, configured_source=True)
    rows = data.rows if data else []
    collected = data.collected_at if data else None
    stale = bool(data and data.stale)
    unit = blacklake_ask._unit(query.unit) if query.unit else ""
    if query.metric == "good":
        text = configured_blacklake_ask.production_totals(
            rows, tr, stages=scope != "finished", unit_scope=unit, metric="good", locale=locale)
        if not text and scope == "finished":
            # Blacklake factories like LIUSHANMEN record finished goods in stock_order (成品入库) rather than output stages.
            receipt_ans = await _answer_finished_receipt(factory_id, query.start, query.end, label, tr)
            if receipt_ans.status == "answered":
                return receipt_ans
        if text:
            text = period["label"] + tr("：", ": ", ": ") + text
    else:
        kind = "finished" if scope == "finished" else "process"
        intent = blacklake_ask.ReportQuestion(kind, query.metric, unit)
        text, _, _ = configured_blacklake_ask._report_answer(
            "", _engine_scope(query.start, query.end), period, data, rows, None, locale,
            intent=intent, overall=query.metric == "defect_rate" and kind == "finished")
    provenance = configured_blacklake_ask._provenance(collected, stale, tr)
    provenance += await blacklake_gaps.coverage_notice(factory_id, query.start, query.end, tr)
    if not text:
        return MetricAnswer("no_data", blacklake_ask.no_data_answer(label, locale) + provenance, scope,
                            _iso(collected), stale)
    return MetricAnswer("answered", text + provenance, scope, _iso(collected), stale)


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _fmt_dec(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "-0.0") else text


def _matches_kw(kw: str, *values) -> bool:
    needle = kw.strip().casefold()
    if not needle:
        return True
    return any(needle in str(v or "").casefold() for v in values)


def _fmt_money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'))}"


async def _has_full_finance_access(http_request, factory_id: str) -> bool:
    from . import cost_scope
    try:
        access = await cost_scope.resolve_cost_scope(http_request, factory_id, [])
        return bool(access.is_full)
    except Exception:
        return False


async def _answer_finished_receipt(factory_id: str, start: date, end: date, label: str, tr,
                                   keyword: str = "") -> MetricAnswer:
    rows = await ops_store.load_finished_receipts(factory_id, start, end)
    if not rows:
        return MetricAnswer("no_data", f"{label}，黑湖暂无成品入库单记录。来源：黑湖成品入库单。", "finished")
    kw = keyword.strip()
    if kw:
        rows = [r for r in rows if _matches_kw(kw, r.get("product_name"), r.get("product_code"),
                                               r.get("warehouse_name"), r.get("order_no"))]
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖成品入库单中未找到包含「{kw}」的记录。来源：黑湖成品入库单。", "finished")
    by_unit: dict[str, Decimal] = {}
    for r in rows:
        u = str(r["unit"] or "").strip() or "未知单位"
        by_unit[u] = by_unit.get(u, Decimal("0")) + Decimal(str(r["quantity"] or 0))
    parts = "；".join(f"{u} {_fmt_dec(q)}" for u, q in sorted(by_unit.items(), key=lambda kv: kv[1], reverse=True))
    collected = rows[0]["snapshot_collected_at"]
    scope_txt = f"（筛选：{kw}）" if kw else ""
    text = f"{label}：成品入库{scope_txt}共 {len(rows)} 行，按单位分别统计：{parts}（不跨单位相加）。来源：黑湖成品入库单。"
    return MetricAnswer("answered", text, "finished", _iso(collected), False)


async def _answer_extended(http_request, factory_id: str, query: MetricQuery, scope: str, label: str, tr) -> MetricAnswer:
    kw = query.keyword.strip()
    if query.metric == "finished_receipt":
        return await _answer_finished_receipt(factory_id, query.start, query.end, label, tr, kw)
    if query.metric == "stock":
        rows = await ops_store.load_stock_balance(factory_id)
        if not rows:
            return MetricAnswer("no_data", "黑湖暂无分仓库存余额快照。来源：黑湖。", scope)
        as_of = str(rows[0]["as_of_date"])
        collected = _iso(rows[0]["snapshot_collected_at"])
        if kw:
            matched = [r for r in rows if _matches_kw(kw, r.get("product_name"), r.get("product_code"),
                                                     r.get("warehouse_name"), r.get("warehouse_code"))]
            if not matched:
                return MetricAnswer("no_data", f"截至 {as_of}：黑湖分仓库存快照中未找到包含「{kw}」的记录。来源：黑湖分仓库存快照。", scope, collected, False)
            by_unit: dict[str, Decimal] = {}
            for r in matched:
                u = str(r["unit"] or "").strip() or "未知单位"
                by_unit[u] = by_unit.get(u, Decimal("0")) + Decimal(str(r["quantity"] or 0))
            totals = "；".join(f"{_fmt_dec(q)} {u}" for u, q in sorted(by_unit.items(), key=lambda kv: kv[1], reverse=True))
            details = "；".join(
                f"{r['product_name'] or r['product_code']}（{r['warehouse_name'] or r['warehouse_code']}）{_fmt_dec(Decimal(str(r['quantity'] or 0)))} {r['unit'] or ''}".strip()
                for r in matched[:8]
            )
            negs = sum(1 for r in matched if Decimal(str(r["quantity"] or 0)) < 0)
            neg_note = f"，其中负库存异常 {negs} 条" if negs else ""
            text = (f"截至 {as_of}：「{kw}」命中 {len(matched)} 条库存记录{neg_note}，"
                    f"按单位合计：{totals}（不跨单位相加）。明细：{details}。来源：黑湖分仓库存快照。")
            return MetricAnswer("answered", text, scope, collected, False)
        warehouses = {str(r["warehouse_name"] or r["warehouse_code"] or "").strip() for r in rows} - {""}
        pos = sum(1 for r in rows if Decimal(str(r["quantity"] or 0)) > 0)
        negs = [r for r in rows if Decimal(str(r["quantity"] or 0)) < 0]
        neg_detail = "；".join(
            f"{r['product_name'] or r['product_code']}（{r['warehouse_name'] or r['warehouse_code']}）"
            f"{_fmt_dec(Decimal(str(r['quantity'])))} {r['unit'] or ''}".strip()
            for r in negs[:5]
        )
        text = f"截至 {as_of}：黑湖覆盖 {len(warehouses)} 个仓库共 {len(rows)} 条库存余额，正库存 {pos} 条，负库存异常 {len(negs)} 条"
        if neg_detail:
            text += f"（示例：{neg_detail}）"
        text += "。来源：黑湖分仓库存快照。"
        return MetricAnswer("answered", text, scope, collected, False)
    if query.metric == "stock_movement":
        rows = await ops_store.load_stock_movements(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无出入库流水汇总记录。来源：黑湖出入库流水。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("product_name"), r.get("product_code"),
                                                   r.get("warehouse_name"), r.get("biz_type"), r.get("direction"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖出入库流水中未找到包含「{kw}」的记录。来源：黑湖出入库流水。", scope)
        grouped: dict[tuple[str, str], Decimal] = {}
        orders = 0
        for r in rows:
            d = str(r.get("direction") or "其他").strip()
            u = str(r.get("unit") or "").strip() or "未知单位"
            key = (d, u)
            grouped[key] = grouped.get(key, Decimal("0")) + Decimal(str(r.get("quantity") or 0))
            orders += int(r.get("order_count") or 0)
        parts = "；".join(f"{d} {_fmt_dec(q)} {u}" for (d, u), q in sorted(grouped.items())[:8])
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = f"{label}：黑湖出入库流水{scope_txt}共 {len(rows)} 条汇总行（累计单据 {orders} 张），分方向按单位统计：{parts}（不跨单位相加）。来源：黑湖出入库流水。"
        return MetricAnswer("answered", text, scope, None, False)
    if query.metric == "work_order":
        rows = await ops_store.load_work_orders(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无生产工单记录。来源：黑湖。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("product_name"), r.get("product_code"), r.get("work_order_code"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖生产工单中未找到包含「{kw}」的记录。来源：黑湖工单快照。", scope)
        stats = _summarize_work_orders(rows)
        rate = f"{stats['completionRatePct']}%" if stats["completionRatePct"] is not None else "无可计算分母"
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"{label}：黑湖生产工单{scope_txt}共 {stats['total']} 单（完工 {stats['completed']} 单，"
                f"进行中 {stats['inProgress']} 单，逾期未完 {stats['overdue']} 单，完工率 {rate}）。来源：黑湖工单快照。")
        return MetricAnswer("answered", text, scope, None, False)
    if query.metric == "purchase_order":
        rows = await ops_store.load_purchase_orders(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无采购订单记录。来源：黑湖。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("vendor_name"), r.get("vendor_code"), r.get("order_code"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖采购订单中未找到包含「{kw}」的记录。来源：黑湖采购订单快照。", scope)
        stats = _summarize_purchase_orders(rows)
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"{label}：黑湖采购订单{scope_txt}共 {stats['orderCount']} 单（已完成 {stats['completedCount']} 单，"
                f"待闭环 {stats['openCount']} 单）。来源：黑湖采购订单快照（不含敏感单价）。")
        return MetricAnswer("answered", text, scope, None, False)
    if query.metric == "sale_order":
        rows = await ops_store.load_sale_orders(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无销售订单记录。来源：黑湖。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("customer_name"), r.get("customer_code"), r.get("order_no"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖销售订单中未找到包含「{kw}」的记录。来源：黑湖销售订单快照。", scope)
        stats = _summarize_sale_orders(rows)
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"{label}：黑湖销售订单{scope_txt}共 {stats['orderCount']} 单（待闭环 {stats['openCount']} 单，"
                f"逾期 {stats['overdueCount']} 单）。来源：黑湖销售订单快照（不含敏感金额）。")
        return MetricAnswer("answered", text, scope, None, False)
    if query.metric == "bom_variance":
        boms = await ops_store.load_bom_items(factory_id)
        if not boms:
            return MetricAnswer("no_data", "黑湖暂无 BOM 配方快照。来源：黑湖。", scope)
        if kw:
            matched_boms = [r for r in boms if _matches_kw(kw, r.get("parent_product_code"), r.get("child_product_code"))]
            if not matched_boms:
                return MetricAnswer("no_data", f"黑湖 BOM 快照中未找到包含「{kw}」的配方记录。来源：黑湖 BOM 快照。", scope)
            items = "；".join(
                f"{r['parent_product_code']}→{r['child_product_code']} 用量{_fmt_dec(Decimal(str(r['unit_qty'] or 0)))}"
                + (f"/基数{_fmt_dec(Decimal(str(r['parent_base_qty'])))}" if r.get("parent_base_qty") else "")
                + (f" 损耗{r['loss_rate']}" if r.get("loss_rate") not in (None, "") else "")
                for r in matched_boms[:8]
            )
            text = f"黑湖 BOM 配方筛选「{kw}」命中 {len(matched_boms)} 条：{items}。来源：黑湖 BOM 快照。"
            return MetricAnswer("answered", text, scope, None, False)
        parents = {str(r["parent_product_code"]) for r in boms}
        issues = await ops_store.load_material_issues(factory_id, query.start, query.end)
        issue_note = ""
        if issues:
            issue_note = f"；{label}同期黑湖领料明细 {len(issues)} 条，可按工单核对实领与标准用量偏差"
        text = f"黑湖当前同步标准 BOM 配方 {len(boms)} 条，覆盖 {len(parents)} 个父项产品{issue_note}。来源：黑湖 BOM 快照。"
        return MetricAnswer("answered", text, scope, None, False)
    if query.metric == "partner_ledger":
        if not await _has_full_finance_access(http_request, factory_id):
            return MetricAnswer("denied", "往来账款与待开票金额需财务查看权限，已隐藏。来源：黑湖往来台账。", scope)
        rows = await ops_store.load_partner_ledger(factory_id)
        if not rows:
            return MetricAnswer("no_data", "黑湖暂无往来台账（客户应收/待开票及供应商应付）快照。来源：黑湖。", scope)
        want_vendor = kw.casefold() in ("vendor", "supplier", "ap", "应付", "供应商")
        want_customer = kw.casefold() in ("customer", "ar", "应收", "客户", "开票", "待开票")
        if want_vendor:
            filtered = [r for r in rows if r["partner_type"] == "vendor"]
        elif want_customer:
            filtered = [r for r in rows if r["partner_type"] == "customer"]
        elif kw:
            filtered = [r for r in rows if _matches_kw(kw, r.get("partner_name"), r.get("partner_code"), r.get("partner_type"))]
        else:
            filtered = list(rows)
        if not filtered:
            return MetricAnswer("no_data", f"黑湖往来台账中未找到包含「{kw}」的往来方记录。来源：黑湖往来台账。", scope)
        as_of = str(filtered[0]["as_of_date"])
        cust = [r for r in filtered if r["partner_type"] == "customer"]
        vend = [r for r in filtered if r["partner_type"] == "vendor"]
        parts = []
        if cust:
            c_inv = sum((Decimal(str(r["pending_invoice_amount"])) for r in cust if r["pending_invoice_amount"] is not None), Decimal("0"))
            c_rec = sum((Decimal(str(r["pending_amount"])) for r in cust if r["pending_amount"] is not None), Decimal("0"))
            top_c = sorted(cust, key=lambda r: Decimal(str(r["pending_invoice_amount"] or r["pending_amount"] or 0)), reverse=True)[:3]
            top_c_txt = "、".join(
                f"{r['partner_name'] or r['partner_code']}（待开票 {_fmt_money(Decimal(str(r['pending_invoice_amount'] or 0)))} 元/待收 {_fmt_money(Decimal(str(r['pending_amount'] or 0)))} 元）"
                for r in top_c
            )
            parts.append(f"客户 {len(cust)} 家：待开票合计 {_fmt_money(c_inv)} 元，待收款合计 {_fmt_money(c_rec)} 元（前几位：{top_c_txt}）")
        if vend:
            v_pay = sum((Decimal(str(r["pending_amount"])) for r in vend if r["pending_amount"] is not None), Decimal("0"))
            top_v = sorted(vend, key=lambda r: Decimal(str(r["pending_amount"] or 0)), reverse=True)[:3]
            top_v_txt = "、".join(
                f"{r['partner_name'] or r['partner_code']}（待付 {_fmt_money(Decimal(str(r['pending_amount'] or 0)))} 元）"
                for r in top_v
            )
            parts.append(f"供应商 {len(vend)} 家：待付款合计 {_fmt_money(v_pay)} 元（前几位：{top_v_txt}）")
        return MetricAnswer("answered", f"截至 {as_of}：黑湖往来台账——" + "；".join(parts) + "。来源：黑湖往来台账。", scope)
    if query.metric == "process_cost":
        if not await _has_full_finance_access(http_request, factory_id):
            return MetricAnswer("denied", "工序人工与加工成本需财务查看权限，已隐藏。来源：黑湖工单工序成本。", scope)
        rows = await ops_store.load_process_costs(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无工序人工与加工成本明细。来源：黑湖工单工序成本。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("process_name"), r.get("product_name"), r.get("product_code"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖工序成本中未找到包含「{kw}」的记录。来源：黑湖工单工序成本。", scope)
        by_proc: dict[str, tuple[Decimal, int, int]] = {}
        for r in rows:
            p = str(r.get("process_name") or "未命名工序").strip()
            amt, secs, cnt = by_proc.get(p, (Decimal("0"), 0, 0))
            by_proc[p] = (amt + Decimal(str(r.get("labor_amount") or 0)), secs + int(r.get("duration_seconds") or 0), cnt + 1)
        ranked = sorted(by_proc.items(), key=lambda kv: kv[1][0], reverse=True)
        total_amt = sum((v[0] for v in by_proc.values()), Decimal("0"))
        top_txt = "；".join(
            f"{p} {_fmt_money(amt)} 元（{cnt} 行/{round(secs / 3600, 1)} 小时）"
            for p, (amt, secs, cnt) in ranked[:6]
        )
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"{label}：黑湖工序人工成本{scope_txt}共覆盖 {len(ranked)} 道工序、"
                f"合计 {_fmt_money(total_amt)} 元（不含制造费用）。排行：{top_txt}。来源：黑湖工单工序成本。")
        return MetricAnswer("answered", text, scope)
    if query.metric == "overview":
        s = await operational_summary(factory_id, query.start, query.end)
        if s.status != "answered":
            return MetricAnswer(s.status, f"{label}，黑湖暂无可汇总的经营数据。来源：黑湖。", scope, s.collected_at, s.stale)
        parts = []
        if s.unit_totals:
            ut = "、".join(f"{u['goodQty']} {u['unit']}" for u in s.unit_totals[:3])
            parts.append(f"报工 {s.report_days} 天共 {s.report_count} 次（按单位：{ut}）")
        if s.work_orders:
            wo = s.work_orders
            parts.append(f"工单 {wo['total']} 单（完工 {wo['completed']}、进行中 {wo['inProgress']}、逾期 {wo['overdue']}）")
        if s.finished_receipts:
            fr = s.finished_receipts
            ft = "、".join(f"{u['qty']} {u['unit']}" for u in fr["unitTotals"][:3])
            parts.append(f"成品入库 {fr['receiptCount']} 行（{ft}）")
        if s.inventory:
            inv = s.inventory
            parts.append(f"库存覆盖 {inv['warehouseCount']} 仓 {inv['totalRows']} 条（负库存异常 {inv['negativeRows']} 条）")
        if s.sales_fulfillment:
            so = s.sales_fulfillment
            parts.append(f"销售 {so['orderCount']} 单（待闭环 {so['openCount']}、逾期 {so['overdueCount']}）")
        if s.procurement:
            po = s.procurement
            parts.append(f"采购 {po['orderCount']} 单（已完成 {po['completedCount']}、待闭环 {po['openCount']}）")
        if s.bom:
            parts.append(f"BOM {s.bom['parentCount']} 个父项/{s.bom['itemCount']} 行")
        text = f"{label}：黑湖经营总览——" + "；".join(parts) + "。来源：黑湖综合快照（敏感金额按权限独立查询，不跨单位相加）。"
        return MetricAnswer("answered", text, scope, s.collected_at, s.stale)
    return MetricAnswer("no_data", blacklake_ask.no_data_answer(label, locale=DEFAULT_AI_LOCALE), scope)


def _summarize_work_orders(rows) -> dict:
    total = len(rows)
    completed = sum(1 for r in rows if str(r["status"]) in ("20", "30", "已完成", "已结束"))
    in_progress = sum(1 for r in rows if str(r["status"]) in ("10", "进行中"))
    today_str = date.today().isoformat()
    overdue = sum(
        1 for r in rows
        if str(r["status"]) not in ("20", "30", "已完成", "已结束")
        and r["plan_end_date"] and str(r["plan_end_date"])[:10] < today_str
    )
    pct = _fmt_dec((Decimal(completed) * Decimal(100) / Decimal(total)).quantize(Decimal("0.01"))) if total > 0 else None
    return {
        "total": total,
        "completed": completed,
        "inProgress": in_progress,
        "overdue": overdue,
        "completionRatePct": pct,
    }


def _summarize_finished_receipts(rows) -> dict:
    buckets: dict[str, Decimal] = {}
    for r in rows:
        u = str(r["unit"] or "").strip() or "未知单位"
        buckets[u] = buckets.get(u, Decimal("0")) + Decimal(str(r["quantity"] or 0))
    ordered = sorted(buckets.items(), key=lambda kv: kv[1], reverse=True)[:4]
    return {
        "receiptCount": len(rows),
        "unitTotals": [{"unit": u, "qty": _fmt_dec(q)} for u, q in ordered],
    }


def _summarize_inventory(rows) -> dict:
    warehouses = {str(r["warehouse_name"] or r["warehouse_code"] or "").strip() for r in rows} - {""}
    pos = sum(1 for r in rows if Decimal(str(r["quantity"] or 0)) > 0)
    negs = [r for r in rows if Decimal(str(r["quantity"] or 0)) < 0]
    neg_top = [
        {
            "productName": str(r["product_name"] or r["product_code"]),
            "warehouseName": str(r["warehouse_name"] or r["warehouse_code"] or ""),
            "qty": _fmt_dec(Decimal(str(r["quantity"]))),
            "unit": str(r["unit"] or ""),
        }
        for r in negs[:5]
    ]
    return {
        "asOfDate": str(rows[0]["as_of_date"]),
        "warehouseCount": len(warehouses),
        "totalRows": len(rows),
        "positiveRows": pos,
        "negativeRows": len(negs),
        "negativeTop": neg_top,
    }


def _summarize_purchase_orders(rows) -> dict:
    done = sum(1 for r in rows if any(k in str(r["status"]) for k in ("完成", "结束", "关闭", "COMPLETE", "CLOSED")))
    return {"orderCount": len(rows), "completedCount": done, "openCount": max(0, len(rows) - done)}


def _summarize_sale_orders(rows) -> dict:
    done = sum(1 for r in rows if any(k in str(r["status"]) for k in ("完成", "结束", "关闭", "COMPLETE", "CLOSED")))
    overdue = sum(1 for r in rows if str(r["is_overdue"] or "").lower() == "true")
    total_amt = sum((Decimal(str(r["total_amount"])) for r in rows if r["total_amount"] is not None), Decimal("0"))
    invoiced_amt = sum((Decimal(str(r["invoiced_amount"])) for r in rows if r["invoiced_amount"] is not None), Decimal("0"))
    has_amt = any(r["total_amount"] is not None for r in rows)
    has_inv = any(r["invoiced_amount"] is not None for r in rows)
    return {
        "orderCount": len(rows),
        "openCount": max(0, len(rows) - done),
        "overdueCount": overdue,
        "totalAmount": _fmt_dec(total_amt) if has_amt else None,
        "invoicedAmount": _fmt_dec(invoiced_amt) if has_inv else None,
    }


def _summarize_partner_ledger(rows) -> dict:
    cust = [r for r in rows if r["partner_type"] == "customer"]
    vend = [r for r in rows if r["partner_type"] == "vendor"]
    c_inv = sum((Decimal(str(r["pending_invoice_amount"])) for r in cust if r["pending_invoice_amount"] is not None), Decimal("0"))
    c_rec = sum((Decimal(str(r["pending_amount"])) for r in cust if r["pending_amount"] is not None), Decimal("0"))
    v_pay = sum((Decimal(str(r["pending_amount"])) for r in vend if r["pending_amount"] is not None), Decimal("0"))
    return {
        "customerCount": len(cust),
        "vendorCount": len(vend),
        "customerPendingInvoiceAmount": _fmt_dec(c_inv) if any(r["pending_invoice_amount"] is not None for r in cust) else None,
        "customerPendingReceiveAmount": _fmt_dec(c_rec) if any(r["pending_amount"] is not None for r in cust) else None,
        "vendorPendingPaymentAmount": _fmt_dec(v_pay) if any(r["pending_amount"] is not None for r in vend) else None,
    }


@dataclass(frozen=True)
class OperationalSummary:
    status: str  # answered | no_data | not_configured
    collected_at: str | None
    stale: bool
    report_days: int
    report_count: int
    process_count: int
    product_count: int
    row_count: int
    nonzero_defect_rows: int
    defect_rate_pct: str | None
    unit_totals: list[dict[str, str]]
    work_orders: dict | None = None
    finished_receipts: dict | None = None
    inventory: dict | None = None
    procurement: dict | None = None
    sales_fulfillment: dict | None = None
    bom: dict | None = None
    partner_ledger: dict | None = None


async def operational_summary(factory_id: str, start: date, end: date) -> OperationalSummary:
    """Aggregate Blacklake daily production metrics + optional P2.2 extended domains without mixing units."""
    if start > end:
        raise ValueError("startDate must not be after endDate")
    if (end - start).days + 1 > MAX_DAYS:
        raise ValueError(f"date range longer than {MAX_DAYS} days")
    if not await snapshots.has_configured_blacklake(factory_id):
        return OperationalSummary("not_configured", None, False, 0, 0, 0, 0, 0, 0, None, [])
    data = await snapshots.load_external_production(factory_id, start, end, configured_source=True)
    rows = data.rows if data else []
    collected = _iso(data.collected_at) if data else None
    stale = bool(data and data.stale)

    wo_rows = await ops_store.load_work_orders(factory_id, start, end)
    fr_rows = await ops_store.load_finished_receipts(factory_id, start, end)
    st_rows = await ops_store.load_stock_balance(factory_id)
    po_rows = await ops_store.load_purchase_orders(factory_id, start, end)
    so_rows = await ops_store.load_sale_orders(factory_id, start, end)
    bom_rows = await ops_store.load_bom_items(factory_id)
    pl_rows = await ops_store.load_partner_ledger(factory_id)

    ext = {
        "work_orders": _summarize_work_orders(wo_rows) if wo_rows else None,
        "finished_receipts": _summarize_finished_receipts(fr_rows) if fr_rows else None,
        "inventory": _summarize_inventory(st_rows) if st_rows else None,
        "procurement": _summarize_purchase_orders(po_rows) if po_rows else None,
        "sales_fulfillment": _summarize_sale_orders(so_rows) if so_rows else None,
        "bom": {"itemCount": len(bom_rows), "parentCount": len({str(r["parent_product_code"]) for r in bom_rows})} if bom_rows else None,
        "partner_ledger": _summarize_partner_ledger(pl_rows) if pl_rows else None,
    }
    has_any_ext = any(v is not None for v in ext.values())

    if not rows:
        return OperationalSummary(
            "answered" if has_any_ext else "no_data", collected, stale,
            0, 0, 0, 0, 0, 0, None, [], **ext
        )

    report_days = len({r["report_date"] for r in rows if r["report_date"] is not None})
    report_count = sum(int(r["report_count"] or 0) for r in rows)
    process_count = len({str(r["process_name"]).strip() for r in rows if str(r["process_name"] or "").strip()})
    product_count = len({str(r["product_code"]).strip() for r in rows if str(r["product_code"] or "").strip()})
    nonzero_defect_rows = sum(1 for r in rows if Decimal(str(r["defect_qty"] or 0)) > 0)

    buckets: dict[str, tuple[Decimal, Decimal]] = {}
    for row in rows:
        unit = str(row["unit"] or "").strip() or "未知单位"
        good_sum, defect_sum = buckets.get(unit, (Decimal("0"), Decimal("0")))
        buckets[unit] = (
            good_sum + Decimal(str(row["good_qty"] or 0)),
            defect_sum + Decimal(str(row["defect_qty"] or 0)),
        )

    ordered = sorted(buckets.items(), key=lambda kv: kv[1][0], reverse=True)
    unit_totals = [
        {"unit": u, "goodQty": _fmt_dec(g), "defectQty": _fmt_dec(d)}
        for u, (g, d) in ordered[:4]
    ]

    defect_rate_pct: str | None = None
    if nonzero_defect_rows == 0 and any(g > 0 for _, (g, _) in ordered):
        defect_rate_pct = "0"
    elif len(ordered) == 1:
        _, (only_good, only_defect) = ordered[0]
        rate = snapshots.defect_rate(only_good, only_defect)
        if rate is not None:
            defect_rate_pct = _fmt_dec(rate.quantize(Decimal("0.0001")))

    return OperationalSummary(
        status="answered",
        collected_at=collected,
        stale=stale,
        report_days=report_days,
        report_count=report_count,
        process_count=process_count,
        product_count=product_count,
        row_count=len(rows),
        nonzero_defect_rows=nonzero_defect_rows,
        defect_rate_pct=defect_rate_pct,
        unit_totals=unit_totals,
        **ext,
    )
