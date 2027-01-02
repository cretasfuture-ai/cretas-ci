"""TopNByDim — Top 5/10/20 dimensions by primary measure.

Example: Top 5 门店 by 销售金额. Produces a bar chart + data table.
Most useful template — 80% of user "ranking" questions answered here.
"""
from __future__ import annotations

from typing import ClassVar

from smartbi.capability.contract import RequiresSpec

from ..compute.base import ComputeBackend
from ..action_rec_formatter import aggregation_for_measure
from ..schema import DataSchema
from .base import AnalysisTemplate, TemplateResult
from .registry import register


@register
class TopNByDim(AnalysisTemplate):
    TOP_N = 10

    sample_queries = [
        "Top 排名",
        "门店排行",
        "区域排名",
        "分类头部",
        "排名前几",
    ]

    # 通用 Top-N — 依赖运行时 schema 的 dimensions + primary_measure.
    # 任何含维度+度量的表都适用,不绑定具体 canonical 字段.
    requires: ClassVar[RequiresSpec | None] = None

    @property
    def code(self) -> str:
        return "top_n_by_dim"

    @property
    def title(self) -> str:
        return "排名前几"

    def applies(self, schema: DataSchema) -> bool:
        return bool(schema.dimensions) and schema.primary_measure is not None

    def compute(self, backend: ComputeBackend, schema: DataSchema) -> TemplateResult:
        import re as _re
        measure = schema.primary_measure
        # May 30 2026: intensive measures (星级分/评分/率) rank by AVG per dim,
        # not SUM (a store's total accumulated star points is meaningless;
        # its average rating is what users want to compare).
        agg = aggregation_for_measure(measure)
        # Apr 26 2026 phase 6 (UX/F4 fix): skip dimensions whose top labels
        # look like numbers. xmx 4228 (4月付款报表) had pandas-renamed
        # duplicate 支付类型/.1/.2 columns where each "label" was actually a
        # numeric string (e.g. "1481792.15"). These rendered as
        # "支付类型 Top 10: 1481792.15 独占 99.2%" garbage. Now we filter:
        # if ≥50% of a dim's top labels are pure numerics, skip that dim.
        _NUM_LIKE = _re.compile(r'^-?\d+(\.\d+)?$')

        def _dim_has_numeric_labels(rows):
            if not rows:
                return False
            num_cnt = sum(
                1 for r in rows
                if isinstance(r.get('label'), (int, float))
                or (isinstance(r.get('label'), str) and _NUM_LIKE.match(r['label'].strip()))
            )
            return num_cnt / len(rows) >= 0.5

        # Run on every dimension; pick the one with the most variation as "primary dim"
        by_dim = {}
        for dim in schema.dimensions[:4]:  # cap to avoid combinatorial blow-up
            top = backend.top_n(dim, measure, self.TOP_N, agg=agg)
            if len(top) >= 2:  # skip single-label dims (useless chart)
                if _dim_has_numeric_labels(top):
                    continue  # F4 fix: don't expose numeric labels as dim
                by_dim[dim] = top

        if not by_dim:
            return TemplateResult(
                code=self.code, title=self.title, data={},
                applies=False, skip_reason="no dimension with >=2 distinct labels",
            )

        # Pick dim with highest spread (max - min of totals) as primary
        primary_dim = max(
            by_dim.keys(),
            key=lambda d: (by_dim[d][0]["total"] - by_dim[d][-1]["total"]) if by_dim[d] else 0,
        )
        top_rows = by_dim[primary_dim]
        total_of_top = sum(r["total"] for r in top_rows)

        # Apr 26 2026 phase 4 P1.d: skip when all values are 0 — produces
        # useless "Top 1 X 0 元 / 占比 0%" output that displaced better
        # routing for qhj 4216 卡详情 (all 余额/本金 = 0). When data has no
        # signal, applies=False signals downstream to keep current upload
        # OR fall through to LLM rather than serving zero-value cache.
        if total_of_top == 0:
            return TemplateResult(
                code=self.code, title=self.title, data={},
                applies=False,
                skip_reason=f"all {primary_dim} totals are 0 — no analytical signal",
            )

        chart_config = {
            "type": "bar",
            "title": {"text": f"Top {len(top_rows)} {primary_dim} (按 {measure})", "left": "center"},
            "xAxis": {"type": "category", "data": [r["label"] for r in top_rows],
                      "axisLabel": {"rotate": 30}},
            "yAxis": {"type": "value", "name": measure},
            "series": [{
                "name": measure, "type": "bar",
                "data": [r["total"] for r in top_rows],
                "label": {"show": True, "position": "top", "formatter": "{c}"},
            }],
            "tooltip": {"trigger": "axis"},
            "grid": {"left": "3%", "right": "4%", "bottom": "3%", "containLabel": True},
        }

        top_label = top_rows[0]["label"]
        top_share_pct = (top_rows[0]["total"] / total_of_top * 100) if total_of_top > 0 else 0
        return TemplateResult(
            code=self.code,
            title=self.title,
            data={
                "primary_dim": primary_dim,
                "measure": measure,
                "top_rows": top_rows,
                "all_dims": {d: by_dim[d] for d in by_dim},
                "top_total": total_of_top,
            },
            chart_config=chart_config,
            kpis={
                "top_label": top_label,
                "top_value": top_rows[0]["total"],
                "top_share_pct": round(top_share_pct, 2),
                "dim_count": len(by_dim),
            },
            insight_text=(
                f"按{measure}从高到低排列，{primary_dim}「{top_label}」排名第一。"
                f"建议核对「{top_label}」的{measure}明细，确认统计期间和计量单位一致。"
            ),
        )
