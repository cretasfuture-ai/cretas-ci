from smartbi.services.materialized_analytics.compute.polars_backend import PolarsBackend
from smartbi.services.materialized_analytics.schema import DataSchema, Domain, Field, FieldRole
from smartbi.services.materialized_analytics.templates.top_n_by_dim import TopNByDim

def test_factory_top_n():
    rows = []
    for line, total in [("A", 1000), ("B", 800), ("C", 600), ("D", 400)]:
        rows.extend({"line": line, "amount": total / 2} for _ in range(2))
    schema = DataSchema(upload_id=1, factory_id="F001", domain=Domain.PRODUCTION, fields=(Field("line", FieldRole.DIMENSION, "string"), Field("amount", FieldRole.MEASURE, "float")), row_count=8, primary_measure="amount")
    result = TopNByDim().run(PolarsBackend.from_rows(rows), schema)
    assert result.applies and result.kpis["top_label"] == "A"

def test_ranking_does_not_infer_improvement_from_a_gap():
    for labels in (["甲", "乙"], ["甲", "乙", "丙"]):
        rows = [{"产品": label, "产量": 100 - 10 * i} for i, label in enumerate(labels)] * 4
        schema = DataSchema(
            upload_id=1, factory_id="F001", domain=Domain.PRODUCTION,
            fields=(Field("产品", FieldRole.DIMENSION, "string"), Field("产量", FieldRole.MEASURE, "float")),
            row_count=len(rows), primary_measure="产量",
        )
        result = TopNByDim().run(PolarsBackend.from_rows(rows), schema)
        assert result.applies and result.kpis["top_label"] == "甲"
        assert len(result.data["top_rows"]) == len(labels)
        assert "甲" in result.insight_text and "产量" in result.insight_text
        for claim in ("5-10%", "复制", "收敛", "SOP"):
            assert claim not in result.insight_text


def test_top_n_skips_without_measure():
    schema = DataSchema(upload_id=1, factory_id="F001", domain=Domain.UNKNOWN, fields=(Field("line", FieldRole.DIMENSION, "string"),), row_count=4, primary_measure=None)
    assert not TopNByDim().run(PolarsBackend.from_rows([{"line": "A"}]), schema).applies
