import pytest

from smartbi.services.materialized_analytics.compute.polars_backend import PolarsBackend
from smartbi.services.materialized_analytics.schema import DataSchema, Domain, Field, FieldRole
from smartbi.services.materialized_analytics.templates.anomaly_detection import AnomalyDetection

def schema(rows=41):
    return DataSchema(upload_id=1, factory_id="F001", domain=Domain.PRODUCTION, fields=(Field("amt", FieldRole.MEASURE, "float"),), row_count=rows, primary_measure="amt")

@pytest.mark.parametrize("count", [0, 1, 5])
def test_factory_anomaly_reports_observations_without_forecasts(count):
    rows = [{"amt": 100.0 + i % 10} for i in range(40)] + [{"amt": 10000.0}] * count
    result = AnomalyDetection().run(PolarsBackend.from_rows(rows), schema(len(rows)))
    assert result.applies and result.kpis["outlier_count"] == count
    text = result.insight_text
    assert f"记录 {count} 条" in text and "核对" in text
    assert "%" not in text and "预计" not in text
    if count:
        assert "10,000.00" in text and "原始值和计量单位" in text

def test_factory_anomaly_skips_small_sample():
    assert not AnomalyDetection().run(PolarsBackend.from_rows([{"amt": 100.0}]), schema(10)).applies
