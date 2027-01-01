"""工厂 AI 读路径回归电池 (2026-07-24 验收轮建立)。

覆盖工厂 F006 (六膳门食品科技, 测试租户) 的核心只读问法: 库存/设备/生产/质检/财务/
考勤/退货/订单。断言是结构性 marker (含/不含), 不锁具体数字。
本电池同时锁住 2026-07-24 验收修复: legacy 权限误拒全员 (原料查询)、
考勤占位符、退货/销售订单误路由。

    python -X utf8 -m smartbi.scripts.factory_ai_eval --base https://admin.cretaceousfuture.com

Exit 0 = 全过; 1 = 有失败; 2 = 没量到 (登录/凭证) — cron/CI 可直接接。
"""
from __future__ import annotations

import argparse
import math
import random
import string
import sys
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from smartbi.scripts.factory_eval_auth import factory_login
from smartbi.scripts.factory_eval_http import Unmeasured, business_problems, execute, post_json as _post_json

_FORBIDDEN_EVERYWHERE = [
    "暂未配置执行器",
    "没有获得可展示的结果",
    "操作已完成。",          # 占位符掩盖真答案 (2026-07-23 修)
    "查询成功",              # 考勤占位符 (2026-07-24 修)
    "没有权限",              # 只读问法不该被权限拒 (legacy 误拒, 2026-07-24 修)
]

CASES: List[Dict[str, Any]] = [
    {"q": "库存有哪些预警", "contains": ["库存"]},
    {"q": "有哪些设备", "contains": ["设备"], "intents": ["EQUIPMENT_LIST"], "page": "设备"},
    # Broad production questions legitimately ask for a choice. Complete that choice;
    # clarification alone is never a passing data query.
    {"q": "今天的生产情况怎么样", "contains": [],
     "intents": ["REPORT_PRODUCTION", "PRODUCTION_PROGRESS_DASHBOARD"], "structured": True},
    {"q": "最近的质检合格率怎么样", "contains": ["质检"]},
    {"q": "整体毛利率是多少", "margin_basis": "shipment", "margin_period": "month_to_date"},
    # 2026-07-24 修: legacy hasPermission=false 误拒全员 → 修后正常出数据
    {"q": "原材料库存还剩多少", "contains": [], "excludes": [],
     "intents": ["MATERIAL_BATCH_QUERY"], "page": "原料", "unfiltered": True},
    # 2026-07-24 修: 考勤只回"查询成功"四字 → 修后有汇总数字
    {"q": "员工出勤情况", "contains": ["考勤统计"]},
    # 2026-07-24 修: 退货误路由到销售订单列表 → 新建 RETURN_ORDER_LIST 意图
    # The real page formatter can show counts without a Chinese heading. Assert its
    # exact route and actual page, not just a word that a wrong route could repeat.
    {"q": "最近的退货情况", "contains": [], "excludes": ["销售订单"],
     "intents": ["RETURN_ORDER_LIST"], "page": "退货"},
    # 2026-07-24 修: 销售订单误路由到生产仪表盘 → ORDER_LIST 补关键词
    {"q": "销售订单情况怎么样", "contains": ["订单"], "excludes": ["仪表盘总览"]},
    {"q": "销售订单有多少", "contains": ["订单"]},
    {"q": "销售订单毛利率呢？", "margin_period": "month_to_date"},
    {"q": "2026年12月1日至2026年12月31日，整体毛利率是多少？", "margin_basis": "shipment", "margin_period": ("2026-12-01", "2026-12-31")},
    {"q": "上个月的订单毛利率是多少？", "margin_period": "last_month"},
    {"q": "看上个完整自然月的销售订单明细，整体毛利率是多少？", "margin_period": "last_month"},
    {"q": "2026年9月14日毛利率多少？", "margin_basis": "shipment", "margin_period": ("2026-09-14", "2026-09-14")},
]


def _rand_sid(prefix: str) -> str:
    tail = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return f"feval-{prefix}-{tail}"


def _factory_today() -> date:
    # F006 uses Asia/Shanghai. The runner may be in another timezone.
    return datetime.now(timezone(timedelta(hours=8))).date()


