"""The allow-list shared by the chart editor, LLM and fact reader."""
from __future__ import annotations

from copy import deepcopy
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError, field_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class X(Model):
    dimension: str
    timeGrain: str = "day"


class Y(Model):
    metric: str
    axis: Literal["auto", "left", "right"] = "auto"
    seriesType: Literal["auto", "bar", "line"] = "auto"


class Filters(Model):
    startDate: date | None = None
    endDate: date | None = None
    productTypeIds: list[str] = Field(default_factory=list)
    processNames: list[str] = Field(default_factory=list)
    excludeProductTypeIds: list[str] = Field(default_factory=list)
    excludeProcessNames: list[str] = Field(default_factory=list)
    unit: str | None = None
    onlyCosted: StrictBool = False

    @field_validator("startDate", "endDate", mode="before")
    @classmethod
    def iso_date(cls, value):
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("ISO calendar date required")
        return value


class Sort(Model):
    by: str = "x"
    order: Literal["asc", "desc"] = "asc"


class FactoryChartSpec(Model):
    version: StrictInt = 1
    dataset: str
    x: X
    y: list[Y] = Field(min_length=1, max_length=3)
    seriesBy: str = "none"
    chartType: str = "auto"
    filters: Filters = Field(default_factory=Filters)
    sort: Sort = Field(default_factory=Sort)
    topN: StrictInt | None = Field(default=None, ge=1)
    includeOthers: StrictBool = False
    compareMode: Literal["none", "previous_period", "yoy"] = "none"


NATIVE, REPORT, COST = "native_production", "external_production", "external_cost"
OTHERS_KEY = "__others__"
COMPONENTS = ("material_cost", "labor_cost", "equipment_cost", "other_cost")
PRICE = ("total_cost", *COMPONENTS, "unit_cost")
RATES = ("weighted_yield_rate", "defect_rate", "plan_achievement_rate")
METRICS = {
    NATIVE: (
        "actual_qty",
        "good_qty",
        "planned_qty",
        "batch_count",
        "weighted_yield_rate",
        "plan_achievement_rate",
        *PRICE,
    ),
    REPORT: ("good_qty", "defect_qty", "total_output_qty", "report_count", "weighted_yield_rate", "defect_rate"),
    COST: (
        "output_qty",
        "work_order_count",
        "total_cost",
        "material_cost",
        "labor_cost",
        "other_cost",
        "unit_cost",
    ),
}
CHARTS = ("auto", "bar", "stacked_bar", "line", "combo", "scatter", "heatmap")
GRAINS = ("day", "week", "month", "quarter", "year")

