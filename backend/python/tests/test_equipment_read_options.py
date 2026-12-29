from ai.matcher.decision import _catalog_line, intent_text


def test_equipment_scope_is_distinct_in_shortlist_and_choice():
    for render in (_catalog_line, intent_text):
        listing = render({"intent_code": "EQUIPMENT_LIST"})
        maintenance = render({"intent_code": "EQUIPMENT_MAINTENANCE"})
        assert "正常运行" in listing and "仅查看故障" not in listing
        assert "仅查看故障或维护中" in maintenance and "正常运行" not in maintenance