def _margin_problems(expected, data, today: date, basis="orders") -> List[str]:
    first = today.replace(day=1)
    if expected == "month_to_date":
        start, end = first.isoformat(), today.isoformat()
    elif expected == "last_month":
        last = first - timedelta(days=1)
        start, end = last.replace(day=1).isoformat(), last.isoformat()
    else:
        start, end = expected
    if data.get("intentCode") != "REPORT_SALES_MARGIN_SUMMARY":
        return ["销售毛利报表路由错误"]
    payload = data.get("resultData")
    report = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(report, dict) or report.get("success") is False or report.get("error"):
        return ["缺少有效的销售毛利报表"]
    problems = []
    if report.get("period") != {"startDate": start, "endDate": end}:
        problems.append(f"毛利报表期间错误，应为 {start} 至 {end}")
    for field in ("message", "formattedText"):
        text = data.get(field)
        if field == "formattedText" and text is None:
            continue
        if not isinstance(text, str) or f"{start} 至 {end}" not in text:
            problems.append(f"{field} 未展示正确的毛利报表期间")
    if any("未能确定口径" in str(data.get(k)) for k in ("message", "formattedText")):
        problems.append("毛利报表选取失败后回退")
    if basis == "shipment":
        if report.get("source") != "sales_delivery_items" or set(report) != {"source", "period"}:
            problems.append("缺少发货来源或混入非期间字段")
        for field in ("message", "formattedText"):
            text = data.get(field)
            if field == "formattedText" and text is None:
                continue
            if (not isinstance(text, str) or "发货收入" not in text or "%" in text
                    or "出库成本、毛利和毛利率已按权限隐藏" not in text):
                problems.append(f"{field} 缺少发货口径或未隐藏受限毛利")
        return problems
    if basis != "orders":
        return ["毛利报表口径未知"]
    count = report.get("orderCount")
    if (type(count) is not int or count < 0 or report.get("orderCountSource") != "sales_orders"
            or f"可见销售订单 {count} 张" not in str(data.get("message"))):
        problems.append("缺少有效的可见销售订单数或展示与数据不符")
    return problems


def _read_problems(case: Dict[str, Any], data: Dict[str, Any]) -> List[str]:
    problems = []
    if data.get("aiMode") != "READ":
        problems.append("只读响应缺少 aiMode=READ")
    if data.get("status") not in ("SUCCESS", "COMPLETED"):
        problems.append(f"只读查询未完成: {data.get('status')}")
    if data.get("confirmableAction"):
        problems.append("只读查询不应生成确认令牌")
    flat = " ".join(str(data.get("message") or "").split())
    if not flat:
        problems.append("缺少用户可见的查询结果")
    for marker in case.get("contains", []):
        if marker not in flat:
            problems.append(f"缺少「{marker}」")
    for marker in case.get("excludes", []) + _FORBIDDEN_EVERYWHERE:
        if marker in flat:
            problems.append(f"不应出现「{marker}」")
    if case.get("intents") and data.get("intentCode") not in case["intents"]:
        problems.append(f"错误查询路由: {data.get('intentCode')}")
    payload = data.get("resultData")
    if isinstance(payload, dict) and payload.get("success") is False:
        problems.append("工具执行失败")
    if case.get("margin_period"):
        if data.get("affectedEntities"):
            problems.append("毛利报表只读请求出现受影响实体")
        problems.extend(_margin_problems(case["margin_period"], data, _factory_today(), case.get("margin_basis", "orders")))
    if case.get("structured") and not _production_payload_valid(data.get("intentCode"), payload):
        problems.append("缺少类型正确的真实生产统计/进度结果")
    if case.get("page"):
        page = payload
        for _ in range(3):
            if not isinstance(page, dict) or "content" in page:
                break
            page = page.get("data")
        if not isinstance(page, dict) or not isinstance(page.get("content"), list):
            problems.append(f"缺少{case['page']}分页数据")
        else:
            total, content = page.get("totalElements"), page["content"]
            if type(total) is not int or total < len(content) or total < 0 or (total > 0 and not content):
                problems.append(f"{case['page']}分页计数与数据不一致")
            if case.get("unfiltered"):
                if page.get("queryConditions") != {}:
                    problems.append("全量原料查询缺少筛选回执或错误附加了筛选条件")
                if any(not isinstance(row, dict) or not row.get("batchNumber")
                       or type(row.get("remainingQuantity")) not in (int, float)
                       or not math.isfinite(row["remainingQuantity"]) for row in content):
                    problems.append("原料记录缺少批号或有效余额")
    return problems


