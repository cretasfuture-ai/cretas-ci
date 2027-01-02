"""Wave-30 Track 30A unit tests: scope separation between team/dept and personal attendance."""
from ai.matcher.decision import _LOCAL_SCOPE, _SHORT_SCOPES, intent_text


def test_attendance_stats_by_dept_scope_covers_team_and_dept_headcount():
    expected = "按各部门/各班组分别统计今日或指定区间的出勤人数，供多个部门比较（非查个人打卡）"
    assert _SHORT_SCOPES["ATTENDANCE_STATS_BY_DEPT"] == expected
    assert _LOCAL_SCOPE["ATTENDANCE_STATS_BY_DEPT"] == expected

    row = {
        "intent_code": "ATTENDANCE_STATS_BY_DEPT",
        "intent_name": "部门考勤统计",
        "description": "查询全部部门的考勤统计数据",
        "factory_id": None,
    }
    text = intent_text(row)
    assert "各部门/各班组" in text
    assert "多个部门" in text
    assert "非查个人打卡" in text


def test_attendance_today_scope_remains_strictly_personal():
    expected = "仅限今天的个人到岗和离岗时间、打卡记录及工时，默认查本人，历史日期不适用，不查各部门或各班组人数汇总"
    assert _SHORT_SCOPES["ATTENDANCE_TODAY"] == expected
    assert _LOCAL_SCOPE["ATTENDANCE_TODAY"] == expected

    row = {
        "intent_code": "ATTENDANCE_TODAY",
        "intent_name": "今日考勤",
        "description": "查看今日个人打卡记录",
        "factory_id": None,
    }
    text = intent_text(row)
    assert "仅限今天的个人" in text
    assert "默认查本人" in text
    assert "历史日期不适用" in text
    assert "不查各部门或各班组人数汇总" in text


def test_scopes_are_distinct_and_non_overlapping_in_purpose():
    dept_scope = _SHORT_SCOPES["ATTENDANCE_STATS_BY_DEPT"]
    today_scope = _SHORT_SCOPES["ATTENDANCE_TODAY"]
    assert dept_scope != today_scope
    assert "非查个人打卡" in dept_scope
    assert "不查各部门或各班组人数汇总" in today_scope