# Chinese, English, Italian. IDs remain language-independent, including drill keys.
TEXT = {
    NATIVE: ("生产批次", "Production batches", "Lotti di produzione"),
    REPORT: ("黑湖报工", "Blacklake reports", "Rapporti Blacklake"),
    COST: ("黑湖工单成本", "Blacklake order costs", "Costi degli ordini Blacklake"),
    "date": ("日期", "Date", "Data"),
    "product": ("产品", "Product", "Prodotto"),
    "process": ("工序", "Process", "Fase"),
    "unit": ("单位", "Unit", "Unità"),
    "none": ("不拆分", "No split", "Nessuna suddivisione"),
    "others": ("其他", "Others", "Altri"),
    "prev_period": ("上一周期", "Prior period", "Periodo prec."),
    "yoy_period": ("去年同期", "Prior year", "Anno prec."),
    "cost_component": ("成本构成", "Cost component", "Voce di costo"),
    "day": ("日", "Day", "Giorno"),
    "week": ("周", "Week", "Settimana"),
    "month": ("月", "Month", "Mese"),
    "quarter": ("季度", "Quarter", "Trimestre"),
    "year": ("年", "Year", "Anno"),
    "auto": ("自动", "Auto", "Automatico"),
    "bar": ("柱状图", "Bar", "Barre"),
    "stacked_bar": ("堆叠柱状图", "Stacked bars", "Barre impilate"),
    "line": ("折线图", "Line", "Linee"),
    "combo": ("组合图", "Combo", "Combinato"),
    "scatter": ("散点图", "Scatter", "Dispersione"),
    "heatmap": ("热力图", "Heatmap", "Mappa di calore"),
    "actual_qty": ("实际产量", "Actual output", "Produzione effettiva"),
    "planned_qty": ("计划产量", "Planned output", "Produzione prevista"),
    "output_qty": ("工单产量", "Order output", "Produzione per ordine"),
    "good_qty": ("良品数", "Good quantity", "Quantità conforme"),
    "defect_qty": ("不良数", "Defect quantity", "Quantità difettosa"),
    "total_output_qty": ("报工总量", "Reported output", "Totale dichiarato"),
    "batch_count": ("批次数", "Batches", "Lotti"),
    "work_order_count": ("工单数", "Work orders", "Ordini di lavoro"),
    "report_count": ("报工次数", "Reports", "Rapporti"),
    "weighted_yield_rate": ("良率（良品/实际产量）", "Yield (good/actual)", "Resa (conforme/effettiva)"),
    "qualified": ("良率（良品÷（良品＋不良品））", "Yield (good/(good + defects))", "Resa (conformi/(conformi + difetti))"),
    "defect_rate": ("不良率", "Defect rate", "Tasso di difettosità"),
    "plan_achievement_rate": ("计划达成率", "Plan attainment", "Realizzazione del piano"),
    "total_cost": ("总成本", "Total cost", "Costo totale"),
    "material_cost": ("材料成本", "Material cost", "Costo materiali"),
    "labor_cost": ("人工成本", "Labor cost", "Costo manodopera"),
    "equipment_cost": ("设备成本", "Equipment cost", "Costo attrezzature"),
    "other_cost": ("其他成本", "Other costs", "Altri costi"),
    "unit_cost": ("单位成本", "Unit cost", "Costo unitario"),
    "unknown": ("未填写", "Unspecified", "Non specificato"),
    "invalid": (
        "图表配置无效，请检查数据集、指标与筛选条件。",
        "Check the dataset, metrics and filters.",
        "Verifica dati, metriche e filtri.",
    ),
    "forbidden": ("无权查看所选数据。", "Access to the selected data is denied.", "Accesso ai dati selezionati negato."),
    "mixed": (
        "计量单位不统一，请选择或按单位拆分。",
        "Select one unit or split by unit.",
        "Scegli una sola unità o suddividi per unità.",
    ),
    "only": ("仅看 {u}（{n} 行）", "Only {u} ({n} rows)", "Solo {u} ({n} righe)"),
    "split": ("按单位拆分", "Split by unit", "Suddividi per unità"),
    "many": (
        "系列或单元格过多，请缩小范围。",
        "Too many series or cells. Narrow the selection.",
        "Troppe serie o celle. Restringi la selezione.",
    ),
    "top": ("仅显示前 {n} 项", "Show top {n}", "Mostra i primi {n}"),
    "ai": (
        "未能生成有效的图表修改，请重试。",
        "No valid chart edit was generated. Please retry.",
        "Modifica del grafico non valida. Riprova.",
    ),
    "read": (
        "读取数据失败，请缩小日期范围或重试。",
        "Cannot read data. Shorten the date range or retry.",
        "Lettura non riuscita. Riduci il periodo o riprova.",
    ),
    "excluded": ("不含 {n} 个保密产品", "Excludes {n} protected products", "Esclusi {n} prodotti protetti"),
    "unavailable": (
        "无法确认成本权限，成本已隐藏。",
        "Cost access unverified. Costs hidden.",
        "Accesso ai costi non verificato. Costi nascosti.",
    ),
    "batch_number": ("批次号", "Batch number", "Numero lotto"),
    "work_order_code": ("工单号", "Work order", "Ordine di lavoro"),
    "product_code": ("产品编码", "Product code", "Codice prodotto"),
    "cost_unreliable": ("成本不可靠", "Unreliable cost", "Costo inattendibile"),
}


def local(words, locale):
    return words[{"en-US": 1, "it-IT": 2}.get(locale, 0)]


def label(key, locale, **kwargs):
    return local(TEXT[key], locale).format(**kwargs)


def options(ids, locale):
    return [{"id": key, "label": label(key, locale)} for key in ids]


# label, chart, X, split, measures
PRESETS = {
    NATIVE: [
        (
            ("产量×良率双轴", "Output and yield", "Produzione e resa"),
            "combo",
            "date",
            "none",
            ["actual_qty", "weighted_yield_rate"],
        ),
        (
            ("产品四要素成本堆叠", "Four costs by product", "Quattro costi per prodotto"),
            "stacked_bar",
            "product",
            "cost_component",
            ["total_cost"],
        ),
        (
            ("产品×月产量热力图", "Monthly output by product", "Produzione mensile per prodotto"),
            "heatmap",
            "product",
            "month",
            ["actual_qty"],
        ),
        (
            ("产量×良率四象限", "Output vs yield", "Produzione e resa per prodotto"),
            "scatter",
            "product",
            "none",
            ["actual_qty", "weighted_yield_rate"],
        ),
    ],
    REPORT: [
        (
            ("每日良品×良率双轴", "Daily good output and yield", "Conformi e resa giornaliera"),
            "combo",
            "date",
            "none",
            ["good_qty", "weighted_yield_rate"],
        ),
        (
            ("按工序良品与不良率", "Good output and defect rate by process", "Conformi e difettosità per fase"),
            "combo",
            "process",
            "none",
            ["good_qty", "defect_rate"],
        ),
        (
            ("产品×月良品热力图", "Monthly good output by product", "Conformi mensili per prodotto"),
            "heatmap",
            "product",
            "month",
            ["good_qty"],
        ),
        (
            ("良品×良率四象限", "Good output vs yield", "Conformi e resa"),
            "scatter",
            "product",
            "none",
            ["good_qty", "weighted_yield_rate"],
        ),
    ],
    COST: [
        (
            ("产品成本构成堆叠", "Costs by product", "Costi per prodotto"),
            "stacked_bar",
            "product",
            "cost_component",
            ["total_cost"],
        ),
        (("每日总成本趋势", "Daily total cost", "Costo totale giornaliero"), "line", "date", "none", ["total_cost"]),
        (
            ("产品单价对比", "Unit cost by product", "Costo unitario per prodotto"),
            "bar",
            "product",
            "none",
            ["unit_cost"],
        ),
        (
            ("产量×单价四象限", "Output vs unit cost", "Produzione e costo unitario"),
            "scatter",
            "product",
            "none",
            ["output_qty", "unit_cost"],
        ),
    ],
}


