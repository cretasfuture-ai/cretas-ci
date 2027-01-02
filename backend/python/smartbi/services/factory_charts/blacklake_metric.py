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
    "invoicing_detail",
    "process_task",
    "purchase_requirement",
    "outsource",
    "partner_price",
    "ar_document",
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
    "invoicing_detail": "all_stages",
    "process_task": "process",
    "purchase_requirement": "all_stages",
    "outsource": "all_stages",
    "partner_price": "all_stages",
    "ar_document": "all_stages",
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
    "invoicing_detail",
    "process_task",
    "purchase_requirement",
    "outsource",
    "partner_price",
    "ar_document",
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
    chart_config: dict | None = None


_CHART_PALETTE = ("#2563eb", "#059669", "#d97706", "#dc2626", "#475569", "#0891b2")


def _round_num(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01")))


def _make_bi_meta(
    *,
    metric: str,
    dimension: str,
    unit: str,
    period: str,
    source: str,
    summary_kpis: list[dict[str, str]] | None = None,
    drill_prompt_template: str | None = None,
    can_switch_types: list[str] | None = None,
    unit_options: list[dict] | None = None,
) -> dict:
    meta: dict = {
        "metric": metric,
        "dimension": dimension,
        "unit": unit,
        "period": period,
        "source": source,
    }
    if summary_kpis:
        meta["summaryKpis"] = summary_kpis[:4]
    if drill_prompt_template:
        meta["drillPromptTemplate"] = drill_prompt_template
    if can_switch_types:
        meta["canSwitchTypes"] = can_switch_types
    if unit_options and len(unit_options) >= 2:
        meta["unitOptions"] = unit_options
    return meta


def _bar_chart(
    title: str,
    categories: list[str],
    series_list: list[tuple[str, list[float], str | None]],
    *,
    y_name: str = "",
    stacked: bool = False,
    subtitle: str = "",
    show_avg: bool = False,
    show_max: bool = False,
    bi_meta: dict | None = None,
) -> dict | None:
    if len(categories) < 2 or not series_list:
        return None
    single = len(series_list) == 1
    show_zoom = len(categories) > 8
    series = []
    for idx, (name, values, color) in enumerate(series_list):
        item: dict = {
            "name": name,
            "type": "bar",
            "data": values,
            "barMaxWidth": 36,
            "itemStyle": {
                "color": color or _CHART_PALETTE[idx % len(_CHART_PALETTE)],
                "borderRadius": [0, 0, 0, 0] if stacked else [4, 4, 0, 0],
            },
            "label": {
                "show": (not stacked) and len(categories) <= 12,
                "position": "top",
                "fontSize": 11,
                "color": "#334155",
            },
        }
        if stacked:
            item["stack"] = "total"
        if single and len(values) >= 3:
            if show_avg:
                item["markLine"] = {
                    "silent": True,
                    "symbol": "none",
                    "lineStyle": {"type": "dashed", "color": "#d97706", "width": 1.5},
                    "label": {"formatter": "均值 {c}", "fontSize": 11, "color": "#b45309"},
                    "data": [{"type": "average", "name": "均值"}],
                }
            if show_max:
                item["markPoint"] = {
                    "symbolSize": 42,
                    "label": {"fontSize": 10},
                    "data": [{"type": "max", "name": "峰值"}],
                }
        series.append(item)
    bottom = 34 if len(categories) <= 5 else 48
    if len(series) > 1:
        bottom += 22
    if show_zoom:
        bottom += 24
    option: dict = {
        "color": list(_CHART_PALETTE),
        "title": {
            "text": title,
            "subtext": subtitle,
            "left": "left",
            "itemGap": 4,
            "textStyle": {"fontSize": 14, "fontWeight": 600, "color": "#0f172a"},
            "subtextStyle": {"fontSize": 11.5, "color": "#64748b"},
        },
        "tooltip": {
            "trigger": "axis",
            "confine": True,
            "backgroundColor": "rgba(15, 23, 42, 0.92)",
            "borderWidth": 0,
            "textStyle": {"color": "#f8fafc", "fontSize": 12},
            "axisPointer": {"type": "shadow", "shadowStyle": {"color": "rgba(37, 99, 235, 0.06)"}},
        },
        "grid": {"left": 14, "right": 20, "top": 58 if subtitle else 46, "bottom": bottom, "containLabel": True},
        "xAxis": {
            "type": "category",
            "data": categories,
            "axisTick": {"show": False},
            "axisLine": {"lineStyle": {"color": "#cbd5e1"}},
            "axisLabel": {"fontSize": 12, "color": "#475569", "interval": 0, "rotate": 0 if len(categories) <= 5 else 24},
        },
        "yAxis": {
            "type": "value",
            "name": y_name,
            "nameTextStyle": {"fontSize": 11, "color": "#64748b"},
            "axisLabel": {"fontSize": 12, "color": "#475569"},
            "splitLine": {"lineStyle": {"type": "dashed", "color": "#e2e8f0"}},
        },
        "series": series,
    }
    if len(series) > 1:
        option["legend"] = {"bottom": 26 if show_zoom else 2, "textStyle": {"fontSize": 12, "color": "#475569"}}
    if show_zoom:
        option["dataZoom"] = [
            {"type": "inside"},
            {"type": "slider", "height": 16, "bottom": 4},
        ]
    result: dict = {"type": "bar", "title": title, "option": option}
    if bi_meta:
        result["biMeta"] = bi_meta
    return result


def _pie_chart(
    title: str,
    items: list[tuple[str, float]],
    *,
    subtitle: str = "",
    bi_meta: dict | None = None,
) -> dict | None:
    positive = [(name, val) for name, val in items if val > 0]
    if len(positive) < 2:
        return None
    option = {
        "color": list(_CHART_PALETTE),
        "title": {
            "text": title,
            "subtext": subtitle,
            "left": "left",
            "itemGap": 4,
            "textStyle": {"fontSize": 14, "fontWeight": 600, "color": "#0f172a"},
            "subtextStyle": {"fontSize": 11.5, "color": "#64748b"},
        },
        "tooltip": {
            "trigger": "item",
            "confine": True,
            "backgroundColor": "rgba(15, 23, 42, 0.92)",
            "borderWidth": 0,
            "textStyle": {"color": "#f8fafc", "fontSize": 12},
            "formatter": "{b}: {c} ({d}%)",
        },
        "legend": {"bottom": 2, "textStyle": {"fontSize": 12, "color": "#475569"}},
        "series": [{
            "name": title,
            "type": "pie",
            "radius": ["44%", "68%"],
            "center": ["50%", "52%"],
            "itemStyle": {"borderRadius": 4, "borderColor": "#ffffff", "borderWidth": 2},
            "label": {"fontSize": 12, "color": "#334155", "formatter": "{b}\n{c} ({d}%)"},
            "data": [{"name": n, "value": v} for n, v in positive],
        }],
    }
    result: dict = {"type": "pie", "title": title, "option": option}
    if bi_meta:
        result["biMeta"] = bi_meta
    return result


def _process_good_chart(rows, title_prefix: str, *, period_label: str = "") -> dict | None:
    """Chart per-process good qty per unit with unitOptions switcher (never mixes units)."""
    unit_totals: dict[str, Decimal] = {}
    by_unit_proc: dict[str, dict[str, Decimal]] = {}
    for r in rows:
        u = str(r.get("unit") or "").strip() or "未知单位"
        p = str(r.get("process_name") or "").strip() or "未命名工序"
        q = Decimal(str(r.get("good_qty") or 0))
        if q <= 0:
            continue
        unit_totals[u] = unit_totals.get(u, Decimal("0")) + q
        bucket = by_unit_proc.setdefault(u, {})
        bucket[p] = bucket.get(p, Decimal("0")) + q
    if not unit_totals:
        return None
    dominant_unit = max(unit_totals.items(), key=lambda kv: kv[1])[0]
    unit_options = []
    for u, _tot in sorted(unit_totals.items(), key=lambda kv: kv[1], reverse=True):
        ranked_u = sorted(by_unit_proc[u].items(), key=lambda kv: kv[1], reverse=True)[:12]
        if len(ranked_u) >= 2:
            unit_options.append({
                "unit": u,
                "title": f"{title_prefix}（{u}）",
                "categories": [p for p, _ in ranked_u],
                "series": [{"name": f"良品量({u})", "data": [_round_num(q) for _, q in ranked_u], "color": _CHART_PALETTE[0]}],
            })
    ranked = sorted(by_unit_proc[dominant_unit].items(), key=lambda kv: kv[1], reverse=True)[:12]
    top_proc, top_val = ranked[0]
    kpis = [
        {"label": "主单位", "value": dominant_unit, "tone": "neutral"},
        {"label": "涉及工序", "value": f"{len(by_unit_proc[dominant_unit])} 道", "tone": "neutral"},
        {"label": "最高工序", "value": f"{top_proc} {_fmt_dec(top_val)} {dominant_unit}", "tone": "good"},
    ]
    if len(unit_options) >= 2:
        kpis.append({"label": "可切单位", "value": f"{len(unit_options)} 种", "tone": "neutral"})
    meta = _make_bi_meta(
        metric="good",
        dimension="工序",
        unit=dominant_unit,
        period=period_label,
        source="黑湖报工",
        summary_kpis=kpis,
        drill_prompt_template="查看「{name}」工序的详细产量、任务进度和人工成本",
        can_switch_types=["bar", "horizontalBar", "line", "pie"],
        unit_options=unit_options,
    )
    return _bar_chart(
        f"{title_prefix}（{dominant_unit}）",
        [p for p, _ in ranked],
        [(f"良品量({dominant_unit})", [_round_num(q) for _, q in ranked], _CHART_PALETTE[0])],
        y_name=dominant_unit,
        subtitle=f"{period_label} · 黑湖报工 · 单单位独立统计" if period_label else "黑湖报工 · 单单位独立统计",
        show_avg=True,
        show_max=True,
        bi_meta=meta,
    )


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
        return await _answer_extended(http_request, factory_id, query, scope,
                                      period["label"] if query.metric == "finished_receipt" else label, tr)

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
            receipt_ans = await _answer_finished_receipt(factory_id, query.start, query.end, period["label"], tr)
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
    chart_cfg = (
        _process_good_chart(rows, "各工序良品产量", period_label=label)
        if (query.metric == "good" and scope != "finished")
        else None
    )
    return MetricAnswer("answered", text + provenance, scope, _iso(collected), stale, chart_cfg)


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
        wh_stats: dict[str, list[int]] = {}
        for r in rows:
            wn = str(r["warehouse_name"] or r["warehouse_code"] or "未命名仓库").strip()
            slot = wh_stats.setdefault(wn, [0, 0])
            qty = Decimal(str(r["quantity"] or 0))
            if qty > 0:
                slot[0] += 1
            elif qty < 0:
                slot[1] += 1
        top_wh = sorted(wh_stats.items(), key=lambda kv: (kv[1][1], kv[1][0]), reverse=True)[:10]
        stock_meta = _make_bi_meta(
            metric="stock",
            dimension="仓库",
            unit="条",
            period=f"截至 {as_of}",
            source="黑湖分仓库存快照",
            summary_kpis=[
                {"label": "覆盖仓库", "value": f"{len(warehouses)} 个", "tone": "neutral"},
                {"label": "监控条目", "value": f"{len(rows)} 条", "tone": "neutral"},
                {"label": "正库存", "value": f"{pos} 条", "tone": "good"},
                {"label": "负库存异常", "value": f"{len(negs)} 条", "tone": "danger" if negs else "good"},
            ],
            drill_prompt_template="查看「{name}」仓库的库存余额与负库存明细",
            can_switch_types=["bar", "horizontalBar", "line"],
        )
        chart_cfg = _bar_chart(
            "各仓库库存条数分布",
            [w for w, _ in top_wh],
            [
                ("正库存条数", [float(v[0]) for _, v in top_wh], _CHART_PALETTE[1]),
                ("负库存异常", [float(v[1]) for _, v in top_wh], _CHART_PALETTE[3]),
            ],
            y_name="条数",
            stacked=True,
            subtitle=f"截至 {as_of} · 按负库存异常降序",
            bi_meta=stock_meta,
        )
        return MetricAnswer("answered", text, scope, collected, False, chart_cfg)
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
                f"进行中 {stats['inProgress']} 单，逾期未完 {stats['overdue']} 单，完工率 {rate}）。")
        audit_rows = await ops_store.load_work_order_audit(factory_id)
        if audit_rows:
            unret = [r for r in audit_rows if r.get("audit_type") == "unreturned_project"]
            stages = [r for r in audit_rows if r.get("audit_type") == "current_stage"]
            if stages:
                stage_counts: dict[str, int] = {}
                for r in stages:
                    sn = str(r.get("current_process_name") or "").strip() or "未知工序"
                    stage_counts[sn] = stage_counts.get(sn, 0) + 1
                st_txt = "、".join(f"{k} {v} 单" for k, v in sorted(stage_counts.items(), key=lambda kv: kv[1], reverse=True)[:5])
                text += f"当前在制工序节点：{st_txt}。"
            if unret:
                codes = "、".join(str(r["work_order_code"]) for r in unret[:3])
                text += f"异常核查：发现 {len(unret)} 张历史未返回工单（{codes}），建议核对是否归档或权限变更。"
        text += "来源：黑湖工单快照。"
        other_cnt = max(0, stats["total"] - stats["completed"] - stats["inProgress"])
        wo_meta = _make_bi_meta(
            metric="work_order",
            dimension="工单状态",
            unit="单",
            period=label,
            source="黑湖工单快照",
            summary_kpis=[
                {"label": "工单总数", "value": f"{stats['total']} 单", "tone": "neutral"},
                {"label": "已完工", "value": f"{stats['completed']} 单", "tone": "good"},
                {"label": "进行中", "value": f"{stats['inProgress']} 单", "tone": "neutral"},
                {"label": "逾期未完", "value": f"{stats['overdue']} 单", "tone": "warn" if stats["overdue"] > 0 else "good"},
            ],
            drill_prompt_template="查看状态为「{name}」的生产工单详情",
            can_switch_types=["pie", "bar", "horizontalBar"],
        )
        chart_cfg = _pie_chart(
            "生产工单状态分布（单）",
            [
                ("已完工", float(stats["completed"])),
                ("进行中", float(stats["inProgress"])),
                ("其他/待开始", float(other_cnt)),
            ],
            subtitle=f"{label} · 黑湖工单快照 · 完工率 {rate}",
            bi_meta=wo_meta,
        )
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "purchase_order":
        rows = await ops_store.load_purchase_orders(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无采购订单记录。来源：黑湖。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("vendor_name"), r.get("vendor_code"), r.get("order_code"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖采购订单中未找到包含「{kw}」的记录。来源：黑湖采购订单快照。", scope)
        stats = _summarize_purchase_orders(rows)
        has_fin = await _has_full_finance_access(http_request, factory_id)
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"{label}：黑湖采购订单{scope_txt}共 {stats['orderCount']} 单（已完成 {stats['completedCount']} 单，"
                f"待闭环 {stats['openCount']} 单）。来源：黑湖采购订单快照（不含敏感单价）。")
        by_vendor: dict[str, tuple[int, Decimal]] = {}
        for r in rows:
            vn = str(r.get("vendor_name") or r.get("vendor_code") or "未命名供应商").strip()
            cnt, amt = by_vendor.get(vn, (0, Decimal("0")))
            by_vendor[vn] = (cnt + 1, amt + Decimal(str(r.get("total_amount") or 0)))
        if has_fin and any(v[1] > 0 for v in by_vendor.values()):
            top_v = sorted(by_vendor.items(), key=lambda kv: kv[1][1], reverse=True)[:8]
            po_meta = _make_bi_meta(
                metric="purchase_order",
                dimension="供应商",
                unit="元",
                period=label,
                source="黑湖采购订单快照",
                summary_kpis=[
                    {"label": "采购单数", "value": f"{stats['orderCount']} 单", "tone": "neutral"},
                    {"label": "已完成", "value": f"{stats['completedCount']} 单", "tone": "good"},
                    {"label": "待闭环", "value": f"{stats['openCount']} 单", "tone": "warn" if stats["openCount"] > 0 else "good"},
                ],
                drill_prompt_template="查看供应商「{name}」的采购订单与应付情况",
                can_switch_types=["bar", "horizontalBar", "line", "pie"],
            )
            chart_cfg = _bar_chart("采购订单金额 Top 供应商", [v for v, _ in top_v],
                                   [("采购金额(元)", [_round_num(val[1]) for _, val in top_v], _CHART_PALETTE[0])],
                                   y_name="元", subtitle=f"{label} · 黑湖采购快照", show_avg=True, show_max=True, bi_meta=po_meta)
        else:
            top_v = sorted(by_vendor.items(), key=lambda kv: kv[1][0], reverse=True)[:8]
            po_meta = _make_bi_meta(
                metric="purchase_order",
                dimension="供应商",
                unit="单",
                period=label,
                source="黑湖采购订单快照",
                summary_kpis=[
                    {"label": "采购单数", "value": f"{stats['orderCount']} 单", "tone": "neutral"},
                    {"label": "已完成", "value": f"{stats['completedCount']} 单", "tone": "good"},
                    {"label": "待闭环", "value": f"{stats['openCount']} 单", "tone": "warn" if stats["openCount"] > 0 else "good"},
                ],
                drill_prompt_template="查看供应商「{name}」的采购订单进度",
                can_switch_types=["bar", "horizontalBar", "line", "pie"],
            )
            chart_cfg = _bar_chart("采购订单数 Top 供应商", [v for v, _ in top_v],
                                   [("订单数(单)", [float(val[0]) for _, val in top_v], _CHART_PALETTE[0])],
                                   y_name="单", subtitle=f"{label} · 黑湖采购快照", show_max=True, bi_meta=po_meta)
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "sale_order":
        rows = await ops_store.load_sale_orders(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无销售订单记录。来源：黑湖。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("customer_name"), r.get("customer_code"), r.get("order_no"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖销售订单中未找到包含「{kw}」的记录。来源：黑湖销售订单快照。", scope)
        stats = _summarize_sale_orders(rows)
        has_fin = await _has_full_finance_access(http_request, factory_id)
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"{label}：黑湖销售订单{scope_txt}共 {stats['orderCount']} 单（待闭环 {stats['openCount']} 单，"
                f"逾期 {stats['overdueCount']} 单）。来源：黑湖销售订单快照（不含敏感金额）。")
        by_cust: dict[str, tuple[int, Decimal]] = {}
        for r in rows:
            cn = str(r.get("customer_name") or r.get("customer_code") or "未命名客户").strip()
            cnt, amt = by_cust.get(cn, (0, Decimal("0")))
            by_cust[cn] = (cnt + 1, amt + Decimal(str(r.get("total_amount") or 0)))
        if has_fin and any(v[1] > 0 for v in by_cust.values()):
            top_c = sorted(by_cust.items(), key=lambda kv: kv[1][1], reverse=True)[:8]
            so_meta = _make_bi_meta(
                metric="sale_order",
                dimension="客户",
                unit="元",
                period=label,
                source="黑湖销售订单快照",
                summary_kpis=[
                    {"label": "销售单数", "value": f"{stats['orderCount']} 单", "tone": "neutral"},
                    {"label": "待闭环", "value": f"{stats['openCount']} 单", "tone": "warn" if stats["openCount"] > 0 else "good"},
                    {"label": "逾期", "value": f"{stats['overdueCount']} 单", "tone": "danger" if stats["overdueCount"] > 0 else "good"},
                ],
                drill_prompt_template="查看客户「{name}」的销售订单、待开票与应收情况",
                can_switch_types=["bar", "horizontalBar", "line", "pie"],
            )
            chart_cfg = _bar_chart("销售订单金额 Top 客户", [c for c, _ in top_c],
                                   [("销售金额(元)", [_round_num(val[1]) for _, val in top_c], _CHART_PALETTE[0])],
                                   y_name="元", subtitle=f"{label} · 黑湖销售快照", show_avg=True, show_max=True, bi_meta=so_meta)
        else:
            top_c = sorted(by_cust.items(), key=lambda kv: kv[1][0], reverse=True)[:8]
            so_meta = _make_bi_meta(
                metric="sale_order",
                dimension="客户",
                unit="单",
                period=label,
                source="黑湖销售订单快照",
                summary_kpis=[
                    {"label": "销售单数", "value": f"{stats['orderCount']} 单", "tone": "neutral"},
                    {"label": "待闭环", "value": f"{stats['openCount']} 单", "tone": "warn" if stats["openCount"] > 0 else "good"},
                    {"label": "逾期", "value": f"{stats['overdueCount']} 单", "tone": "danger" if stats["overdueCount"] > 0 else "good"},
                ],
                drill_prompt_template="查看客户「{name}」的销售订单履约进度",
                can_switch_types=["bar", "horizontalBar", "line", "pie"],
            )
            chart_cfg = _bar_chart("销售订单数 Top 客户", [c for c, _ in top_c],
                                   [("订单数(单)", [float(val[0]) for _, val in top_c], _CHART_PALETTE[0])],
                                   y_name="单", subtitle=f"{label} · 黑湖销售快照", show_max=True, bi_meta=so_meta)
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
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
        chart_cfg = None
        if cust:
            c_inv = sum((Decimal(str(r["pending_invoice_amount"])) for r in cust if r["pending_invoice_amount"] is not None), Decimal("0"))
            c_rec = sum((Decimal(str(r["pending_amount"])) for r in cust if r["pending_amount"] is not None), Decimal("0"))
            top_c = sorted(cust, key=lambda r: Decimal(str(r["pending_invoice_amount"] or r["pending_amount"] or 0)), reverse=True)[:8]
            top_c_txt = "、".join(
                f"{r['partner_name'] or r['partner_code']}（待开票 {_fmt_money(Decimal(str(r['pending_invoice_amount'] or 0)))} 元/待收 {_fmt_money(Decimal(str(r['pending_amount'] or 0)))} 元）"
                for r in top_c[:3]
            )
            parts.append(f"客户 {len(cust)} 家：待开票合计 {_fmt_money(c_inv)} 元，待收款合计 {_fmt_money(c_rec)} 元（前几位：{top_c_txt}）")
            chart_items = [r for r in top_c if Decimal(str(r["pending_invoice_amount"] or 0)) > 0 or Decimal(str(r["pending_amount"] or 0)) > 0]
            pl_meta = _make_bi_meta(
                metric="partner_ledger",
                dimension="客户",
                unit="元",
                period=f"截至 {as_of}",
                source="黑湖往来台账",
                summary_kpis=[
                    {"label": "往来客户", "value": f"{len(cust)} 家", "tone": "neutral"},
                    {"label": "待开票合计", "value": f"{_fmt_money(c_inv)} 元", "tone": "warn" if c_inv > 0 else "good"},
                    {"label": "待收款合计", "value": f"{_fmt_money(c_rec)} 元", "tone": "danger" if c_rec > 0 else "good"},
                ],
                drill_prompt_template="查看客户「{name}」的销售订单、待开票与应收情况",
                can_switch_types=["bar", "horizontalBar", "line"],
            )
            chart_cfg = _bar_chart(
                "客户待开票与待收款 Top",
                [str(r["partner_name"] or r["partner_code"]) for r in chart_items],
                [
                    ("待开票(元)", [_round_num(Decimal(str(r["pending_invoice_amount"] or 0))) for r in chart_items], _CHART_PALETTE[2]),
                    ("待收款(元)", [_round_num(Decimal(str(r["pending_amount"] or 0))) for r in chart_items], _CHART_PALETTE[3]),
                ],
                y_name="元",
                subtitle=f"截至 {as_of} · 黑湖往来台账",
                bi_meta=pl_meta,
            )
        if vend:
            v_pay = sum((Decimal(str(r["pending_amount"])) for r in vend if r["pending_amount"] is not None), Decimal("0"))
            top_v = sorted(vend, key=lambda r: Decimal(str(r["pending_amount"] or 0)), reverse=True)[:8]
            top_v_txt = "、".join(
                f"{r['partner_name'] or r['partner_code']}（待付 {_fmt_money(Decimal(str(r['pending_amount'] or 0)))} 元）"
                for r in top_v[:3]
            )
            parts.append(f"供应商 {len(vend)} 家：待付款合计 {_fmt_money(v_pay)} 元（前几位：{top_v_txt}）")
            if chart_cfg is None:
                v_items = [r for r in top_v if Decimal(str(r["pending_amount"] or 0)) > 0]
                pl_v_meta = _make_bi_meta(
                    metric="partner_ledger",
                    dimension="供应商",
                    unit="元",
                    period=f"截至 {as_of}",
                    source="黑湖往来台账",
                    summary_kpis=[
                        {"label": "往来供应商", "value": f"{len(vend)} 家", "tone": "neutral"},
                        {"label": "待付款合计", "value": f"{_fmt_money(v_pay)} 元", "tone": "danger" if v_pay > 0 else "good"},
                    ],
                    drill_prompt_template="查看供应商「{name}」的采购订单与应付情况",
                    can_switch_types=["bar", "horizontalBar", "line", "pie"],
                )
                chart_cfg = _bar_chart(
                    "供应商待付款 Top（元）",
                    [str(r["partner_name"] or r["partner_code"]) for r in v_items],
                    [("待付款(元)", [_round_num(Decimal(str(r["pending_amount"] or 0))) for r in v_items], _CHART_PALETTE[3])],
                    y_name="元",
                    subtitle=f"截至 {as_of} · 黑湖往来台账",
                    show_avg=True,
                    show_max=True,
                    bi_meta=pl_v_meta,
                )
        return MetricAnswer("answered", f"截至 {as_of}：黑湖往来台账——" + "；".join(parts) + "。来源：黑湖往来台账。", scope, None, False, chart_cfg)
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
        pc_meta = _make_bi_meta(
            metric="process_cost",
            dimension="工序",
            unit="元",
            period=label,
            source="黑湖工单工序成本",
            summary_kpis=[
                {"label": "覆盖工序", "value": f"{len(ranked)} 道", "tone": "neutral"},
                {"label": "人工成本合计", "value": f"{_fmt_money(total_amt)} 元", "tone": "neutral"},
                {"label": "最高工序", "value": f"{ranked[0][0]} {_fmt_money(ranked[0][1][0])} 元", "tone": "warn"},
            ],
            drill_prompt_template="查看「{name}」工序的详细产量、任务进度和人工成本",
            can_switch_types=["bar", "horizontalBar", "line", "pie"],
        )
        chart_cfg = _bar_chart(
            "各工序人工成本排行",
            [p for p, _ in ranked[:10]],
            [("人工成本(元)", [_round_num(v[0]) for _, v in ranked[:10]], _CHART_PALETTE[0])],
            y_name="元",
            subtitle=f"{label} · 不含制造费用",
            show_avg=True,
            show_max=True,
            bi_meta=pc_meta,
        )
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "invoicing_detail":
        has_fin = await _has_full_finance_access(http_request, factory_id)
        rows = await ops_store.load_invoicing_detail(factory_id, query.start, query.end)
        if not rows:
            # Graceful fallback to partner_ledger invoice summary when detail table is unmigrated/empty.
            if has_fin:
                return await _answer_extended(
                    http_request, factory_id,
                    MetricQuery("partner_ledger", query.start, query.end, scope, query.unit, kw or "customer"),
                    scope, label, tr,
                )
            return MetricAnswer("no_data", f"{label}，黑湖暂无开票流水明细记录。来源：黑湖开票流水。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("partner_name"), r.get("product_name"),
                                                   r.get("product_code"), r.get("order_no"), r.get("biz_type"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖开票流水中未找到包含「{kw}」的记录。来源：黑湖开票流水。", scope)
        by_type: dict[str, tuple[int, Decimal]] = {}
        pending_lines = 0
        for r in rows:
            bt = str(r.get("biz_type") or "其他").strip()
            cnt, amt = by_type.get(bt, (0, Decimal("0")))
            rest_qty = Decimal(str(r.get("rest_invoice_qty") or 0))
            if rest_qty > 0:
                pending_lines += 1
            by_type[bt] = (cnt + 1, amt + Decimal(str(r.get("rest_invoice_amount") or 0)))
        type_txt = "；".join(
            f"{bt} {cnt} 行" + (f"（待开票 {_fmt_money(amt)} 元）" if (has_fin and amt > 0) else "")
            for bt, (cnt, amt) in sorted(by_type.items(), key=lambda kv: kv[1][0], reverse=True)
        )
        scope_txt = f"（筛选：{kw}）" if kw else ""
        amt_note = "" if has_fin else "（开票金额需财务查看权限，仅展示行数）"
        text = (f"{label}：黑湖开票流水{scope_txt}共 {len(rows)} 行（其中仍有待开票数量 {pending_lines} 行）。"
                f"按业务类型：{type_txt}{amt_note}。来源：黑湖开票流水明细。")
        ranked_t = sorted(by_type.items(), key=lambda kv: (kv[1][1] if has_fin else Decimal(kv[1][0])), reverse=True)
        if has_fin and any(v[1] > 0 for _, v in ranked_t):
            inv_meta = _make_bi_meta(
                metric="invoicing_detail",
                dimension="业务类型",
                unit="元",
                period=label,
                source="黑湖开票流水明细",
                summary_kpis=[
                    {"label": "流水行数", "value": f"{len(rows)} 行", "tone": "neutral"},
                    {"label": "待开票行", "value": f"{pending_lines} 行", "tone": "warn" if pending_lines > 0 else "good"},
                    {"label": "业务类型", "value": f"{len(ranked_t)} 类", "tone": "neutral"},
                ],
                drill_prompt_template="查看业务类型「{name}」的开票流水与客户待开票明细",
                can_switch_types=["bar", "horizontalBar", "line", "pie"],
            )
            chart_cfg = _bar_chart(
                "各业务类型待开票金额（元）",
                [k for k, _ in ranked_t],
                [("待开票金额(元)", [_round_num(v[1]) for _, v in ranked_t], _CHART_PALETTE[2])],
                y_name="元",
                subtitle=f"{label} · 黑湖开票流水明细",
                show_max=True,
                bi_meta=inv_meta,
            )
        else:
            inv_meta = _make_bi_meta(
                metric="invoicing_detail",
                dimension="业务类型",
                unit="行",
                period=label,
                source="黑湖开票流水明细",
                summary_kpis=[
                    {"label": "流水行数", "value": f"{len(rows)} 行", "tone": "neutral"},
                    {"label": "待开票行", "value": f"{pending_lines} 行", "tone": "warn" if pending_lines > 0 else "good"},
                    {"label": "业务类型", "value": f"{len(ranked_t)} 类", "tone": "neutral"},
                ],
                drill_prompt_template="查看业务类型「{name}」的开票进度行数明细",
                can_switch_types=["bar", "horizontalBar", "line", "pie"],
            )
            chart_cfg = _bar_chart(
                "各业务类型开票流水行数（行）",
                [k for k, _ in ranked_t],
                [("行数", [float(v[0]) for _, v in ranked_t], _CHART_PALETTE[0])],
                y_name="行",
                subtitle=f"{label} · 黑湖开票流水（仅行数）",
                show_max=True,
                bi_meta=inv_meta,
            )
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "process_task":
        rows = await ops_store.load_process_tasks(factory_id, query.start, query.end)
        if not rows:
            return MetricAnswer("no_data", f"{label}，黑湖暂无工序任务明细记录。来源：黑湖工序任务。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("process_name"), r.get("product_name"),
                                                   r.get("product_code"), r.get("work_order_code"))]
            if not rows:
                return MetricAnswer("no_data", f"{label}，黑湖工序任务中未找到包含「{kw}」的记录。来源：黑湖工序任务。", scope)
        has_fin = await _has_full_finance_access(http_request, factory_id)
        done = sum(1 for r in rows if str(r.get("process_status")) == "completed")
        doing = sum(1 for r in rows if str(r.get("process_status")) == "in_progress")
        todo = sum(1 for r in rows if str(r.get("process_status")) == "not_started")
        active_by_proc: dict[str, int] = {}
        for r in rows:
            if str(r.get("process_status")) in ("in_progress", "not_started"):
                pn = str(r.get("process_name") or "未命名工序").strip()
                active_by_proc[pn] = active_by_proc.get(pn, 0) + 1
        top_active = sorted(active_by_proc.items(), key=lambda kv: kv[1], reverse=True)[:5]
        active_txt = "；在制/待做集中工序：" + "、".join(f"{k} {v} 项" for k, v in top_active) if top_active else ""
        sal_txt = ""
        if has_fin:
            sal_sum = sum((Decimal(str(r["output_salary"])) for r in rows if r.get("output_salary") is not None), Decimal("0"))
            if sal_sum > 0:
                sal_txt = f"；涉及计件/报工产值汇总 {_fmt_money(sal_sum)} 元"
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"{label}：黑湖工序任务{scope_txt}共 {len(rows)} 项（已完工 {done} 项、进行中 {doing} 项、"
                f"未开始 {todo} 项{active_txt}{sal_txt}）。来源：黑湖工序任务快照。")
        tk_meta = _make_bi_meta(
            metric="process_task",
            dimension="任务状态",
            unit="项",
            period=label,
            source="黑湖工序任务快照",
            summary_kpis=[
                {"label": "任务总数", "value": f"{len(rows)} 项", "tone": "neutral"},
                {"label": "已完工", "value": f"{done} 项", "tone": "good"},
                {"label": "进行中", "value": f"{doing} 项", "tone": "neutral"},
                {"label": "未开始", "value": f"{todo} 项", "tone": "warn" if todo > 0 else "good"},
            ],
            drill_prompt_template="查看状态为「{name}」的工序任务明细",
            can_switch_types=["pie", "bar", "horizontalBar"],
        )
        chart_cfg = _pie_chart(
            "工序任务状态分布（项）",
            [("已完工", float(done)), ("进行中", float(doing)), ("未开始", float(todo))],
            subtitle=f"{label} · 黑湖工序任务快照",
            bi_meta=tk_meta,
        )
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "purchase_requirement":
        rows = await ops_store.load_purchase_requirements(factory_id)
        if not rows:
            return MetricAnswer("no_data", "黑湖暂无采购需求与缺料快照。来源：黑湖采购需求。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("product_name"), r.get("product_code"),
                                                   r.get("vendor_name"), r.get("req_code"))]
            if not rows:
                return MetricAnswer("no_data", f"黑湖采购需求中未找到包含「{kw}」的记录。来源：黑湖采购需求。", scope)
        shortage = [r for r in rows if Decimal(str(r.get("lack_qty") or 0)) > 0]
        short_txt = ""
        if shortage:
            top_s = "；".join(
                f"{r['product_name'] or r['product_code']} 缺口 {_fmt_dec(Decimal(str(r['lack_qty'])))} {r['unit'] or ''}".strip()
                + (f"（计划到货 {r['arrival_plan_date']}）" if r.get("arrival_plan_date") else "")
                for r in shortage[:5]
            )
            short_txt = f"；待补缺料明细：{top_s}"
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = (f"黑湖采购需求{scope_txt}共 {len(rows)} 条，其中存在缺口（待补/待下单）{len(shortage)} 条"
                f"{short_txt}（不跨单位相加）。来源：黑湖采购需求快照。")
        chart_cfg = None
        if shortage:
            by_u: dict[str, list] = {}
            for r in shortage:
                u = str(r.get("unit") or "").strip() or "未知单位"
                by_u.setdefault(u, []).append(r)
            dom_u, items = max(by_u.items(), key=lambda kv: len(kv[1]))
            top_items = sorted(items, key=lambda r: Decimal(str(r.get("lack_qty") or 0)), reverse=True)[:8]
            unit_options = []
            for u, u_items in sorted(by_u.items(), key=lambda kv: len(kv[1]), reverse=True):
                if len(u_items) >= 2:
                    ti = sorted(u_items, key=lambda r: Decimal(str(r.get("lack_qty") or 0)), reverse=True)[:8]
                    unit_options.append({
                        "unit": u,
                        "title": f"采购需求缺口（{u}）",
                        "categories": [str(r.get("product_name") or r.get("product_code")) for r in ti],
                        "series": [
                            {"name": "需求量", "data": [_round_num(Decimal(str(r.get("req_qty") or 0))) for r in ti], "color": _CHART_PALETTE[0]},
                            {"name": "待补缺口", "data": [_round_num(Decimal(str(r.get("lack_qty") or 0))) for r in ti], "color": _CHART_PALETTE[3]},
                        ],
                    })
            pr_meta = _make_bi_meta(
                metric="purchase_requirement",
                dimension="物料",
                unit=dom_u,
                period="当前快照",
                source="黑湖采购需求快照",
                summary_kpis=[
                    {"label": "需求总数", "value": f"{len(rows)} 条", "tone": "neutral"},
                    {"label": "缺口条目", "value": f"{len(shortage)} 条", "tone": "danger" if shortage else "good"},
                    {"label": "主单位", "value": dom_u, "tone": "neutral"},
                ],
                drill_prompt_template="查看物料「{name}」的库存余额与采购订单进度",
                can_switch_types=["bar", "horizontalBar", "line"],
                unit_options=unit_options,
            )
            chart_cfg = _bar_chart(
                f"采购需求缺口（{dom_u}）",
                [str(r.get("product_name") or r.get("product_code")) for r in top_items],
                [
                    ("需求量", [_round_num(Decimal(str(r.get("req_qty") or 0))) for r in top_items], _CHART_PALETTE[0]),
                    ("待补缺口", [_round_num(Decimal(str(r.get("lack_qty") or 0))) for r in top_items], _CHART_PALETTE[3]),
                ],
                y_name=dom_u,
                subtitle="当前快照 · 黑湖采购需求 · 单单位统计",
                bi_meta=pr_meta,
            )
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "outsource":
        tasks = await ops_store.load_outsource_tasks(factory_id, query.start, query.end)
        moves = await ops_store.load_outsource_movements(factory_id, query.start, query.end)
        if not tasks and not moves:
            return MetricAnswer("no_data", f"{label}，黑湖暂无委外加工任务或收发退料记录。来源：黑湖委外管理。", scope)
        tasks = tasks or []
        moves = moves or []
        if kw:
            tasks = [r for r in tasks if _matches_kw(kw, r.get("vendor_name"), r.get("product_name"),
                                                     r.get("product_code"), r.get("process_name"), r.get("order_code"))]
            moves = [r for r in moves if _matches_kw(kw, r.get("vendor_name"), r.get("product_name"),
                                                     r.get("product_code"), r.get("process_name"), r.get("order_code"))]
            if not tasks and not moves:
                return MetricAnswer("no_data", f"{label}，黑湖委外记录中未找到包含「{kw}」的记录。来源：黑湖委外管理。", scope)
        has_fin = await _has_full_finance_access(http_request, factory_id)
        open_cnt = sum(1 for r in tasks if Decimal(str(r.get("pending_receive_qty") or 0)) > 0 or str(r.get("task_status")) != "20")
        deliver_cnt = sum(1 for r in moves if r.get("direction") == "deliver_return")
        recv_cnt = sum(1 for r in moves if r.get("direction") == "receive_return")
        parts = [f"委外任务 {len(tasks)} 项（未完全收齐/执行中 {open_cnt} 项）",
                 f"收发退料流水 {len(moves)} 条（发料/退料 {deliver_cnt} 条、收货/退回 {recv_cnt} 条）"]
        if tasks:
            sample = "；".join(
                f"{r.get('task_code')}（{r.get('vendor_name') or '未填委外商'}/{r.get('process_name')}）"
                f"计划 {_fmt_dec(Decimal(str(r.get('plan_qty') or 0)))}、已收良品 {_fmt_dec(Decimal(str(r.get('received_good_qty') or 0)))}"
                f"、待收 {_fmt_dec(Decimal(str(r.get('pending_receive_qty') or 0)))} {r.get('unit') or ''}".strip()
                for r in tasks[:4]
            )
            parts.append("明细：" + sample)
        if has_fin and tasks:
            tot_amt = sum((Decimal(str(r["total_amount"])) for r in tasks if r.get("total_amount") is not None), Decimal("0"))
            if tot_amt > 0:
                parts.append(f"加工金额合计 {_fmt_money(tot_amt)} 元")
        scope_txt = f"（筛选：{kw}）" if kw else ""
        text = f"{label}：黑湖委外加工{scope_txt}——" + "；".join(parts) + "（不跨单位相加）。来源：黑湖委外任务与流水。"
        chart_cfg = None
        if len(tasks) >= 2:
            by_u: dict[str, list] = {}
            for r in tasks:
                u = str(r.get("unit") or "").strip() or "未知单位"
                by_u.setdefault(u, []).append(r)
            dom_u, items = max(by_u.items(), key=lambda kv: len(kv[1]))
            if len(items) >= 2:
                os_meta = _make_bi_meta(
                    metric="outsource",
                    dimension="委外任务",
                    unit=dom_u,
                    period=label,
                    source="黑湖委外任务与流水",
                    summary_kpis=[
                        {"label": "委外任务", "value": f"{len(tasks)} 项", "tone": "neutral"},
                        {"label": "未完全收齐", "value": f"{open_cnt} 项", "tone": "warn" if open_cnt > 0 else "good"},
                        {"label": "收发流水", "value": f"{len(moves)} 条", "tone": "neutral"},
                    ],
                    drill_prompt_template="查看委外任务「{name}」的收发退料进度",
                    can_switch_types=["bar", "horizontalBar", "line"],
                )
                chart_cfg = _bar_chart(
                    f"委外任务执行对比（{dom_u}）",
                    [str(r.get("task_code")) for r in items[:8]],
                    [
                        ("计划量", [_round_num(Decimal(str(r.get("plan_qty") or 0))) for r in items[:8]], _CHART_PALETTE[0]),
                        ("已收良品", [_round_num(Decimal(str(r.get("received_good_qty") or 0))) for r in items[:8]], _CHART_PALETTE[1]),
                        ("待收量", [_round_num(Decimal(str(r.get("pending_receive_qty") or 0))) for r in items[:8]], _CHART_PALETTE[2]),
                    ],
                    y_name=dom_u,
                    subtitle=f"{label} · 黑湖委外快照 · 单单位统计",
                    bi_meta=os_meta,
                )
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "partner_price":
        if not await _has_full_finance_access(http_request, factory_id):
            return MetricAnswer("denied", "协议价格属于敏感商业数据，当前账号暂无价格查看权限。", scope, None, False, None)
        rows = await ops_store.load_partner_prices(factory_id)
        if not rows:
            return MetricAnswer("no_data", "黑湖暂无客户/供应商协议价格快照。来源：黑湖价格表。", scope)
        want_vendor = kw.casefold() in ("vendor", "supplier", "供应商", "采购价")
        want_customer = kw.casefold() in ("customer", "客户", "销售价")
        if want_vendor:
            filtered = [r for r in rows if r.get("partner_type") == "vendor"]
        elif want_customer:
            filtered = [r for r in rows if r.get("partner_type") == "customer"]
        elif kw:
            filtered = [r for r in rows if _matches_kw(kw, r.get("partner_name"), r.get("product_name"), r.get("product_code"))]
        else:
            filtered = list(rows)
        if not filtered:
            return MetricAnswer("no_data", f"黑湖协议价格中未找到包含「{kw}」的记录。来源：黑湖价格表。", scope)
        nonzero = [r for r in filtered if (Decimal(str(r.get("price") or 0)) > 0 or Decimal(str(r.get("last_price") or 0)) > 0)]
        display = (nonzero or filtered)[:6]
        items_txt = "；".join(
            f"{'客户' if r.get('partner_type') == 'customer' else '供应商'}{r.get('partner_name') or '未命名'}｜"
            f"{r.get('product_name') or r.get('product_code')}：协议价 {_fmt_money(Decimal(str(r.get('price') or 0)))} 元"
            + (f"（最近成交 {_fmt_money(Decimal(str(r.get('last_price'))))} 元）" if r.get("last_price") not in (None, "") and Decimal(str(r.get("last_price"))) > 0 else "")
            for r in display
        )
        text = (f"黑湖协议价格共命中 {len(filtered)} 条（非零有效价 {len(nonzero)} 条）。"
                f"示例：{items_txt}。来源：黑湖客户/供应商价格表。")
        return MetricAnswer("answered", text, scope, None, False, None)
    if query.metric == "ar_document":
        if not await _has_full_finance_access(http_request, factory_id):
            return MetricAnswer("denied", "收款单与应收单据属于财务敏感数据，当前账号暂无财务查看权限。", scope, None, False, None)
        rows = await ops_store.load_ar_documents(factory_id)
        if not rows:
            return MetricAnswer("no_data", "黑湖暂无收款单与应收单据快照。来源：黑湖应收收款单。", scope)
        if kw:
            rows = [r for r in rows if _matches_kw(kw, r.get("customer_name"), r.get("doc_no"), r.get("pay_mode"), r.get("type_desc"))]
            if not rows:
                return MetricAnswer("no_data", f"黑湖收款与应收单据中未找到包含「{kw}」的记录。来源：黑湖应收收款单。", scope)
        receipts = [r for r in rows if r.get("doc_type") == "receipt"]
        receivables = [r for r in rows if r.get("doc_type") == "receivable"]
        rec_sum = sum((Decimal(str(r["amount"])) for r in receipts if r.get("amount") is not None), Decimal("0"))
        overdue = [r for r in receivables if str(r.get("overdue_status")) == "overdue"]
        overdue_amt = sum((Decimal(str(r["pending_amount"])) for r in overdue if r.get("pending_amount") is not None), Decimal("0"))
        parts = [f"收款单 {len(receipts)} 张（实收合计 {_fmt_money(rec_sum)} 元）"]
        if receivables:
            parts.append(f"应收单 {len(receivables)} 张（逾期 {len(overdue)} 张，待收 {_fmt_money(overdue_amt)} 元）")
        if overdue:
            od_txt = "、".join(
                f"{r.get('customer_name') or r.get('doc_no')}（逾期 {int(r['overdue_days'] or 0)} 天/待收 {_fmt_money(Decimal(str(r.get('pending_amount') or 0)))} 元）"
                for r in overdue[:3]
            )
            parts.append("逾期重点：" + od_txt)
        text = "黑湖收款与应收单据——" + "；".join(parts) + "。来源：黑湖收款单与应收单据。"
        by_cust: dict[str, Decimal] = {}
        for r in receipts:
            cn = str(r.get("customer_name") or r.get("doc_no")).strip()
            by_cust[cn] = by_cust.get(cn, Decimal("0")) + Decimal(str(r.get("amount") or 0))
        top_c = sorted(by_cust.items(), key=lambda kv: kv[1], reverse=True)[:8]
        ar_meta = _make_bi_meta(
            metric="ar_document",
            dimension="客户",
            unit="元",
            period="当前快照",
            source="黑湖收款单与应收单据",
            summary_kpis=[
                {"label": "收款单", "value": f"{len(receipts)} 张", "tone": "neutral"},
                {"label": "实收合计", "value": f"{_fmt_money(rec_sum)} 元", "tone": "good"},
                {"label": "逾期应收", "value": f"{len(overdue)} 张", "tone": "danger" if overdue else "good"},
            ],
            drill_prompt_template="查看客户「{name}」的销售订单、收款与逾期应收明细",
            can_switch_types=["bar", "horizontalBar", "line", "pie"],
        )
        chart_cfg = _bar_chart(
            "已收款客户汇总（元）",
            [c for c, _ in top_c],
            [("实收金额(元)", [_round_num(v) for _, v in top_c], _CHART_PALETTE[1])],
            y_name="元",
            subtitle="当前快照 · 黑湖收款单与应收单据",
            show_avg=True,
            show_max=True,
            bi_meta=ar_meta,
        )
        return MetricAnswer("answered", text, scope, None, False, chart_cfg)
    if query.metric == "overview":
        s = await operational_summary(factory_id, query.start, query.end)
        if s.status != "answered":
            return MetricAnswer(s.status, f"{label}，黑湖暂无可汇总的经营数据。来源：黑湖。", scope, s.collected_at, s.stale)
        parts = []
        chart_cats: list[str] = []
        chart_vals: list[float] = []
        if s.unit_totals:
            ut = "、".join(f"{u['goodQty']} {u['unit']}" for u in s.unit_totals[:3])
            parts.append(f"报工 {s.report_days} 天共 {s.report_count} 次（按单位：{ut}）")
        if s.work_orders:
            wo = s.work_orders
            parts.append(f"工单 {wo['total']} 单（完工 {wo['completed']}、进行中 {wo['inProgress']}、逾期 {wo['overdue']}）")
            chart_cats.append("生产工单")
            chart_vals.append(float(wo["total"]))
        if s.finished_receipts:
            fr = s.finished_receipts
            ft = "、".join(f"{u['qty']} {u['unit']}" for u in fr["unitTotals"][:3])
            parts.append(f"成品入库 {fr['receiptCount']} 行（{ft}）")
        if s.inventory:
            inv = s.inventory
            parts.append(f"库存覆盖 {inv['warehouseCount']} 仓 {inv['totalRows']} 条（负库存异常 {inv['negativeRows']} 条）")
            chart_cats.append("负库存异常")
            chart_vals.append(float(inv["negativeRows"]))
        if s.sales_fulfillment:
            so = s.sales_fulfillment
            parts.append(f"销售 {so['orderCount']} 单（待闭环 {so['openCount']}、逾期 {so['overdueCount']}）")
            chart_cats.append("销售逾期")
            chart_vals.append(float(so["overdueCount"]))
        if s.procurement:
            po = s.procurement
            parts.append(f"采购 {po['orderCount']} 单（已完成 {po['completedCount']}、待闭环 {po['openCount']}）")
        if s.bom:
            parts.append(f"BOM {s.bom['parentCount']} 个父项/{s.bom['itemCount']} 行")
        if s.purchase_requirement_shortage_count:
            parts.append(f"采购缺料需求 {s.purchase_requirement_shortage_count} 条")
            chart_cats.append("缺料需求")
            chart_vals.append(float(s.purchase_requirement_shortage_count))
        if s.outsource_task_count:
            parts.append(f"委外任务 {s.outsource_task_count} 项（待收齐 {s.outsource_open_count or 0} 项）")
            chart_cats.append("委外任务")
            chart_vals.append(float(s.outsource_task_count))
        if s.unreturned_work_order_count:
            parts.append(f"历史未返回工单 {s.unreturned_work_order_count} 张")
            chart_cats.append("未返回工单")
            chart_vals.append(float(s.unreturned_work_order_count))
        text = f"{label}：黑湖经营总览——" + "；".join(parts) + "。来源：黑湖综合快照（敏感金额按权限独立查询，不跨单位相加）。"
        ov_meta = _make_bi_meta(
            metric="overview",
            dimension="核心指标",
            unit="项",
            period=label,
            source="黑湖综合快照",
            summary_kpis=[
                {"label": "工单总数", "value": f"{s.work_orders['total']} 单", "tone": "neutral"} if s.work_orders else {"label": "报工笔数", "value": f"{s.report_count} 笔", "tone": "neutral"},
                {"label": "负库存异常", "value": f"{s.inventory['negativeRows']} 条", "tone": "danger" if s.inventory["negativeRows"] > 0 else "good"} if s.inventory else {"label": "工序数", "value": f"{s.process_count} 道", "tone": "neutral"},
                {"label": "销售逾期", "value": f"{s.sales_fulfillment['overdueCount']} 单", "tone": "danger" if s.sales_fulfillment["overdueCount"] > 0 else "good"} if s.sales_fulfillment else {"label": "产品数", "value": f"{s.product_count} 种", "tone": "neutral"},
            ],
            drill_prompt_template="展开查看「{name}」的明细和异常原因",
            can_switch_types=["bar", "horizontalBar", "line"],
        )
        chart_cfg = _bar_chart("黑湖核心指标与待关注项概览", chart_cats,
                               [("数量", chart_vals, _CHART_PALETTE[0])],
                               y_name="计数", subtitle=f"{label} · 非金额指标总览", show_max=True, bi_meta=ov_meta)
        return MetricAnswer("answered", text, scope, s.collected_at, s.stale, chart_cfg)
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
    purchase_requirement_shortage_count: int | None = None
    outsource_task_count: int | None = None
    outsource_open_count: int | None = None
    unreturned_work_order_count: int | None = None
    overdue_receivable_count: int | None = None


async def operational_summary(factory_id: str, start: date, end: date) -> OperationalSummary:
    """Aggregate Blacklake daily production metrics + optional P2.2/P2.4 extended domains without mixing units."""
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
    pr_rows = await ops_store.load_purchase_requirements(factory_id)
    os_rows = await ops_store.load_outsource_tasks(factory_id, start, end)
    au_rows = await ops_store.load_work_order_audit(factory_id)
    ar_rows = await ops_store.load_ar_documents(factory_id)

    ext = {
        "work_orders": _summarize_work_orders(wo_rows) if wo_rows else None,
        "finished_receipts": _summarize_finished_receipts(fr_rows) if fr_rows else None,
        "inventory": _summarize_inventory(st_rows) if st_rows else None,
        "procurement": _summarize_purchase_orders(po_rows) if po_rows else None,
        "sales_fulfillment": _summarize_sale_orders(so_rows) if so_rows else None,
        "bom": {"itemCount": len(bom_rows), "parentCount": len({str(r["parent_product_code"]) for r in bom_rows})} if bom_rows else None,
        "partner_ledger": _summarize_partner_ledger(pl_rows) if pl_rows else None,
        "purchase_requirement_shortage_count": (
            sum(1 for r in pr_rows if Decimal(str(r.get("lack_qty") or 0)) > 0) if pr_rows else None
        ),
        "outsource_task_count": len(os_rows) if os_rows else None,
        "outsource_open_count": (
            sum(1 for r in os_rows if Decimal(str(r.get("pending_receive_qty") or 0)) > 0 or str(r.get("task_status")) != "20")
            if os_rows else None
        ),
        "unreturned_work_order_count": (
            sum(1 for r in au_rows if r.get("audit_type") == "unreturned_project") if au_rows else None
        ),
        "overdue_receivable_count": (
            sum(1 for r in ar_rows if r.get("doc_type") == "receivable" and str(r.get("overdue_status")) == "overdue")
            if ar_rows else None
        ),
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
