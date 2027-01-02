"""Authorized single-grain chart and drill queries. No fact joins or computed residuals."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256

from fastapi import HTTPException

from smartbi.api.factory_production_gold import _strip_cost_fields, external_cost_denial
from smartbi.gold.factory_production_etl import batch_yield_rate
from smartbi.services.external_production import (
    ExternalCost,
    has_configured_blacklake,
    load_external_cost,
    load_external_production,
)
from smartbi_compat._rbac_role import ANALYTICS_READ_ROLES
from smartbi_compat._rbac_strip import PRICE_VIEW_ROLES, strip_price_for_role

from . import cost_scope as process_secret
from .explorer_catalog import (
    COMPONENTS,
    COST,
    METRICS,
    NATIVE,
    OTHERS_KEY,
    PRICE,
    RATES,
    REPORT,
    label,
    options,
    presets,
    semantic_catalog,
    validate_spec,
)

MAX_CELLS = 100
COLORS = {
    "material_cost": "#5470c6",
    "labor_cost": "#2f9577",
    "equipment_cost": "#dc962f",
    "other_cost": "#9264c9",
}
DATE_KEYS = {NATIVE: "stat_date", REPORT: "report_date", COST: "cost_date"}


async def resolve_datasets(factory_id):
    return [REPORT, COST] if await has_configured_blacklake(factory_id) else [NATIVE]


async def _native(factory_id, start, end):
    from smartbi.config import get_pg_pool

    pool = await get_pg_pool()
    if pool is None:
        raise RuntimeError("SmartBI database unavailable")
    async with pool.acquire() as conn, conn.transaction(readonly=True):
        await conn.execute("SELECT set_config('app.factory_id', $1, true)", factory_id)
        return await conn.fetch(
            """
            SELECT batch_number, product_type_id, product_name, unit, stat_date,
                   planned_qty, actual_qty, good_qty, defect_qty,
                   material_cost, labor_cost, equipment_cost, other_cost, total_cost
              FROM fact_production_batch
             WHERE factory_id = $1 AND ($2::date IS NULL OR stat_date >= $2)
               AND ($3::date IS NULL OR stat_date <= $3)
             ORDER BY stat_date, batch_number, source_pk
        """,
            factory_id,
            start,
            end,
        )


def _date(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


def _product(row):
    code = row.get("product_type_id", row.get("product_code"))
    return "" if code is None else str(code)


def _unit(row):
    return (row.get("unit", row.get("output_unit")) or "").strip()


def _error(status, locale):
    return {"status": status, "message": label(status, locale)}


def _check_role(role, locale):
    if role not in ANALYTICS_READ_ROLES:
        raise HTTPException(403, label("forbidden", locale))


def _scope_note(scope, ids, locale):
    n = len(scope.excluded_product_ids(ids))
    note = process_secret.rollup_annotation(scope, n)
    if note:
        if scope.is_unavailable:
            note["reason"] = label("unavailable", locale)
        else:
            note["note"] = label("excluded", locale, n=n)
    return note


async def _read(factory_id, request, dataset, filters, role, locale, override=None):
    """Filter before aggregation, stripping denied amounts before even testing onlyCosted."""
    start, end = _date(filters.get("startDate")), _date(filters.get("endDate"))
    can_price = role in PRICE_VIEW_ROLES
    if dataset == COST:
        data = (
            ExternalCost({}, override, [])
            if override is not None
            else await load_external_cost(factory_id, start, end, configured_source=True)
        )
        if data and (data.work_orders or data.issues):
            if (await external_cost_denial(request, factory_id, role, data))[0]:
                return [], False, None
        elif not (await process_secret.resolve_cost_scope(request, factory_id, [])).is_full:
            # The shared helper skips empty snapshots. The dataset itself is gated here.
            return [], False, None
        source = data.work_orders if data else []
    elif override is not None:
        source = override
    elif dataset == REPORT:
        data = await load_external_production(factory_id, start, end, configured_source=True)
        source = data.rows if data else []
    else:
        source = await _native(factory_id, start, end)

    products = set(filters.get("productTypeIds", []))
    processes = set(filters.get("processNames", []))
    excluded_products = set(filters.get("excludeProductTypeIds", []))
    excluded_processes = set(filters.get("excludeProcessNames", []))
    unit = filters.get("unit")
    rows = []
    for record in source:
        row = dict(record)
        day = _date(row.get(DATE_KEYS[dataset]))
        if (
            (start and (not day or day < start))
            or (end and (not day or day > end))
            or (products and _product(row) not in products)
            or (processes and row.get("process_name") not in processes)
            or _product(row) in excluded_products
            or row.get("process_name") in excluded_processes
            or (unit is not None and _unit(row) != unit)
        ):
            continue
        rows.append(row)

    scope = note = None
    if dataset == NATIVE and can_price:
        ids = list(dict.fromkeys(row.get("product_type_id") for row in rows))
        scope = await process_secret.resolve_cost_scope(request, factory_id, ids)
        note = _scope_note(scope, ids, locale)
        can_price = not scope.is_unavailable
    for row in rows:
        row["_cost_visible"] = (
            can_price
            and not row.get("cost_unreliable")
            and (scope is None or scope.allows(row.get("product_type_id")))
        )
        if not row["_cost_visible"]:
            for key in PRICE:
                row.pop(key, None)
    if filters.get("onlyCosted"):
        rows = [row for row in rows if row.get("total_cost") is not None]
    return rows, can_price, note


def _units(rows):
    return sorted(Counter(map(_unit, rows)).items(), key=lambda pair: (-pair[1], pair[0]))


async def build_catalog_payload(factory_id, start_date, end_date, dataset_id, role, locale, request):
    _check_role(role, locale)
    start, end = _date(start_date), _date(end_date)
    if start and end and start > end:
        raise HTTPException(422, label("invalid", locale))
    available = await resolve_datasets(factory_id)
    if COST in available:
        if role not in PRICE_VIEW_ROLES or (
            dataset_id != COST and not (await process_secret.resolve_cost_scope(request, factory_id, [])).is_full
        ):
            available.remove(COST)
    dataset = dataset_id or available[0]
    if dataset not in available:
        raise HTTPException(
            403 if dataset == COST else 422, label("forbidden" if dataset == COST else "invalid", locale)
        )
    rows, price, note = await _read(factory_id, request, dataset, dict(startDate=start, endDate=end), role, locale)
    if dataset == COST and not price:
        raise HTTPException(403, label("forbidden", locale))
    catalog = semantic_catalog(dataset, price, locale)
    choices = presets(catalog, start, end)
    products, counts = {}, Counter()
    for row in rows:
        code = _product(row)
        if code:
            products[code] = row.get("product_name") or code
            counts[code] += 1
    ranked = sorted(products, key=lambda k: (-counts[k], products[k], k))[:500]
    return dict(
        **catalog,
        datasets=options(available, locale),
        costScope=note,
        units=[dict(unit=u, rowCount=n) for u, n in _units(rows)],
        products=[dict(code=k, name=products[k], rowCount=counts[k]) for k in ranked],
        processes=sorted({r["process_name"] for r in rows if r.get("process_name")}),
        presets=choices,
        defaultSpec=choices[0]["spec"],
    )


def _requires_price(spec):
    filters = spec.get("filters")
    y = spec.get("y")
    return (
        spec.get("dataset") == COST
        or spec.get("seriesBy") == "cost_component"
        or (isinstance(filters, dict) and filters.get("onlyCosted"))
        or (isinstance(y, list) and any(isinstance(m, dict) and m.get("metric") in PRICE for m in y))
    )


async def _prepare(factory_id, request, spec, role, locale, override):
    _check_role(role, locale)
    dataset = spec.get("dataset")
    price = role in PRICE_VIEW_ROLES
    wants_price = _requires_price(spec)
    if wants_price and not price:
        return None, None, None, _error("forbidden", locale)
    if not isinstance(dataset, str) or dataset not in METRICS:
        return None, None, None, _error("invalid", locale)
    catalog = semantic_catalog(dataset, price, locale)
    normalized, error = validate_spec(spec, catalog)
    if error or (override is None and dataset not in await resolve_datasets(factory_id)):
        return None, None, None, _error("invalid", locale)
    rows, allowed, note = await _read(factory_id, request, dataset, normalized["filters"], role, locale, override)
    if wants_price and not allowed:
        return None, None, None, dict(_error("forbidden", locale), costScope=note)
    if normalized["chartType"] == "auto":
        normalized["chartType"] = (
            "stacked_bar"
            if normalized["seriesBy"] == "cost_component"
            else "line"
            if normalized["x"]["dimension"] == "date"
            else "bar"
        )
    return normalized, rows, note, None


def _key(row, dimension, spec):
    if dimension == "product":
        return _product(row)
    if dimension == "process":
        return row.get("process_name") or ""
    if dimension == "unit":
        return _unit(row)
    if dimension == "none":
        return None
    day = _date(row.get(DATE_KEYS[spec["dataset"]]))
    if not day:
        return ""
    grain = "month" if dimension == "month" else spec["x"]["timeGrain"]
    if grain == "week":
        return (day - timedelta(days=day.weekday())).isoformat()
    if grain == "quarter":
        return f"{day.year}-Q{(day.month - 1) // 3 + 1}"
    return day.isoformat()[: {"day": 10, "month": 7, "year": 4}[grain]]


def _output(row):
    good, bad = row.get("good_qty"), row.get("defect_qty")
    return good + bad if good is not None and bad is not None else None


def _aggregate(rows, metric, dataset):
    if not rows:
        return None
    if metric in ("batch_count", "work_order_count"):
        return len(rows)
    if metric in RATES or metric == "unit_cost":
        numerator, denominator = {
            "weighted_yield_rate": ("good_qty", "actual_qty" if dataset == NATIVE else None),
            "defect_rate": ("defect_qty", None),
            "plan_achievement_rate": ("actual_qty", "planned_qty"),
            "unit_cost": ("total_cost", "output_qty" if dataset == COST else "actual_qty"),
        }[metric]
        total = qty = 0
        for row in rows:
            a = row.get(numerator)
            b = row.get(denominator) if denominator else _output(row)
            if a is not None and b is not None and b > 0:
                total += a
                qty += b
        if not qty:
            return None
        if metric == "weighted_yield_rate":
            return batch_yield_rate(total, qty)
        return round(float(total / qty) * (1 if metric == "unit_cost" else 100), 4)
    values = [_output(r) if metric == "total_output_qty" else r.get(metric) for r in rows]
    present = [v for v in values if v is not None]
    return float(sum(present)) if present else None


def _action(code, message, actions):
    return dict(status="needs_action", code=code, message=message, suggestedActions=actions)


def _mixed(spec, rows, locale):
    units = _units(rows)
    if not units or (len(units) == 1 and units[0][0]):
        return None
    actions = [
        dict(
            id="unit-" + sha256(u.encode()).hexdigest()[:12],
            label=label("only", locale, u=u or label("unknown", locale), n=n),
            patch={"filters": {"unit": u}},
        )
        for u, n in units[:6]
    ]
    if len(units) <= 6 and spec["chartType"] != "scatter":
        patch = {"seriesBy": "unit"}
        if spec["sort"]["by"] != "x":
            patch["sort"] = {"by": "x"}
        actions.append(dict(id="split-unit", label=label("split", locale), patch=patch))
    return _action("MIXED_UNITS", label("mixed", locale), actions)


def _too_many(spec, series_count, locale):
    n = max(1, min(8, MAX_CELLS // series_count))
    top_patch = {"topN": n}
    if spec["x"]["dimension"] != "date" and spec["seriesBy"] != "unit":
        top_patch["sort"] = {"by": "y", "order": "desc"}
    actions = [dict(id="top", label=label("top", locale, n=n), patch=top_patch)]
    if spec["chartType"] != "heatmap":
        patch = {"chartType": "heatmap"}
        if len(spec["y"]) > 1:
            patch.update(y=spec["y"][:1], sort={"by": "x"})
        actions.append(dict(id="heatmap", label=label("heatmap", locale), patch=patch))
    actions.append(dict(id="unsplit", label=label("none", locale), patch={"seriesBy": "none", "chartType": "bar"}))
    return _action("TOO_MANY_SERIES", label("many", locale), actions)


def _sorted_keys(buckets, rows, spec, locale):
    if _include_others(spec, len(buckets)) and OTHERS_KEY in buckets:
        # A real key and the synthetic bucket must never share a drill target.
        return None, _error("invalid", locale)
    sort = spec["sort"]
    desc = sort["order"] == "desc"
    keys = sorted(buckets, reverse=desc and sort["by"] == "x")
    if sort["by"] == "x":
        return keys, None
    metric = spec["y"][0]["metric"] if sort["by"] == "y" else sort["by"]
    # A quantity sort across split units would reintroduce a mixed-unit sum.
    if spec["seriesBy"] == "unit" and len(_units(rows)) > 1:
        metrics = semantic_catalog(spec["dataset"], True, locale)["metrics"]
        if any(m["id"] == metric and m["unitSensitive"] for m in metrics):
            return None, _error("invalid", locale)
    values = {k: _aggregate(buckets[k], metric, spec["dataset"]) for k in keys}
    ranked = sorted((k for k in keys if values[k] is not None), key=values.get, reverse=desc)
    return ranked + [k for k in keys if values[k] is None], None


def _include_others(spec, key_count):
    return (
        spec["includeOthers"]
        and spec["topN"] is not None
        and key_count > spec["topN"]
        and spec["x"]["dimension"] != "date"
        and spec["chartType"] not in ("scatter", "heatmap")
    )


def _chart(spec, rows, locale):
    dataset, split, chart = spec["dataset"], spec["seriesBy"], spec["chartType"]
    x = spec["x"]["dimension"]
    metrics = {m["id"]: m for m in semantic_catalog(dataset, True, locale)["metrics"]}
    selected = [y["metric"] for y in spec["y"]]
    if (
        any(metrics[m]["unitSensitive"] for m in selected)
        and "unit" not in (x, split)
        and spec["filters"]["unit"] is None
    ):
        warning = _mixed(spec, rows, locale)
        if warning:
            return warning

    buckets = defaultdict(list)
    cells = defaultdict(list)
    components = split == "cost_component"
    for row in rows:
        key = _key(row, x, spec)
        buckets[key].append(row)
        if not components:
            cells[key, _key(row, split, spec)].append(row)
    keys, error = _sorted_keys(buckets, rows, spec, locale)
    if error:
        return error
    top_n = spec["topN"]
    has_others = _include_others(spec, len(keys))
    if has_others:
        top_keys, tail_keys = keys[:top_n], keys[top_n:]
        tail = [row for k in tail_keys for row in buckets[k]]
        buckets[OTHERS_KEY] = tail
        if not components:
            for row in tail:
                cells[OTHERS_KEY, _key(row, split, spec)].append(row)
        keys = [*top_keys, OTHERS_KEY]
    else:
        keys = keys[:top_n]
    visible = set(keys)
    if components:
        series = [m for m in COMPONENTS if m in metrics]
    elif split == "none":
        series = [None]
    else:
        series = sorted({s for k, s in cells if k in visible})
    if split != "none" and (len(keys) * len(series) > MAX_CELLS or (chart == "line" and len(series) > 8)):
        return _too_many(spec, len(series), locale)

    names = {_product(r): r.get("product_name") or _product(r) for r in rows}

    def title(dim, key):
        if has_others and dim == x and key == OTHERS_KEY:
            return label("others", locale)
        if dim == "cost_component":
            return metrics[key]["label"]
        if not key:
            return label("unknown", locale)
        return names.get(key, key) if dim == "product" else key

    def value(k, s, metric):
        if components:
            return _aggregate(buckets[k], s, dataset)
        return _aggregate(cells.get((k, s)), metric, dataset)

    labels = [title(x, k) for k in keys]
    option = dict(
        grid=dict(containLabel=True, left=24, right=88, top=64, bottom=64),
        tooltip={"trigger": "item" if chart in ("scatter", "heatmap") else "axis", "renderMode": "richText"},
        xAxis=dict(type="category", data=labels),
        series=[],
    )
    if chart == "heatmap":
        points = []
        for j, s in enumerate(series):
            for i, k in enumerate(keys):
                v = value(k, s, selected[0])
                if v is not None:
                    points.append([i, j, v])
        option["yAxis"] = dict(type="category", data=[title(split, s) for s in series])
        option["series"].append(dict(type="heatmap", name=metrics[selected[0]]["label"], data=points))
        if points:
            amounts = [p[2] for p in points]
            option["visualMap"] = dict(
                min=min(amounts), max=max(amounts), orient="horizontal", left="center", bottom=0, calculable=True
            )
    elif chart == "scatter":
        for axis, m in zip(("xAxis", "yAxis"), selected):
            option[axis] = dict(type="value", name=metrics[m]["label"], nameLocation="middle", nameGap=42)
        for s in series:
            points = []
            for k, name in zip(keys, labels):
                values = [value(k, s, m) for m in selected]
                if None in values[:2]:
                    continue
                point = dict(name=name, value=values, xValue=k, seriesValue=s)
                if len(values) == 3 and values[2] is not None:
                    point["symbolSize"] = max(5, min(60, abs(values[2]) ** 0.5))
                points.append(point)
            option["series"].append(
                dict(
                    type="scatter",
                    name=title(split, s) if s is not None else metrics[selected[1]]["label"],
                    seriesValue=s,
                    data=points,
                )
            )
    else:
        mixed = any(m in RATES for m in selected) and any(m not in RATES for m in selected)
        axes = set()
        for s in series:
            for y in spec["y"]:
                m = y["metric"]
                axis = int(m in RATES) if mixed else int(y["axis"] == "right")
                axes.add(axis)
                kind = "line" if chart == "line" else "bar"
                if chart == "combo":
                    kind = (
                        y["seriesType"] if y["seriesType"] != "auto" else ("line" if axis or m in RATES else "bar")
                    )
                name = metrics[m]["label"]
                if s is not None:
                    name = title(split, s) + (" · " + name if len(selected) > 1 else "")
                item = dict(
                    name=name, type=kind, yAxisIndex=axis, seriesValue=s, data=[value(k, s, m) for k in keys]
                )
                if kind == "line":
                    item["connectNulls"] = False
                if chart == "stacked_bar" and split != "unit":
                    item["stack"] = m if split != "none" else str(axis)
                if components:
                    item["itemStyle"] = {"color": COLORS[s]}
                option["series"].append(item)
        option["yAxis"] = [
            dict(
                type="value",
                position="right" if a else "left",
                name="%" if (mixed and a) or all(m in RATES for m in selected) else "",
            )
            for a in range(max(axes, default=0) + 1)
        ]
    if len(option["series"]) > 1:
        option["legend"] = {"type": "scroll"}
    return dict(status="ok", resolvedSpec=spec, echartsOption=option, xKeys=keys, seriesKeys=series)


def _shift_period(start: date, end: date, mode: str) -> tuple[date, date]:
    if mode == "previous_period":
        span = (end - start).days + 1
        comp_end = start - timedelta(days=1)
        return comp_end - timedelta(days=span - 1), comp_end

    def prior_year(day):
        if day.month == 2 and day.day == 29:
            day = day.replace(day=28)
        return day.replace(year=day.year - 1)

    return prior_year(start), prior_year(end)


async def execute_explorer_query(
    factory_id, request, spec_dict, role, locale, *, rows_override=None, compare_rows_override=None
):
    spec, rows, note, error = await _prepare(factory_id, request, spec_dict, role, locale, rows_override)
    if error:
        return error
    result = dict(_chart(spec, rows, locale), costScope=note)
    mode, filters = spec["compareMode"], spec["filters"]
    if (
        result["status"] != "ok"
        or mode == "none"
        or spec["x"]["dimension"] != "date"
        or spec["seriesBy"] != "none"
        or spec["chartType"] not in ("line", "bar", "combo")
        or not filters["startDate"]
        or not filters["endDate"]
    ):
        return result

    dataset = spec["dataset"]
    try:
        comp_start, comp_end = _shift_period(_date(filters["startDate"]), _date(filters["endDate"]), mode)
    except (OverflowError, ValueError):
        return _error("invalid", locale)
    comp_filters = dict(filters, startDate=comp_start, endDate=comp_end)
    comp_rows, allowed, comp_note = await _read(
        factory_id, request, dataset, comp_filters, role, locale, compare_rows_override
    )
    if not allowed and _requires_price(spec):
        return dict(_error("forbidden", locale), costScope=comp_note)

    m = spec["y"][0]["metric"]
    metrics = {item["id"]: item for item in semantic_catalog(dataset, role in PRICE_VIEW_ROLES, locale)["metrics"]}
    if metrics[m]["unitSensitive"] and filters["unit"] is None:
        warning = _mixed(spec, rows + comp_rows, locale)
        if warning:
            return dict(warning, costScope=note)
    buckets = defaultdict(list)
    for row in comp_rows:
        buckets[_key(row, "date", spec)].append(row)
    keys = sorted(buckets)
    aligned = [
        _aggregate(buckets[keys[i]], m, dataset) if i < len(keys) else None
        for i in range(len(result["xKeys"]))
    ]
    period_label = label("prev_period" if mode == "previous_period" else "yoy_period", locale)
    option = result["echartsOption"]
    option["series"].append(
        dict(
            name=f"{metrics[m]['label']} ({period_label})",
            type="line",
            yAxisIndex=0,
            seriesValue=None,
            isComparison=True,
            lineStyle={"type": "dashed", "width": 2, "opacity": 0.78},
            itemStyle={"opacity": 0.78},
            connectNulls=False,
            data=aligned,
        )
    )
    option["legend"] = {"type": "scroll"}
    cur_total = _aggregate(rows, m, dataset)
    prev_total = _aggregate(comp_rows, m, dataset)
    delta_pct = None
    if cur_total is not None and prev_total is not None and prev_total != 0:
        delta_pct = round(((cur_total - prev_total) / prev_total) * 100, 2)
    result["comparison"] = dict(
        mode=mode,
        startDate=comp_start.isoformat(),
        endDate=comp_end.isoformat(),
        hasData=bool(comp_rows),
        currentTotal=cur_total,
        previousTotal=prev_total,
        deltaPct=delta_pct,
        currentBuckets=len(result["xKeys"]),
        previousBuckets=len(keys),
    )
    return result


def _camel(key):
    first, *rest = key.split("_")
    return first + "".join(part.title() for part in rest)


def _detail(row, dataset, fields, role):
    result = {_camel(field): row.get(field) for field in fields if field != "yield_rate"}
    if dataset == NATIVE:
        result["yieldRate"] = batch_yield_rate(row.get("good_qty"), row.get("actual_qty"))
    if role not in PRICE_VIEW_ROLES or not row["_cost_visible"]:
        strip_price_for_role(result, None)
        _strip_cost_fields(result)
        for field in PRICE:
            result.pop(_camel(field), None)
    if dataset == COST:
        result["costUnreliable"] = bool(row.get("cost_unreliable"))
        for field in PRICE:
            if field in fields:
                result.setdefault(_camel(field), None)
    return {
        key: float(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, date) else v
        for key, v in result.items()
    }


async def execute_explorer_drilldown(
    factory_id, request, spec_dict, x_value, series_value, role, locale, *, limit=100, rows_override=None
):
    spec, rows, note, error = await _prepare(factory_id, request, spec_dict, role, locale, rows_override)
    if error:
        return error
    dataset, split = spec["dataset"], spec["seriesBy"]
    if series_value is not None and (
        split == "none"
        or (split == "cost_component" and (series_value not in COMPONENTS or series_value not in METRICS[dataset]))
    ):
        return _error("invalid", locale)

    x = spec["x"]["dimension"]
    match_keys = {x_value}
    if x_value == OTHERS_KEY and spec["includeOthers"] and spec["topN"] is not None:
        buckets = defaultdict(list)
        for row in rows:
            buckets[_key(row, x, spec)].append(row)
        if _include_others(spec, len(buckets)):
            keys, error = _sorted_keys(buckets, rows, spec, locale)
            if error:
                return error
            match_keys = set(keys[spec["topN"] :])

    def matches(row):
        if _key(row, x, spec) not in match_keys:
            return False
        if series_value is None:
            return True
        if split == "cost_component":
            return row.get(series_value) is not None
        return _key(row, split, spec) == series_value

    matching = [r for r in rows if matches(r)]
    fields = {
        NATIVE: [
            "stat_date",
            "batch_number",
            "product_type_id",
            "product_name",
            "unit",
            "planned_qty",
            "actual_qty",
            "good_qty",
            "defect_qty",
            "yield_rate",
        ],
        REPORT: [
            "report_date",
            "product_code",
            "product_name",
            "process_name",
            "unit",
            "good_qty",
            "defect_qty",
            "report_count",
        ],
        COST: [
            "cost_date",
            "work_order_code",
            "product_code",
            "product_name",
            "output_unit",
            "output_qty",
            "cost_unreliable",
        ],
    }[dataset]
    if dataset == COST or (dataset == NATIVE and any(r["_cost_visible"] for r in matching)):
        fields.extend(m for m in PRICE if m in METRICS[dataset] and (dataset == COST or m != "unit_cost"))
    titles = {
        DATE_KEYS[dataset]: "date",
        "product_type_id": "product_code",
        "product_name": "product",
        "process_name": "process",
        "output_unit": "unit",
        "yield_rate": "weighted_yield_rate",
    }
    columns = [dict(key=_camel(k), label=label(titles.get(k, k), locale)) for k in fields]
    details = [_detail(r, dataset, fields, role) for r in matching[: max(0, min(limit, 100))]]
    return dict(
        status="ok",
        columns=columns,
        rows=details,
        totalCount=len(matching),
        truncated=len(matching) > len(details),
        costScope=note,
    )


def _fmt_explain_num(value: float | None, unit: str) -> str:
    if value is None:
        return "—"
    if unit == "¥":
        return f"¥{value:,.2f}"
    if unit == "%":
        return f"{value:.1f}%"
    num = f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{num} {unit}" if unit else num


def _driver_breakdown(matching, dim, metric, dataset, locale, can_price):
    if dim == "cost_component":
        if dataset not in (NATIVE, COST) or not can_price or metric != "total_cost":
            return None
        items = []
        total = 0.0
        for comp in COMPONENTS:
            if comp not in METRICS[dataset]:
                continue
            val = _aggregate(matching, comp, dataset)
            if val is not None and val > 0:
                total += float(val)
                items.append({"key": comp, "label": label(comp, locale), "value": round(float(val), 2)})
        if not items:
            return None
        items.sort(key=lambda x: -x["value"])
        for it in items:
            it["sharePct"] = round((it["value"] / total) * 100, 1) if total > 0 else 0.0
        return {
            "dimension": "cost_component",
            "label": label("cost_component", locale),
            "filterable": False,
            "items": items[:5],
        }

    groups = defaultdict(list)
    names = {}
    for r in matching:
        if dim == "product":
            k = _product(r)
            names[k] = r.get("product_name") or k
        elif dim == "process":
            if dataset != REPORT:
                return None
            k = (r.get("process_name") or "").strip()
            names[k] = k or label("unknown", locale)
        elif dim == "date":
            day = _date(r.get(DATE_KEYS[dataset]))
            k = day.isoformat() if day else ""
            names[k] = k or label("unknown", locale)
        else:
            return None
        if k:
            groups[k].append(r)

    if not groups:
        return None

    is_rate = metric in RATES or metric == "unit_cost"
    scored = []
    for k, grp in groups.items():
        val = _aggregate(grp, metric, dataset)
        if val is not None:
            scored.append({"key": k, "label": names.get(k, k), "value": round(float(val), 2)})
    if not scored:
        return None
    scored.sort(key=lambda x: (-x["value"], x["label"]))
    total = sum(max(0.0, it["value"]) for it in scored)
    for it in scored:
        it["sharePct"] = None if is_rate else (round((max(0.0, it["value"]) / total) * 100, 1) if total > 0 else 0.0)
    return {
        "dimension": dim,
        "label": label(dim, locale),
        "filterable": dim in ("product", "process"),
        "items": scored[:5],
    }


def _explain_headline(locale, x_value, metric_label, unit, bucket_val, ratio, share_pct, top_group, row_count):
    val_txt = _fmt_explain_num(bucket_val, unit)
    top_item = top_group["items"][0] if top_group and top_group.get("items") else None
    if locale == "en-US":
        parts = [f"{x_value}: {metric_label} {val_txt}"]
        meta = [
            f"{ratio:.1f}× avg" if ratio is not None else "",
            f"{share_pct:.1f}% of total" if share_pct is not None else "",
        ]
        meta_txt = ", ".join(m for m in meta if m)
        if meta_txt:
            parts.append(f"({meta_txt})")
        text = " ".join(parts)
        if top_item:
            drv = f"{top_item['sharePct']:.1f}%" if top_item.get("sharePct") is not None else _fmt_explain_num(top_item["value"], unit)
            text += f", led by {top_item['label']} ({drv})"
        return f"{text} · {row_count} records."
    if locale == "it-IT":
        parts = [f"{x_value}: {metric_label} {val_txt}"]
        meta = [
            f"{ratio:.1f}× media" if ratio is not None else "",
            f"{share_pct:.1f}% del totale" if share_pct is not None else "",
        ]
        meta_txt = ", ".join(m for m in meta if m)
        if meta_txt:
            parts.append(f"({meta_txt})")
        text = " ".join(parts)
        if top_item:
            drv = f"{top_item['sharePct']:.1f}%" if top_item.get("sharePct") is not None else _fmt_explain_num(top_item["value"], unit)
            text += f", guidato da {top_item['label']} ({drv})"
        return f"{text} · {row_count} record."
    meta = [
        f"为均值 {ratio:.1f} 倍" if ratio is not None else "",
        f"占总量 {share_pct:.1f}%" if share_pct is not None else "",
    ]
    meta_txt = "，".join(m for m in meta if m)
    text = f"「{x_value}」{metric_label} {val_txt}" + (f"（{meta_txt}）" if meta_txt else "")
    if top_item:
        drv = f"贡献 {top_item['sharePct']:.1f}%" if top_item.get("sharePct") is not None else f"{_fmt_explain_num(top_item['value'], unit)}"
        text += f"，主要由「{top_item['label']}」{drv}"
    return f"{text}（共 {row_count} 条记录）。"


async def execute_explorer_explain(
    factory_id, request, spec_dict, x_value, series_value, role, locale, *, rows_override=None
):
    """Deterministic orthogonal root-cause breakdown for one clicked chart bucket."""
    spec, rows, note, error = await _prepare(factory_id, request, spec_dict, role, locale, rows_override)
    if error:
        return error
    dataset, split = spec["dataset"], spec["seriesBy"]
    if series_value is not None and (
        split == "none"
        or (split == "cost_component" and (series_value not in COMPONENTS or series_value not in METRICS[dataset]))
    ):
        return _error("invalid", locale)

    x_dim = spec["x"]["dimension"]
    match_keys = {x_value}
    if x_value == OTHERS_KEY and spec["includeOthers"] and spec["topN"] is not None:
        all_buckets = defaultdict(list)
        for r in rows:
            all_buckets[_key(r, x_dim, spec)].append(r)
        if _include_others(spec, len(all_buckets)):
            keys, err = _sorted_keys(all_buckets, rows, spec, locale)
            if err:
                return err
            match_keys = set(keys[spec["topN"] :])

    def matches(row):
        if _key(row, x_dim, spec) not in match_keys:
            return False
        if series_value is None:
            return True
        if split == "cost_component":
            return row.get(series_value) is not None
        return _key(row, split, spec) == series_value

    matching = [r for r in rows if matches(r)]
    metric = spec["y"][0]["metric"]
    can_price = role in PRICE_VIEW_ROLES
    metric_meta = next(
        (item for item in semantic_catalog(dataset, can_price, locale)["metrics"] if item["id"] == metric),
        {"id": metric, "label": metric, "unit": "", "unitSensitive": False},
    )
    unit = metric_meta["unit"] or (spec["filters"].get("unit") if metric_meta.get("unitSensitive") else "") or ""
    is_rate = metric in RATES or metric == "unit_cost"
    bucket_val = _aggregate(matching, metric, dataset)

    dim_buckets = defaultdict(list)
    for r in rows:
        k = _key(r, x_dim, spec)
        if k != OTHERS_KEY:
            dim_buckets[k].append(r)
    dim_vals = [v for v in (_aggregate(grp, metric, dataset) for grp in dim_buckets.values()) if v is not None]
    overall_avg = round(float(sum(dim_vals) / len(dim_vals)), 2) if dim_vals else None
    ratio_to_avg = (
        round(float(bucket_val) / overall_avg, 2)
        if bucket_val is not None and overall_avg is not None and overall_avg > 0
        else None
    )
    all_total = _aggregate(rows, metric, dataset) if not is_rate else None
    share_of_total = (
        round((float(bucket_val) / float(all_total)) * 100, 1)
        if not is_rate and bucket_val is not None and all_total is not None and all_total > 0
        else None
    )

    if x_dim == "date":
        ortho_dims = ["product", "process" if dataset == REPORT else "cost_component"]
    elif x_dim == "product":
        ortho_dims = ["date", "process" if dataset == REPORT else "cost_component"]
    else:
        ortho_dims = ["product", "date"]

    drivers = []
    for d in ortho_dims:
        grp = _driver_breakdown(matching, d, metric, dataset, locale, can_price)
        if grp:
            drivers.append(grp)

    headline = _explain_headline(
        locale,
        label("others", locale) if x_value == OTHERS_KEY else x_value,
        metric_meta["label"],
        unit,
        float(bucket_val) if bucket_val is not None else None,
        ratio_to_avg,
        share_of_total,
        drivers[0] if drivers else None,
        len(matching),
    )
    return {
        "status": "ok",
        "xValue": x_value,
        "metric": metric,
        "metricLabel": metric_meta["label"],
        "unit": unit,
        "bucketValue": round(float(bucket_val), 2) if bucket_val is not None else None,
        "overallAverage": overall_avg,
        "ratioToAverage": ratio_to_avg,
        "shareOfTotalPct": share_of_total,
        "rowCount": len(matching),
        "headline": headline,
        "drivers": drivers,
        "costScope": note,
    }
