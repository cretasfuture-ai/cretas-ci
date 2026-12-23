"""Offline r460 source checks: python -B check_b652.py DIRECTORY

Supply one UTF-8 visible assistant turn per c5b-<case>.answer.txt, using
the original case names below. Never supply whole pages or API envelopes.
Exit 0 = all four texts match, 1 = mismatch, 2 = incomplete evidence.
Filenames identify slots only. No authentication or business acceptance.
"""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path


CASES = {
    "feature-warehouse": "stock",
    "feature-purchaser": "stock",
    "business-purchaser": "dashboard",
    "business-sales": "dashboard",
}
SOURCES = {
    "stock": ("来源：当前可见原料库存与安全库存设置，快照 ", ""),
    "dashboard": ("来源：生产仪表盘，当前快照 ", "（不含销售收入和订单）"),
}


# Match rendered findings, since prompts and errors can name the same metrics.
STOCK_RESULT = re.compile(
    r"^(?:品类 \[[^\]\n]*\]：)?(?:"
    r"当前可见范围内没有原材料|(?:已设置安全库存的原材料|当前可见原材料库存均达到安全库存，)?暂无低库存预警项"
    r"|(?:共有?|有)?[ \t]*\d+[ \t]*种(?:原材料库存低于安全水平|原料低于安全库存|物料需要补货"
    r"|物料均未设置安全库存|物料未设安全库存)"
    r")(?=[，,。:：\s]|$)", re.MULTILINE
)


# Material names can appear in the assessment list or a numbered replenishment row.
STOCK_MATERIAL_NAME = r"\w(?:[\w -]|（[\w /-]+）|\([\w /-]+\))*"
STOCK_MATERIAL_LIST = re.compile(
    rf"无法判断这些物料的库存是否充足：{STOCK_MATERIAL_NAME}(?:、{STOCK_MATERIAL_NAME})*"
    r"(?=(?:等 \d+ 种)?(?:[，,。；;]|$))", re.MULTILINE
)

REPLENISHMENT_HEADER = re.compile(
    r"^(?:品类 \[[^\]\n]*\]：)?共 [1-9]\d* 种物料需要补货, 已附推荐补货量 \+ 缺口排序。$", re.MULTILINE
)
QUANTITY = r"\d+(?:\.\d+)?"
REPLENISHMENT_PREFIX = re.compile(
    rf"^([1-3]\. )示例(?={STOCK_MATERIAL_NAME} — 当前 {QUANTITY}(?P<unit>[^\W\d_]*)"
    rf", 安全线 {QUANTITY}(?P=unit), 缺 {QUANTITY}(?P=unit)"
    rf", 建议补货 {QUANTITY}(?P=unit) \(含 50% 冗余\)"
    rf"(?:, 推荐供应商 [^,\n]+(?: \(首选\))?(?:, 交期约 \d+ 天)?)?$)", re.MULTILINE
)

SOURCE_MARKER = r"(?:数据)?来源[^\S\n]*(?:[:：于为是]|包括)"
# An appended source ends the value but still conflicts in the original body.
COUNT_VALUE = (
    r"[ \t]*(?:缺失|\d+)"
    r"(?=[ \t]*(?:[，,]|$)|[^\S\n]*" + SOURCE_MARKER + r")"
)
OUTPUT_VALUE = (
    r"[ \t]*(?:缺失|\d+(?:\.\d+)?(?:[ \t]*kg)?)"
    r"(?=$|[^\S\n]*(?:[，,][^\S\n]*)?" + SOURCE_MARKER + r")"
)
# A heading may introduce the first field. A time qualifier is part of its name.
FIELD_START = r"(?:^|[，,：:])[ \t]*"
BATCH_COUNT = re.compile(FIELD_START + r"(?:今日新建)?生产批次[：:]", re.MULTILINE)
TODAY_OUTPUT = re.compile(FIELD_START + r"今日产量[：:]", re.MULTILINE)
INVALID_COUNT = re.compile(r"(?:生产批次|全部进行中批次)[^\S\n]*[：:](?!" + COUNT_VALUE + r")", re.MULTILINE)
INVALID_OUTPUT = re.compile(r"今日产量[^\S\n]*[：:](?!" + OUTPUT_VALUE + r")", re.MULTILINE)


def inspect_answer(kind, answer):
    sources = []
    findings = []
    for line in map(str.strip, answer.splitlines()):
        if line.startswith("来源") or re.match(SOURCE_MARKER, line):
            sources.append(line)
        elif line:
            findings.append(line)
    body = "\n".join(findings)
    stock = STOCK_RESULT.search(body) is not None
    dashboard = (
        BATCH_COUNT.search(body) is not None
        and TODAY_OUTPUT.search(body) is not None
        and INVALID_COUNT.search(body) is None
        and INVALID_OUTPUT.search(body) is None
    )
    if not (stock or dashboard):
        return "inconclusive"
    # A finding can carry a second declaration even with a valid snapshot line.
    if re.search(SOURCE_MARKER, body):
        return "source_mismatch"
    if (stock, dashboard) != (kind == "stock", kind == "dashboard") or len(sources) != 1:
        return "source_mismatch"

    prefix, suffix = SOURCES[kind]
    stamp = sources[0].removeprefix(prefix).removesuffix(suffix)
    try:
        instant = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return "source_mismatch"
    expected = prefix + instant.isoformat() + "Z" + suffix
    if sources[0] != expected:
        return "source_mismatch"
    # A failure or example notice may be on a separate line from valid metrics.
    notice_text = body
    if stock:
        # Ignore 示例 only as a name prefix, keeping standalone notices intact.
        notice_text = STOCK_MATERIAL_LIST.sub(
            lambda match: re.sub(r"(?<=[：、])示例(?=\w)", "", match.group()), body
        )
        if REPLENISHMENT_HEADER.search(body):
            notice_text = REPLENISHMENT_PREFIX.sub(r"\1", notice_text)
    if "查询失败" in body or "示例" in notice_text:
        return "inconclusive"
    return "match"


def audit(directory):
    results = {}
    for case, kind in CASES.items():
        try:
            answer = (directory / f"c5b-{case}.answer.txt").read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            results[case] = "unavailable"
        else:
            results[case] = inspect_answer(kind, answer)
    if "source_mismatch" in results.values():
        return 1, results
    return (0 if set(results.values()) == {"match"} else 2), results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    code, cases = audit(parser.parse_args().directory)
    print(json.dumps({"scope": "offline_text_only", "cases": cases}, indent=2))
    raise SystemExit(code)