def _production_payload_valid(code, payload):
    if not isinstance(payload, dict):
        return False
    business = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    for layer in (payload, business):
        if any(layer.get(key) for key in ("error", "errors", "exception")):
            return False
        if layer.get("success") is False or layer.get("status") in ("FAILED", "ERROR"):
            return False
    if code == "REPORT_PRODUCTION":
        output = business.get("totalOutput")
        return (payload.get("reportType") == "PRODUCTION" and type(output) in (int, float)
                and math.isfinite(output) and output >= 0 and isinstance(business.get("dailyOutput"), list))
    if code == "PRODUCTION_PROGRESS_DASHBOARD":
        summary, plans = business.get("summary"), business.get("plans")
        counts = ("totalPlans", "totalWorkOrders", "completedWorkOrders", "inProgressWorkOrders", "pendingWorkOrders")
        return (isinstance(summary, dict) and isinstance(plans, list)
                and all(type(summary.get(key)) is int and summary[key] >= 0 for key in counts)
                and summary["totalPlans"] == len(plans))
    return False


def _choice_code(choice):
    """The real clarification API uses SELECT_INTENT + parameters.intentCode."""
    if not isinstance(choice, dict):
        return None
    code = choice.get("actionCode")
    if code == "SELECT_INTENT":
        parameters = choice.get("parameters")
        code = parameters.get("intentCode") if isinstance(parameters, dict) else None
    return code if isinstance(code, str) and code else None


def _execute_read(base, auth, case, session_id, post=None):
    post = post or _post_json

    envelope = execute(base, auth, {"userInput": case["q"], "sessionId": session_id, "mode": "READ"},
                       post, allow_empty_failure=True)
    data = envelope.get("data")
    if (envelope["success"] and data.get("status") == "NEED_CLARIFICATION" and case.get("structured")):
        choices = data.get("suggestedActions") or []
        if not isinstance(choices, list):
            return envelope
        codes = {_choice_code(choice) for choice in choices}
        if data.get("aiMode") != "READ" or len(codes - {None, ""}) < 2 or data.get("confirmableAction"):
            return envelope
        selected = next((choice for choice in choices if _choice_code(choice) in case["intents"]), None)
        if selected is None:
            return envelope
        return execute(base, auth, {"userInput": selected.get("actionName") or case["q"],
                                    "intentCode": _choice_code(selected), "sessionId": session_id,
                                    "mode": "READ"}, post, allow_empty_failure=True)
    return envelope


def run_eval(base: str, only: Optional[str] = None) -> int:
    cases = [(idx, case) for idx, case in enumerate(CASES, 1) if not only or only in case["q"]]
    if not cases:
        print("NOT-MEASURED: READ 筛选命中 0 条用例")
        return 2
    auth = factory_login(base, _post_json)
    if auth is None:
        return 2  # 没量到 (≠ 1 断言失败)

    passed, failed, unmeasured = 0, 0, 0
    failures: List[str] = []
    latencies: List[float] = []
    for idx, case in cases:
        q = case["q"]
        started = time.monotonic()
        sid = _rand_sid(f"c{idx}")
        print(f"source=factory_daily_eval session_id={sid} battery=READ case={idx}")
        try:
            envelope = _execute_read(base, auth, case, sid)
        except Unmeasured as exc:
            unmeasured += 1
            print(f"NOT-MEASURED [{sid}] {q}: {exc}")
            continue
        elapsed = time.monotonic() - started
        latencies.append(elapsed)
        problems = business_problems(envelope)
        data = envelope.get("data")
        if data is not None:
            problems.extend(_read_problems(case, data))
        if problems:
            failed += 1
            failures.append(f"[{sid}] {q}\n     {'; '.join(problems)}")
            print(f"✗ [{idx:02d}] {elapsed:5.1f}s {q} — {'; '.join(problems)}")
        else:
            passed += 1
            print(f"✓ [{idx:02d}] {elapsed:5.1f}s {q}")

    if latencies:
        ordered = sorted(latencies)
        p95 = ordered[max(0, int(len(ordered) * 0.95) - 1)]
        print(f"\n耗时: 平均 {sum(latencies)/len(latencies):.1f}s | 中位 "
              f"{ordered[len(ordered)//2]:.1f}s | p95 {p95:.1f}s | 最慢 {ordered[-1]:.1f}s")
    print(f"== {passed} passed, {failed} failed, {unmeasured} not measured / {len(cases)} cases ==")
    if failures:
        print("\n".join(["", "── 失败明细 ──", *failures]))
    return 2 if unmeasured else int(failed > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="https://admin.cretaceousfuture.com")
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    return run_eval(args.base, args.only or None)


if __name__ == "__main__":
    sys.exit(main())
