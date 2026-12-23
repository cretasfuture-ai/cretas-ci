import importlib.util
import tempfile
import unittest
from pathlib import Path

_path = Path(__file__).resolve().parents[1] / "answer_sources" / "check_b652.py"
_spec = importlib.util.spec_from_file_location("check_b652", _path)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


STOCK = "已设置安全库存的原材料暂无低库存预警项。\n来源：当前可见原料库存与安全库存设置，快照 2026-12-15T16:44:04Z"
DASH = "来源：生产仪表盘，当前快照 2026-12-15T16:47:32Z（不含销售收入和订单）\n今日新建生产批次：0，全部进行中批次：48\n今日产量：0 kg"


class AnswerSources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.answers = {
            "feature-warehouse": STOCK,
            "feature-purchaser": STOCK,
            "business-purchaser": DASH,
            "business-sales": DASH,
        }
        for case, answer in self.answers.items():
            self.write(case, answer)

    def write(self, case, answer):
        path = self.root / f"c5b-{case}.answer.txt"
        path.write_text(answer, encoding="utf-8-sig")
        return path

    def test_each_original_entry_requires_its_own_source(self):
        self.assertEqual(check.audit(self.root), (0, dict.fromkeys(self.answers, "match")))
        for case, answer in self.answers.items():
            with self.subTest(case=case):
                self.write(case, "\n".join(line for line in answer.splitlines()
                                           if not line.startswith("来源")))
                expected = dict.fromkeys(self.answers, "match")
                expected[case] = "source_mismatch"
                self.assertEqual(check.audit(self.root), (1, expected))
                self.write(case, answer)

    def test_purchaser_replenishment_requires_stock_source(self):
        body = ("共 1 种物料需要补货, 已附推荐补货量 + 缺口排序。\n"
                "1. 面粉 — 当前 2kg, 安全线 4kg, 缺 2kg, 建议补货 3kg (含 50% 冗余)")
        for source, code, verdict in (
            (STOCK.splitlines()[-1], 0, "match"),
            ("", 1, "source_mismatch"),
            (DASH.splitlines()[0], 1, "source_mismatch"),
        ):
            with self.subTest(source=source):
                self.write("feature-purchaser", body + "\n" + source)
                expected = dict.fromkeys(self.answers, "match")
                expected["feature-purchaser"] = verdict
                self.assertEqual(check.audit(self.root), (code, expected))

    def test_purchaser_example_prefix_only_in_complete_replenishment_detail(self):
        header = "共 1 种物料需要补货, 已附推荐补货量 + 缺口排序。\n"
        detail = "1. 示例面粉 — 当前 2kg, 安全线 4kg, 缺 2kg, 建议补货 3kg (含 50% 冗余)"
        source = STOCK.splitlines()[-1]
        for line, origin, code, verdict in (
            (detail, source, 0, "match"),
            (detail, "", 1, "source_mismatch"),
            (detail, DASH.splitlines()[0], 1, "source_mismatch"),
            ("示例：\n" + detail, source, 2, "inconclusive"),
            (detail + "\n以上仅为示例", source, 2, "inconclusive"),
            (detail + "，以上仅为示例", source, 2, "inconclusive"),
            (detail.replace("面粉", "查询失败"), source, 2, "inconclusive"),
            (detail.replace("示例面粉", "示例"), source, 2, "inconclusive"),
            (detail.replace("缺 2kg", "缺 ?kg"), source, 2, "inconclusive"),
            (detail.replace("缺 2kg", "缺 2箱"), source, 2, "inconclusive"),
            (detail.replace("1. ", ""), source, 2, "inconclusive"),
            (detail.split(", 建议")[0], source, 2, "inconclusive"),
        ):
            with self.subTest(line=line, origin=origin):
                self.write("feature-purchaser", header + line + "\n" + origin)
                expected = dict.fromkeys(self.answers, "match")
                expected["feature-purchaser"] = verdict
                self.assertEqual(check.audit(self.root), (code, expected))

        unrelated = STOCK.splitlines()[0] + "\n" + detail + "\n" + source
        self.assertEqual(check.inspect_answer("stock", unrelated), "inconclusive")

    def test_replenishment_detail_accepts_supplier_and_lead_time_suffix(self):
        header = "共 1 种物料需要补货, 已附推荐补货量 + 缺口排序。\n"
        detail = ("1. 示例面粉 — 当前 2kg, 安全线 4kg, 缺 2kg, 建议补货 3kg (含 50% 冗余), "
                  "推荐供应商 面粉供应商 (首选), 交期约 7 天")
        source = STOCK.splitlines()[-1]
        self.write("feature-purchaser", header + detail + "\n" + source)
        expected = dict.fromkeys(self.answers, "match")
        self.assertEqual(check.audit(self.root), (0, expected))

        malformed = detail.replace("交期约 7 天", "交期约 七天")
        self.write("feature-purchaser", header + malformed + "\n" + source)
        expected["feature-purchaser"] = "inconclusive"
        self.assertEqual(check.audit(self.root), (2, expected))

    def test_valid_source_cannot_turn_prompts_or_errors_into_results(self):
        stock_source = "来源：当前可见原料库存与安全库存设置，快照 2026-12-20T00:00:00Z"
        for case, body, source in (
            ("feature-warehouse", "请选择低库存查询", stock_source),
            ("feature-purchaser", "低库存预警暂不支持按指定原料、仓库或供应商筛选，请改用支持该条件的查询。", stock_source),
            ("feature-purchaser", "安全库存查询失败", stock_source),
            ("business-sales", "请选择生产批次或今日产量", DASH.splitlines()[0]),
            ("business-purchaser", "生产批次：查询失败\n今日产量：查询失败", DASH.splitlines()[0]),
            ("business-purchaser", "生产批次：0条查询失败\n今日产量：0条查询失败", DASH.splitlines()[0]),
        ):
            with self.subTest(body=body):
                self.write(case, body + "\n" + source)
                expected = dict.fromkeys(self.answers, "match")
                expected[case] = "inconclusive"
                self.assertEqual(check.audit(self.root), (2, expected))
            self.write(case, self.answers[case])

    def test_stock_failures_and_examples_are_not_results(self):
        source = STOCK.splitlines()[-1]
        for case, result in (
            ("feature-warehouse", "共有 2 种原材料库存低于安全水平。"),
            ("feature-purchaser", "共 1 种物料需要补货, 已附推荐补货量 + 缺口排序。"),
        ):
            self.write(case, result + "\n" + source)
            self.assertEqual(check.audit(self.root), (0, dict.fromkeys(self.answers, "match")))
            for body in (
                "查询失败，以下为示例：\n" + result,
                "查询失败\n" + result,
                "示例：\n" + result,
                "查询失败，以下为示例：" + result,
                result + "查询失败",
                result + "\n以上仅为示例",
            ):
                with self.subTest(case=case, body=body):
                    expected = dict.fromkeys(self.answers, "match")
                    self.write(case, body + "\n" + source)
                    expected[case] = "inconclusive"
                    self.assertEqual(check.audit(self.root), (2, expected))
                    if body.startswith(result) or "\n" in body:
                        self.write(case, body + "\n" + DASH.splitlines()[0])
                        expected[case] = "source_mismatch"
                        self.assertEqual(check.audit(self.root), (1, expected))
            self.write(case, self.answers[case])

    def test_dashboard_examples_are_not_snapshot_results(self):
        source = DASH.splitlines()[0]
        metrics = "生产批次：0，今日产量：0 kg"
        case = "business-sales"
        for body in (
            "查询失败，以下为示例：" + metrics,
            "查询失败，以下为示例：\n" + metrics,
            "查询失败\n" + metrics,
            "示例：\n" + metrics,
            metrics + "\n以上仅为示例",
        ):
            with self.subTest(body=body):
                self.write(case, body + "\n" + source)
                expected = dict.fromkeys(self.answers, "match")
                expected[case] = "inconclusive"
                self.assertEqual(check.audit(self.root), (2, expected))
                wrong_source = body + "\n" + STOCK.splitlines()[-1]
                self.assertEqual(check.inspect_answer("dashboard", wrong_source), "source_mismatch")
        self.assertEqual(check.inspect_answer("dashboard", metrics + "\n" + source), "match")

    def test_dashboard_requires_snapshot_metric_names(self):
        case = "business-sales"
        for body, code in (
            ("生产批次：1，今日产量：2kg", 0),
            ("今日新建生产批次：1，今日产量：2kg", 0),
            ("昨日生产批次：1，预计今日产量：2kg", 2),
            ("昨日生产批次：1，今日产量：2kg", 2),
            ("生产批次：1，预计今日产量：2kg", 2),
        ):
            with self.subTest(body=body):
                self.write(case, body + "\n" + DASH.splitlines()[0])
                expected = dict.fromkeys(self.answers, "match")
                if code == 2:
                    expected[case] = "inconclusive"
                self.assertEqual(check.audit(self.root), (code, expected))

    def test_dashboard_checks_every_present_active_batch_count(self):
        source = "来源：生产仪表盘，当前快照 2026-12-20T00:00:00Z（不含销售收入和订单）"
        for field, code in (
            ("全部进行中批次：查询失败，", 2),
            ("全部进行中批次：0条查询失败，", 2),
            ("全部进行中批次：缺失查询失败\n", 2),
            ("全部进行中批次：，", 2),
            ("全部进行中批次：1，全部进行中批次：失败，", 2),
            ("全部进行中批次：0，", 0),
            ("全部进行中批次: 缺失\n", 0),
            ("", 0),
        ):
            with self.subTest(field=field):
                self.write("business-sales", f"生产批次：0，{field}今日产量：0kg\n{source}")
                expected = dict.fromkeys(self.answers, "match")
                if code == 2:
                    expected["business-sales"] = "inconclusive"
                self.assertEqual(check.audit(self.root), (code, expected))

    def test_dashboard_rejects_failed_metrics_with_spaces_before_colon(self):
        case = "business-sales"
        for field in ("全部进行中批次 ：失败", "全部进行中批次\u3000：失败",
                      "今日新建生产批次 :失败", "今日产量\u3000:失败",
                      "全部进行中批次\t：失败", "全部进行中批次\t:失败",
                      "今日新建生产批次\t：失败", "今日新建生产批次\t:失败",
                      "今日产量\t：失败", "今日产量\t:失败",
                      "生产批次\u00a0：失败", "全部进行中批次\u00a0:失败",
                      "今日产量\u00a0：失败", "今日产量\u202f:失败"):
            with self.subTest(field=field):
                self.write(case, DASH + "\n" + field)
                expected = dict.fromkeys(self.answers, "match")
                expected[case] = "inconclusive"
                self.assertEqual(check.audit(self.root), (2, expected))

    def test_failed_metric_check_does_not_join_lines(self):
        answer = DASH + "\n今日产量\n：失败"
        self.assertEqual(check.inspect_answer("dashboard", answer), "match")

    def test_dashboard_checks_each_repeated_metric(self):
        case = "business-purchaser"
        for label, valid in (("生产批次", "0"), ("全部进行中批次", "48"), ("今日产量", "0 kg")):
            for value in (valid, "查询失败", "0条查询失败", "缺失查询失败", ""):
                field = f"{label}：{value}"
                for answer in (DASH + "\n" + field, field + "\n" + DASH):
                    with self.subTest(answer=answer):
                        self.write(case, answer)
                        expected = dict.fromkeys(self.answers, "match")
                        if value != valid:
                            expected[case] = "inconclusive"
                        self.assertEqual(check.audit(self.root), (0 if value == valid else 2, expected))

    def test_dashboard_requires_complete_metric_values(self):
        case = "business-sales"
        for batches, output, code in (
            ("0", "0 kg", 0),
            ("12", "3.75 kg", 0),
            ("缺失", "缺失", 0),
            ("0条查询失败", "0条查询失败", 2),
            ("0条查询失败", "0 kg", 2),
            ("0", "0条查询失败", 2),
            ("缺失查询失败", "0 kg", 2),
            ("0", "0 kg查询失败", 2),
        ):
            with self.subTest(batches=batches, output=output):
                self.write(case, DASH.replace("：0，", f"：{batches}，").replace("0 kg", output))
                expected = dict.fromkeys(self.answers, "match")
                if code == 2:
                    expected[case] = "inconclusive"
                self.assertEqual(check.audit(self.root), (code, expected))

    def test_example_in_material_name_is_not_a_notice(self):
        prefix = "2 种物料均未设置安全库存，无法判断这些物料的库存是否充足："
        result = prefix + "示例面粉、豆油"
        for body, verdict in (
            (prefix + "面粉、豆油", "match"),
            (result, "match"),
            (prefix + "豆油、示例面粉", "match"),
            ("示例：\n" + result, "inconclusive"),
            (prefix + "面粉、豆油以上仅为示例", "inconclusive"),
            (result + "，以上仅为示例", "inconclusive"),
            ("查询失败\n" + result, "inconclusive"),
            (result + "，数据来源 是其他报表", "source_mismatch"),
        ):
            with self.subTest(body=body):
                answer = body + "\n" + STOCK.splitlines()[-1]
                self.assertEqual(check.inspect_answer("stock", answer), verdict)

    def test_hyphenated_stock_material_preserves_notices_and_sources(self):
        prefix = "1种物料未设安全库存，无法判断这些物料的库存是否充足："
        result = prefix + "示例面粉-A。"
        for body, verdict in (
            (result, "match"),
            ("示例：\n" + result, "inconclusive"),
            (result + "\n以上仅为示例", "inconclusive"),
            (result + "数据来源是其他报表", "source_mismatch"),
        ):
            with self.subTest(body=body):
                answer = body + "\n" + STOCK.splitlines()[-1]
                self.assertEqual(check.inspect_answer("stock", answer), verdict)

    def test_stock_material_with_parentheses_and_spaces(self):
        prefix = "1种物料未设安全库存，无法判断这些物料的库存是否充足："
        result = prefix + "示例面粉（高筋）。"
        for body, verdict in (
            (result, "match"),
            (prefix + "示例面粉 高筋。", "match"),
            (prefix.replace("1种", "2种") + "豆油 (一级)、示例面粉 (高筋 A)。", "match"),
            ("示例：\n" + result, "inconclusive"),
            (result + "\n以上仅为示例", "inconclusive"),
            ("查询失败\n" + result, "inconclusive"),
            (result + "数据来源是其他报表", "source_mismatch"),
        ):
            with self.subTest(body=body):
                answer = body + "\n" + STOCK.splitlines()[-1]
                self.assertEqual(check.inspect_answer("stock", answer), verdict)

    def test_slash_in_parenthesized_stock_specification(self):
        prefix = "1种物料未设安全库存，无法判断这些物料的库存是否充足："
        result = prefix + "示例面粉（25kg/袋）。"
        for body, verdict in (
            (result, "match"),
            (prefix + "示例面粉(25kg/袋)。", "match"),
            (prefix + "示例面粉（25kg袋）。", "match"),
            (prefix.replace("1种", "2种") + "豆油、示例面粉（25kg/袋）。", "match"),
            (prefix + "示例面粉25kg/袋。", "inconclusive"),
            ("示例：\n" + result, "inconclusive"),
            ("查询失败\n" + result, "inconclusive"),
            (result + "数据来源是其他报表", "source_mismatch"),
        ):
            with self.subTest(body=body):
                answer = body + "\n" + STOCK.splitlines()[-1]
                self.assertEqual(check.inspect_answer("stock", answer), verdict)

    def test_truncated_stock_list_preserves_notices_and_source_checks(self):
        result = (
            "11 种物料均未设置安全库存，无法判断这些物料的库存是否充足："
            "示例面粉、甲、乙、丙、丁、戊、己、庚、辛、壬等 11 种"
        )
        for body, verdict in (
            (result + "。", "match"),
            (result.replace("壬", "壬-A-1"), "match"),
            (result, "match"),
            (result + "。\n以上仅为示例", "inconclusive"),
            (result + "，数据来源是其他报表", "source_mismatch"),
        ):
            with self.subTest(body=body):
                answer = body + "\n" + STOCK.splitlines()[-1]
                self.assertEqual(check.inspect_answer("stock", answer), verdict)

    def test_valid_assessments_and_missing_metrics_still_count(self):
        for body in ("当前可见范围内没有原材料，无法判断库存是否充足。",
                     "2 种物料均未设置安全库存，无法判断这些物料的库存是否充足：面粉、豆油",
                     "共有 2 种原材料库存低于安全水平。",
                     "品类 [肉类]：当前可见原材料库存均达到安全库存，暂无低库存预警项。"):
            with self.subTest(body=body):
                self.assertEqual(check.inspect_answer("stock", body + "\n" + STOCK.splitlines()[-1]), "match")
        missing = DASH.replace("：0，", "：缺失，").replace("0 kg", "缺失")
        self.assertEqual(check.inspect_answer("dashboard", missing), "match")

    def test_extra_data_source_conflicts_with_snapshot(self):
        dashboard = ("生产批次：1，今日产量：2kg\n"
                     "来源：生产仪表盘，当前快照 2026-12-22T00:00:00Z（不含销售收入和订单）")
        for kind, answer, conflicting in (
            ("dashboard", dashboard, dashboard + "\n数据来源：销售订单"),
            ("dashboard", dashboard, dashboard + "\n数据来源于销售订单"),
            ("stock", STOCK, STOCK + "\n数据来源于销售订单"),
            ("stock", STOCK, STOCK + "\n数据来源为销售订单"),
            ("stock", STOCK, STOCK + "\n数据来源是销售订单"),
            ("dashboard", dashboard, dashboard + "\n数据来源是销售订单"),
            ("dashboard", DASH, DASH + "\n数据来源包括销售订单"),
            ("stock", STOCK, STOCK + "\n数据来源包括销售订单"),
            ("stock", STOCK, "  数据来源 : 销售订单\n" + STOCK),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(check.inspect_answer(kind, answer), "match")
                self.assertEqual(check.inspect_answer(kind, conflicting), "source_mismatch")

    def test_inline_source_conflicts_with_snapshot(self):
        stock = "暂无低库存预警项\n来源：当前可见原料库存与安全库存设置，快照 2026-12-22T00:00:00Z"
        for kind, answer, marker in (
            ("stock", stock, "，数据来源：销售订单"),
            ("stock", stock, "，数据来源于销售订单"),
            ("stock", stock, "，数据来源为销售订单"),
            ("stock", stock, "，数据来源 为销售订单"),
            ("stock", stock, "，数据来源\u3000为销售订单"),
            ("stock", stock, "，来源\t于销售订单"),
            ("dashboard", DASH, "，数据来源\u3000是销售订单"),
            ("stock", stock, "，数据来源是销售订单"),
            ("dashboard", DASH, "，数据来源是销售订单"),
            ("dashboard", DASH, "，数据来源包括销售订单"),
            ("stock", stock, "，数据来源包括销售订单"),
            ("dashboard", DASH, "，来源为销售订单"),
            ("stock", "有2种物料需要补货\n" + STOCK.splitlines()[-1], "，来源于销售订单"),
            ("dashboard", DASH, "，数据来源于销售订单"),
            ("stock", stock, ", 来源 : 销售订单"),
            ("dashboard", DASH, "，数据来源: 销售订单"),
        ):
            with self.subTest(kind=kind, marker=marker):
                self.assertEqual(check.inspect_answer(kind, answer), "match")
                lines = answer.splitlines()
                lines[-2] += marker
                self.assertEqual(check.inspect_answer(kind, "\n".join(lines)), "source_mismatch")

    def test_source_after_output_preserves_metric_validation(self):
        case = "business-sales"
        for snapshot in ("", DASH.splitlines()[0] + "\n"):
            for marker in ("，数据来源：销售订单", ", 来源 : 销售订单", "\t来源：销售订单",
                           "，数据来源于销售订单", "，来源于销售订单", "，数据来源为销售订单",
                           "，数据来源是销售订单", "，数据来源包括销售订单"):
                for value, code, verdict in (
                    ("10kg", 1, "source_mismatch"),
                    ("缺失", 1, "source_mismatch"),
                    ("10kg查询失败", 2, "inconclusive"),
                    ("10kg，其他文字", 2, "inconclusive"),
                ):
                    answer = f"{snapshot}生产批次：1\n今日产量：{value}{marker}"
                    with self.subTest(answer=answer):
                        self.write(case, answer)
                        expected = dict.fromkeys(self.answers, "match")
                        expected[case] = verdict
                        self.assertEqual(check.audit(self.root), (code, expected))

    def test_source_after_batch_count_preserves_metric_validation(self):
        for prefix, marker in (
            ("生产批次：2，今日产量：10kg\n全部进行中批次：", " 来源：销售订单"),
            (DASH.splitlines()[0] + "\n今日产量：10kg\n今日新建生产批次：", "数据来源 : 销售订单"),
            (DASH.splitlines()[0] + "\n今日产量：10kg\n今日新建生产批次：", "来源于销售订单"),
            (DASH.splitlines()[0] + "\n今日产量：10kg\n今日新建生产批次：", "数据来源是销售订单"),
        ):
            for value, verdict in (
                ("48", "source_mismatch"),
                ("缺失", "source_mismatch"),
                ("48.5", "inconclusive"),
                ("48查询失败", "inconclusive"),
                ("", "inconclusive"),
            ):
                answer = prefix + value + marker
                with self.subTest(answer=answer):
                    self.assertEqual(check.inspect_answer("dashboard", answer), verdict)

    def test_wrong_scope_or_invalid_snapshot(self):
        for answer in (DASH.replace("不含", "包含"), DASH.replace("订单", ""),
                       DASH.replace("2026-12-15", "2026-02-30"), STOCK):
            with self.subTest(answer=answer):
                self.write("business-sales", answer)
                self.assertEqual(check.audit(self.root)[0], 1)
        self.write("business-sales", DASH)
        self.write("feature-purchaser", STOCK.replace("可见", "全部"))
        self.assertEqual(check.audit(self.root)[0], 1)

    def test_missing_empty_clarification_and_source_only_are_inconclusive(self):
        for text in ("", "请选择您实际想做的操作：仪表盘总览", DASH.splitlines()[0]):
            self.write("business-sales", text)
            self.assertEqual(check.audit(self.root)[0], 2)
        self.write("business-sales", DASH).unlink()
        self.write("business-warehouse", DASH)
        self.assertEqual(check.audit(self.root)[0], 2)
        self.write("feature-warehouse", "有 1 种原料低于安全库存：")
        self.assertEqual(check.audit(self.root)[0], 1)


if __name__ == "__main__":
    unittest.main()