def semantic_catalog(dataset, can_view_price, locale):
    dims = ["date", "product", "unit"]
    series = ["none", "product", "month", "unit"]
    if dataset == REPORT:
        dims.insert(2, "process")
        series.insert(2, "process")
    elif can_view_price:
        series.insert(3, "cost_component")
    metrics = []
    for key in METRICS[dataset]:
        if key in PRICE and not can_view_price:
            continue
        title = "qualified" if dataset == REPORT and key == "weighted_yield_rate" else key
        metrics.append(
            dict(
                id=key,
                label=label(title, locale),
                requiresPrice=key in PRICE,
                unitSensitive=key.endswith("_qty") or key in RATES or key == "unit_cost",
                unit="%" if key in RATES else "¥" if key in PRICE else "",
            )
        )
    return dict(
        dataset=dataset,
        locale=locale,
        dimensions=options(dims, locale),
        metrics=metrics,
        seriesBy=options(series, locale),
        chartTypes=options(CHARTS, locale),
        timeGrains=options(GRAINS, locale),
        canViewPrice=can_view_price,
    )


def deep_merge_patch(spec, patch):
    result = deepcopy(spec)
    for key, value in patch.items():
        result[key] = (
            deep_merge_patch(result[key], value)
            if isinstance(value, dict) and isinstance(result.get(key), dict)
            else deepcopy(value)
        )
    return result


def _stackable(metrics, split):
    # Split series partition one measure. Without a split only disjoint
    # components may share a stack, never a total with its own constituents.
    if any(m in RATES or m == "unit_cost" for m in metrics):
        return False
    return (
        split != "none"
        or len(metrics) == 1
        or set(metrics) <= set(COMPONENTS)
        or set(metrics) == {"good_qty", "defect_qty"}
    )


def validate_spec(spec, catalog):
    error = label("invalid", catalog.get("locale"))
    try:
        s = FactoryChartSpec.model_validate(spec)
    except ValidationError:
        return None, error

    def ids(key):
        return {entry["id"] for entry in catalog[key]}

    f = s.filters
    metrics = [y.metric for y in s.y]
    if (
        s.version != 1
        or s.dataset != catalog["dataset"]
        or s.x.dimension not in ids("dimensions")
        or s.x.timeGrain not in ids("timeGrains")
        or s.seriesBy not in ids("seriesBy")
        or s.chartType not in ids("chartTypes")
        or len(set(metrics)) != len(metrics)
        or not set(metrics) <= ids("metrics")
        or s.sort.by not in ("x", "y", *metrics)
        or (f.startDate and f.endDate and f.startDate > f.endDate)
        or ((f.processNames or f.excludeProcessNames) and s.dataset != REPORT)
        or (f.onlyCosted and "total_cost" not in ids("metrics"))
        or (s.chartType == "scatter" and len(metrics) < 2)
        or (s.chartType == "stacked_bar" and not _stackable(metrics, s.seriesBy))
        or (s.chartType == "heatmap" and (len(metrics) != 1 or s.seriesBy == "none"))
        or (s.seriesBy == "cost_component" and (metrics != ["total_cost"] or s.chartType == "scatter"))
    ):
        return None, error
    return s.model_dump(mode="json"), None


def presets(catalog, start, end):
    dataset = catalog["dataset"]
    result = []
    for i, (title, chart, x, split, metrics) in enumerate(PRESETS[dataset]):
        spec, error = validate_spec(
            dict(
                dataset=dataset,
                chartType=chart,
                x=dict(dimension=x),
                seriesBy=split,
                y=[dict(metric=m) for m in metrics],
                filters=dict(startDate=start, endDate=end),
            ),
            catalog,
        )
        if not error:
            result.append(dict(id=f"{dataset}-{i}", label=local(title, catalog["locale"]), spec=spec))
    return result
