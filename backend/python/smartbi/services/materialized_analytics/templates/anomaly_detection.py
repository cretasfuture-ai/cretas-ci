"""AnomalyDetection — ±2σ outliers on primary measure."""
from __future__ import annotations

from typing import ClassVar

from smartbi.capability.contract import RequiresSpec

from ..compute.base import ComputeBackend
from ..schema import DataSchema
from .base import AnalysisTemplate, TemplateResult
from .registry import register


@register
class AnomalyDetection(AnalysisTemplate):
    SIGMA = 2.0

    sample_queries = [
        "异常检测",
        "离群值",
        "突变点",
        "数据异常",
        "偏离均值的点",
    ]

    # 通用 z-score 异常检测 — 任意 primary_measure 即可 (>= 30 行).
    # 不强绑 date 因为 applies() 仅检查 row_count,outlier 计算不需时间字段.
    requires: ClassVar[RequiresSpec | None] = None

    @property
    def code(self) -> str:
        return "anomaly_detection"

    @property
    def title(self) -> str:
        return "异常值检测"

    def applies(self, schema: DataSchema) -> bool:
        return schema.primary_measure is not None and schema.row_count >= 30

    def compute(self, backend: ComputeBackend, schema: DataSchema) -> TemplateResult:
        measure = schema.primary_measure
        stats = backend.mean_std(measure)
        outliers = backend.outliers(measure, sigma=self.SIGMA)

        action_rec = (
            f"建议逐条核对这 {len(outliers)} 条记录的原始值和计量单位，确认是否存在录入错误或重复记录。"
            if outliers else "建议核对原始记录是否完整，后续按相同口径跟踪该指标。"
        )
        return TemplateResult(
            code=self.code, title=self.title,
            data={"measure": measure, "outliers": outliers, "stats": stats, "sigma": self.SIGMA},
            chart_config=None,  # table only, no chart
            kpis={
                "outlier_count": len(outliers),
                "mean": stats["mean"],
                "std": stats["std"],
                "min": stats["min"],
                "max": stats["max"],
            },
            insight_text=(
                f"{measure} 均值 {stats['mean']:,.2f}，标准差 {stats['std']:,.2f}，"
                f"实测范围 {stats['min']:,.2f} 至 {stats['max']:,.2f}。"
                f"本次列出均值 ±{self.SIGMA}σ 范围外的记录 {len(outliers)} 条。{action_rec}"
            ),
        )
