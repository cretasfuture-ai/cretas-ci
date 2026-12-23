package com.cretas.aims.service.reports;

import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.service.production.PendingProductionCost;
import org.springframework.jdbc.core.JdbcTemplate;
import static org.mockito.Mockito.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;
import static com.cretas.aims.service.reports.OperatingReportSnapshot.*;

class OperatingReportNumericSafetyContractTest {
    private final OperatingReportCodec codec = new OperatingReportCodec(new ObjectMapper());

    private Metric stock(String id, String label, boolean complete) {
        return new Metric("inventory." + id + ".value", label + " 存货价值", complete ? BigDecimal.TEN : null,
                "元", complete ? null : "存在缺单价批次或价格覆盖率未知；不可把部分估值当总价值",
                complete ? BigDecimal.ONE : new BigDecimal("0.5"), "stock-summary");
    }

    private OperatingReportSnapshot report(String start, String end, boolean rawFull, boolean packFull) {
        return new OperatingReportSnapshot(SCHEMA, Status.SUCCESS, start.equals(end) ? "daily" : "weekly",
                start, end, "2026-12-20T20:10:00+08:00", List.of(),
                List.of(new Section("sales", "经营", true, "query", List.of(
                        new Metric("sales.orders", "订单数", BigDecimal.ONE, "单", null, null, "orders"),
                        new Metric("sales.previous", "上一期间含税销售额", BigDecimal.TEN, "元", null, null, "previous"),
                        new Metric("profit.previous", "上期利润", BigDecimal.ONE, "元", null, null, "previous"),
                        new Metric("sales.yoy", "同比", BigDecimal.ONE, "%", null, null, "growth"),
                        new Metric("sales.taxed", "含税销售额", BigDecimal.TEN, "元", null, null, "current"),
                        new Metric("sales.lastYear", "去年同期含税销售额", BigDecimal.ONE, "元", null, null, "lastYear"),
                        stock("r", "原料", rawFull), stock("p", "测试包装", packFull)))), List.of(), null);
    }

    private void checkClaim(OperatingReportSnapshot report, boolean valid, String claim, String... refs) {
        String raw = new ObjectMapper().valueToTree(Map.of("conclusions",
                List.of(Map.of("text", claim, "refs", refs)))).toString();
        if (valid) assertEquals(1, codec.parseModelOutput(raw, report).size(), claim);
        else assertThrows(OperatingReportCodec.InvalidOutput.class, () -> codec.parseModelOutput(raw, report), claim);
    }

    @Test void priceGapInFollowingClauseBelongsToTheNamedStock() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        String claim = "包材库存中，部分批次缺单价";
        checkClaim(snapshot, false, claim, "inventory.r.value");
        checkClaim(snapshot, true, claim, "inventory.p.value");
        checkClaim(snapshot, false, "原料库存中,部分批次缺单价", "inventory.p.value");
        checkClaim(snapshot, true, "包材库存充足，原料缺单价", "inventory.r.value");
    }

    @Test void commaSeparatedStockListRequiresEvidenceForBothCategories() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        String raw = "inventory.r.value", pack = "inventory.p.value";
        for (String claim : List.of("原料，包材均缺单价", "包材, 原材料都缺价", "原料，包装，均缺单价",
                "部分原料，包材均缺单价", "部分包装, 部分原材料都缺价",
                "原料库存，包材库存均缺单价", "部分包装存货, 原材料库存都缺价")) {
            checkClaim(snapshot, false, claim, pack);
            checkClaim(snapshot, false, claim, raw);
            checkClaim(snapshot, true, claim, raw, pack);
        }
        checkClaim(report("2026-12-20", "2026-12-20", true, false), false, "原料，包材均缺单价", raw, pack);
    }

    @Test void interveningQualifierDoesNotDropTheFirstStockCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        String raw = "inventory.r.value", pack = "inventory.p.value";
        String claim = "原料，无论国产还是进口，都和包材一样缺单价";
        checkClaim(snapshot, false, claim, pack);
        checkClaim(snapshot, false, claim, raw);
        checkClaim(snapshot, true, claim, raw, pack);
        checkClaim(snapshot, false, "包装, 不管新旧, 均与原材料一样缺价", raw);
        checkClaim(snapshot, true, "原料，库存充足，包材缺单价", pack);
    }

    @Test void sharedPricePredicateRequiresBothStockCategories() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        String claim = "原料和包材的单价均缺失";
        checkClaim(snapshot, false, claim, "inventory.r.value");
        checkClaim(snapshot, false, claim, "inventory.p.value");
        checkClaim(snapshot, true, claim, "inventory.r.value", "inventory.p.value");
    }

    @Test void finalValuesMustMatchTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        for (String prefix : List.of("今日销售额最终为", "本期销售额，最终达到", "今日销售额已超过")) {
            checkClaim(snapshot, false, prefix + "{{sales.previous}}", "sales.previous");
            checkClaim(snapshot, true, prefix + "{{sales.taxed}}", "sales.taxed");
        }
    }

    @Test void pricesNotYetCompletedRequireMatchingStockEvidence() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        for (String claim : List.of("包材单价尚未补齐", "包材单价仍然缺失")) {
            checkClaim(snapshot, false, claim, "inventory.r.value");
            checkClaim(snapshot, true, claim, "inventory.p.value");
        }
        checkClaim(snapshot, false, "原料仍未补齐价格", "inventory.p.value");
        checkClaim(snapshot, true, "原料仍未补齐价格", "inventory.r.value");
        checkClaim(report("2026-12-20", "2026-12-20", false, true),
                false, "包材单价尚未补齐", "inventory.p.value");
    }

    @Test void cumulativeValuesMustMatchPeriodAndMeasure() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        for (String prefix : List.of("今日销售额累计为", "本期销售额，累计为",
                "今日销售额总共为", "本期销售额，总共为")) {
            checkClaim(snapshot, false, prefix + "{{sales.previous}}", "sales.previous");
            checkClaim(snapshot, true, prefix + "{{sales.taxed}}", "sales.taxed");
        }
        checkClaim(snapshot, false, "上期销售额累计为{{profit.previous}}", "sales.previous", "profit.previous");
        checkClaim(snapshot, true, "上期销售额累计为{{sales.previous}}", "sales.previous");
    }

    @Test void partialPriceGapsRequireTheMatchingCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材缺少部分单价", "inventory.r.value");
        checkClaim(snapshot, true, "包材缺少部分单价", "inventory.p.value");
        checkClaim(snapshot, false, "原料缺失部分价格", "inventory.p.value");
        checkClaim(snapshot, true, "原料缺失部分价格", "inventory.r.value");
    }

    @Test void unregisteredPricesRequireTheMatchingCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材未登记单价", "inventory.r.value");
        checkClaim(snapshot, true, "包材未登记单价", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格尚未登记", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格尚未登记", "inventory.r.value");
    }

    @Test void commaBeforeAmountKeepsPeriodAndMeasure() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        for (String prefix : List.of("本期销售额，合计为", "今日销售额，合计为", "当期销售额 , 约为")) {
            checkClaim(snapshot, false, prefix + "{{sales.previous}}", "sales.previous");
            checkClaim(snapshot, true, prefix + "{{sales.taxed}}", "sales.taxed");
        }
        checkClaim(snapshot, false, "上期销售额，合计为{{profit.previous}}", "sales.previous", "profit.previous");
        checkClaim(snapshot, true, "上期销售额为{{sales.previous}}，订单为{{sales.orders}}", "sales.previous", "sales.orders");
    }

    @Test void pendingPriceEntryRequiresTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价尚未补录", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价尚未补录", "inventory.p.value");
        checkClaim(snapshot, false, "原料未补录价格", "inventory.p.value");
        checkClaim(snapshot, true, "原料未补录价格", "inventory.r.value");
    }

    @Test void outstandingPricesRequireTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价仍未录入", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价仍未录入", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格仍未登记", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格仍未登记", "inventory.r.value");
    }

    @Test void purchasePriceGapsRequireTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "包材采购价缺失", "inventory.r.value");
        checkClaim(snapshot, true, "原料采购价缺失", "inventory.r.value");
        checkClaim(snapshot, false, "包材缺少采购价", "inventory.r.value");
        checkClaim(snapshot, false, "包材缺少采购价", "inventory.p.value");
        var incomplete = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(incomplete, true, "包材缺少采购价", "inventory.p.value");
        checkClaim(incomplete, true, "包材采购价缺失", "inventory.p.value");
    }

    @Test void approximateAmountsStillBindToTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        for (String link : List.of("为约", "约为人民币", "暂为 约人民币", "，合计为约")) {
            checkClaim(snapshot, false, "今日销售额" + link + "{{sales.lastYear}}", "sales.lastYear");
            checkClaim(snapshot, true, "今日销售额" + link + "{{sales.taxed}}", "sales.taxed");
        }
    }

    @Test void parenthesizedAmountsStillBindToTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "本期销售额为（{{sales.previous}}）", "sales.previous");
        checkClaim(snapshot, true, "本期销售额为（{{sales.taxed}}）", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，合计为 (人民币 {{sales.taxed}})", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，合计为 (人民币 {{sales.previous}})", "sales.previous");
    }

    @Test void contrastingStockClaimsRequireSeparateEvidence() {
        var snapshot = report("2026-12-20", "2026-12-20", true, false);
        String raw = "inventory.r.value", pack = "inventory.p.value";
        String claim = "原料不缺单价但包材缺单价";
        checkClaim(snapshot, true, claim, raw, pack);
        checkClaim(snapshot, false, claim, raw);
        checkClaim(snapshot, false, claim, pack);
        checkClaim(snapshot, false, "包材不缺单价但原料缺单价", raw, pack);
        checkClaim(snapshot, true, "包材缺单价而原料不缺单价", raw, pack);
    }

    @Test void negatedPriceGapRequiresCompleteCoverageForThatCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, true, "包材并不缺单价", "inventory.p.value");
        checkClaim(snapshot, false, "原料不缺单价", "inventory.r.value");
        checkClaim(snapshot, false, "原料并不缺单价", "inventory.p.value");
        checkClaim(snapshot, true, "包材不缺单价，原料缺单价", "inventory.p.value", "inventory.r.value");
    }

    @Test void absenceOfPriceGapsRequiresFullCoverage() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材不存在单价缺失", "inventory.p.value");
        checkClaim(snapshot, true, "包材存在单价缺失", "inventory.p.value");
        var complete = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(complete, true, "包材不存在单价缺失", "inventory.p.value");
        checkClaim(complete, false, "原料不存在采购价缺漏", "inventory.p.value");
    }

    @Test void noMissingPricesDiffersFromNoUnitPrice() {
        var partial = report("2026-12-20", "2026-12-20", false, false);
        var complete = report("2026-12-20", "2026-12-20", false, true);
        String pack = "inventory.p.value";
        for (String claim : List.of("包材没有缺价", "包材没有缺少单价", "包材没有单价缺失")) {
            checkClaim(partial, false, claim, pack);
            checkClaim(complete, true, claim, pack);
        }
        checkClaim(partial, true, "包材没有单价", pack);
        checkClaim(complete, false, "包材没有单价", pack);
        checkClaim(complete, false, "原料没有缺价", pack);
    }

    @Test void additionalPriceGapRequiresItsOwnCategoryEvidence() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        String claim = "原料单价缺失，包材单价也缺失";
        checkClaim(snapshot, false, claim, "inventory.r.value");
        checkClaim(snapshot, true, claim, "inventory.r.value", "inventory.p.value");
        checkClaim(snapshot, false, "原料单价也缺失", "inventory.p.value");
    }

    @Test void taxQualifierPreservesTheSalesPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        for (String qualifier : List.of("（含税）", "( 含税 )")) {
            checkClaim(snapshot, false, "今日销售额" + qualifier + "为{{sales.previous}}", "sales.previous");
            checkClaim(snapshot, true, "今日销售额" + qualifier + "为{{sales.taxed}}", "sales.taxed");
        }
    }

    @Test void completedSalesRequireTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额共完成{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额共完成{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，已完成了人民币{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，已完成了人民币{{sales.previous}}", "sales.previous");
    }

    @Test void completedRealizationRequiresTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "上期销售额实现了{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额实现了{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, false, "本期销售额，已实现了人民币{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "本期销售额，已实现了人民币{{sales.taxed}}", "sales.taxed");
    }

    @Test void alreadyRealizedSalesRequireTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额已实现{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额已实现{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，已实现人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，已实现人民币{{sales.previous}}", "sales.previous");
    }

    @Test void unrecordedPricesRequireTheStatedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价并未录入", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价并未录入", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格并未登记", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格并未登记", "inventory.r.value");
    }

    @Test void completedSalesVerbKeepsTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "本期销售额达到了{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "本期销售额达到了{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额已达到了人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额已达到了人民币{{sales.previous}}", "sales.previous");
    }

    @Test void continuingPriceGapsRequireTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价仍有缺失", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价仍有缺失", "inventory.p.value");
        checkClaim(snapshot, false, "原料采购价尚存在缺漏", "inventory.p.value");
        checkClaim(snapshot, true, "原料采购价尚存在缺漏", "inventory.r.value");
    }

    @Test void reachedSalesRequireTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "本期销售额已达{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "本期销售额已达{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，已达到人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，已达到人民币{{sales.previous}}", "sales.previous");
    }

    @Test void provisionalSalesRequireTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额暂为{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额暂为{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，暂为人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，暂为人民币{{sales.previous}}", "sales.previous");
    }

    @Test void realizedSalesRequireTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额共实现{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额共实现{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，实现人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，实现人民币{{sales.previous}}", "sales.previous");
    }

    @Test void missingPurchasePriceRequiresTheCitedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材缺少采购单价", "inventory.r.value");
        checkClaim(snapshot, true, "包材缺少采购单价", "inventory.p.value");
        checkClaim(snapshot, false, "原料未录入采购价格", "inventory.p.value");
        checkClaim(snapshot, true, "原料未录入采购价格", "inventory.r.value");
    }

    @Test void recordedSalesRequireTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额录得{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额录得{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，录得人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，录得人民币{{sales.previous}}", "sales.previous");
    }

    @Test void priceHasGapsRequiresTheCitedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价有缺失", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价有缺失", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格有缺漏", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格有缺漏", "inventory.r.value");
    }

    @Test void grandTotalRequiresTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额总计为{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额总计为{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，总计为{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，总计为{{sales.previous}}", "sales.previous");
    }

    @Test void partiallyMissingPricesRequireTheMatchingInventoryCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价部分缺失", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价部分缺失", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格部分缺失", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格部分缺失", "inventory.r.value");
    }

    @Test void totalAmountRequiresTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额共为{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额共为{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额合计为{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额共计为{{sales.previous}}", "sales.previous");
    }

    @Test void unmaintainedPricesRequireTheMatchingInventoryCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价未维护", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价未维护", "inventory.p.value");
        checkClaim(snapshot, false, "原料未维护价格", "inventory.p.value");
        checkClaim(snapshot, true, "原料未维护价格", "inventory.r.value");
    }

    @Test void highAmountsKeepThePeriodBinding() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "本期销售额高达{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "本期销售额高达{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额，高达人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额，高达人民币{{sales.previous}}", "sales.previous");
    }

    @Test void statedPriceGapsRequireTheMatchingInventoryCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价存在缺失", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价存在缺失", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格存在缺漏", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格存在缺漏", "inventory.r.value");
    }

    @Test void approximateAmountsKeepThePeriodBinding() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额约达{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额约达{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额约达到人民币{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额约达到人民币{{sales.previous}}", "sales.previous");
    }

    @Test void standaloneApproximationKeepsThePeriodBinding() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额约{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额约{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额约人民币 {{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额约人民币 {{sales.previous}}", "sales.previous", "sales.taxed");
    }

    @Test void unrecognizedAmountLinkFailsClosedInsteadOfSkippingPeriodBinding() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额约莫 {{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额约为 {{sales.taxed}}", "sales.taxed");
    }

    @Test void unsetPriceRequiresEvidenceForTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价未设置", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价未设置", "inventory.p.value");
        checkClaim(snapshot, false, "原料未设置价格", "inventory.p.value");
        checkClaim(snapshot, true, "原料未设置价格", "inventory.r.value");
    }

    @Test void renminbiPrefixKeepsThePeriodBinding() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额为人民币{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额为人民币{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额为：人民币 {{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额为：人民币 {{sales.previous}}", "sales.previous");
    }

    @Test void restrictiveAdverbsKeepThePeriodBinding() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额仅为{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额仅为{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额只有：{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额只有：{{sales.previous}}", "sales.previous");
    }

    @Test void verbAndColonKeepThePeriodBinding() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额为：{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额为：{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额是 : {{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额是 : {{sales.previous}}", "sales.previous");
    }

    @Test void unfilledPriceRequiresEvidenceForTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材未填写单价", "inventory.r.value");
        checkClaim(snapshot, true, "包材未填写单价", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格尚未填写", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格尚未填写", "inventory.r.value");
    }

    @Test void unprovidedPriceRequiresEvidenceForTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材未提供单价", "inventory.r.value");
        checkClaim(snapshot, true, "包材未提供单价", "inventory.p.value");
        checkClaim(snapshot, false, "原料价格尚未提供", "inventory.p.value");
        checkClaim(snapshot, true, "原料价格尚未提供", "inventory.r.value");
    }

    @Test void actualAmountStillRequiresTheStatedPeriod() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额实际为{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, true, "今日销售额实际为{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, false, "上期销售额实际达到{{sales.taxed}}", "sales.previous", "sales.taxed");
        checkClaim(snapshot, true, "上期销售额实际达到{{sales.previous}}", "sales.previous");
    }

    @Test void unrecordedPriceRequiresEvidenceForTheNamedCategory() {
        var snapshot = report("2026-12-20", "2026-12-20", false, false);
        checkClaim(snapshot, false, "包材单价未录入", "inventory.r.value");
        checkClaim(snapshot, true, "包材单价未录入", "inventory.p.value");
        checkClaim(snapshot, false, "原料尚未录入价格", "inventory.p.value");
        checkClaim(snapshot, true, "原料尚未录入价格", "inventory.r.value");
        checkClaim(snapshot, false, "原料和包材价格均尚未录入", "inventory.r.value");
    }

    @Test void currentDayAmountCannotDisplayAPriorValue() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "今日销售额为{{sales.previous}}", "sales.previous");
        checkClaim(snapshot, false, "今天，销售额为{{sales.yoy}}", "sales.yoy");
        checkClaim(snapshot, false, "本期销售额为{{sales.previous}}", "sales.taxed", "sales.previous");
        checkClaim(snapshot, true, "今日销售额为{{sales.taxed}}", "sales.taxed", "sales.previous");
        var yesterday = report("2026-12-19", "2026-12-19", false, true);
        checkClaim(yesterday, false, "昨日销售额为{{sales.lastYear}}", "sales.lastYear");
        checkClaim(yesterday, true, "昨天销售额为{{sales.taxed}}", "sales.taxed");
        checkClaim(snapshot, true, "今日订单为{{sales.orders}}", "sales.orders");
        checkClaim(snapshot, true, "今日销售额较上期增长", "sales.previous");
    }

    @Test void priorAmountMustUseTheMatchingPlaceholderEvenWithExtraRefs() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        String[] refs = {"sales.previous", "profit.previous", "sales.yoy"};
        checkClaim(snapshot, true, "上期销售额为{{sales.previous}}", refs);
        checkClaim(snapshot, false, "上期销售额为{{profit.previous}}", refs);
        checkClaim(snapshot, false, "去年同期销售额为{{sales.previous}}", refs);
        checkClaim(snapshot, false, "上期销售额为{{sales.yoy}}", refs);
        checkClaim(snapshot, false, "上一期，销售额：{{sales.orders}}", "sales.previous");
        checkClaim(snapshot, false, "上期销售额{{sales.previous}}和利润{{sales.previous}}", refs);
        checkClaim(snapshot, true, "上期销售额{{sales.previous}}和利润{{profit.previous}}", refs);
        checkClaim(snapshot, true, "销售额较去年同期增长{{sales.yoy}}", refs);
        checkClaim(snapshot, false, "销售额较去年同期增长{{sales.previous}}", refs);
        checkClaim(snapshot, false, "利润较去年同期增长{{sales.yoy}}", refs);
    }

    @Test void periodEvidenceMustCoverEachNamedMeasure() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "上期利润较低", "sales.previous");
        checkClaim(snapshot, true, "上期利润较低", "profit.previous");
        checkClaim(snapshot, false, "上期销售额较低", "profit.previous");
        checkClaim(snapshot, false, "上期销售额和利润较低", "sales.previous");
        checkClaim(snapshot, true, "上期销售额和利润较低", "sales.previous", "profit.previous");
        checkClaim(snapshot, false, "去年同期毛利率较低", "sales.yoy", "profit.previous");
        checkClaim(snapshot, true, "本期利润较低，去年同期销售额较高", "sales.yoy");
    }

    @Test void priorSalesDoNotSupportOrderCounts() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true);
        checkClaim(snapshot, false, "上期订单较少", "sales.previous");
        checkClaim(snapshot, false, "上期，订单较少", "sales.previous");
        checkClaim(snapshot, false, "上一期订单较少", "sales.orders", "sales.previous");
        checkClaim(snapshot, true, "本期订单较少，上期销售额较低", "sales.orders", "sales.previous");
    }

    @Test void relativeDaysMustMatchTheWholePeriodAtFetchTime() {
        var today = report("2026-12-20", "2026-12-20", false, true);
        var yesterday = report("2026-12-19", "2026-12-19", false, true);
        var week = report("2026-12-14", "2026-12-20", false, true);
        for (var snapshot : List.of(today, yesterday, week)) {
            checkClaim(snapshot, snapshot == yesterday, "昨日订单较少", "sales.orders");
            checkClaim(snapshot, snapshot == today, "今天订单较少", "sales.orders");
            checkClaim(snapshot, true, "本期订单较少", "sales.orders");
            checkClaim(snapshot, false, "上期订单较少", "sales.orders");
            checkClaim(snapshot, true, "上期销售额较低", "sales.previous");
            checkClaim(snapshot, false, "去年同期销售额较低", "sales.previous");
        }
    }

    @Test void eachMissingPriceCategoryNeedsItsOwnReferencedGap() {
        String r = "inventory.r.value", p = "inventory.p.value";
        for (boolean raw : List.of(false, true)) for (boolean pack : List.of(false, true)) {
            var snapshot = report("2026-12-20", "2026-12-20", raw, pack);
            checkClaim(snapshot, false, "部分原料与包材缺单价", r);
            checkClaim(snapshot, !raw && !pack, "原材料和包装材料单价缺失", r, p);
            checkClaim(snapshot, !raw, "原料缺价", r, p);
            checkClaim(snapshot, !pack, "包材缺单价", p);
            checkClaim(snapshot, false, "包材缺单价", r);
        }
    }

    @Test void shortRefsKeepSupportedClaimsAndCountOnlyRejectedOnes() {
        var input = codec.modelInput(report("2026-12-20", "2026-12-20", false, true));
        String rawId = input.ids().entrySet().stream().filter(e -> e.getValue().equals("inventory.r.value"))
                .findFirst().orElseThrow().getKey();
        var parsed = codec.parseModelOutput("""
                {"conclusions":[
                  {"text":"原料缺单价","refs":["%1$s"]},
                  {"text":"包材缺单价","refs":["%1$s"]},
                  {"text":"昨天订单偏少","refs":[]},
                  {"text":"本期应复核库存","refs":[]},
                  {"text":"请及时维护价格","refs":[]}
                ]}
                """.formatted(rawId), input);
        assertEquals(2, parsed.omitted());
        assertEquals(3, parsed.insights().size());
        assertEquals(List.of("inventory.r.value"), parsed.insights().getFirst().refs());
    }

    @Test void storedDailyNarrativesAreCheckedInPreviewAndBody() {
        var snapshot = report("2026-12-20", "2026-12-20", false, true).withInsights(List.of(
                new Insight(InsightKind.NARRATIVE, null, null, "昨日仅有一单业务", List.of("sales.orders")),
                new Insight(InsightKind.NARRATIVE, null, null, "部分原料与包材缺单价", List.of("inventory.r.value")),
                new Insight(InsightKind.NARRATIVE, null, null, "本期订单较少", List.of("sales.orders"))));
        assertEquals("本期订单较少", codec.previewLine(snapshot));
        String body = codec.render(snapshot, true);
        assertFalse(body.contains("昨日仅有"));
        assertFalse(body.contains("包材缺单价"));
        assertTrue(body.contains("本期订单较少"));
    }

    @Test void modelMayOnlySelectExistingMetricReferencesAndEnums(){
        var codec=new OperatingReportCodec(new ObjectMapper());
        var snapshot=new OperatingReportSnapshot(SCHEMA,Status.SUCCESS,"daily","2026-01-01","2026-01-01","2026-01-01",List.of(),
                List.of(new Section("profit","毛利",true,"query",List.of(new Metric("profit","毛利",BigDecimal.TEN,"元",null,null,"query.profit")))),List.of(),null);
        String valid="{\"insights\":[{\"kind\":\"REVIEW_RECORDED_VALUE\",\"metricId\":\"profit\",\"action\":\"REVIEW_PROFIT\"}]}";
        assertEquals(1,codec.parseInsights(valid,snapshot).size());
        for(String text:List.of("毛利率提高百分之五。","销售額增加壹佰元。","增幅½","one hundred dollars","99999元")){
            String invalid="{\"insights\":[{\"kind\":\"REVIEW_RECORDED_VALUE\",\"metricId\":\"profit\",\"action\":\"REVIEW_PROFIT\",\"text\":\""+text+"\"}]}";
            assertThrows(IllegalArgumentException.class,()->codec.parseInsights(invalid,snapshot));
            assertThrows(IllegalArgumentException.class,()->codec.parseInsights(text,snapshot));
        }
        assertThrows(IllegalArgumentException.class,()->codec.parseInsights(valid.replace("profit\"","unknown\""),snapshot));
        assertThrows(IllegalArgumentException.class,()->codec.parseInsights(valid.replace("REVIEW_RECORDED_VALUE","MISSING_VALUE"),snapshot));
    }
    @Test void fullProductGroupsRetainProfitExtremesBeyondPythonDisplayLimit(){
        List<Map<String,Object>> rows=new ArrayList<>();
        for(int i=0;i<200;i++)rows.add(row("p"+i,"100","0"));
        rows.add(row("true-profit-leader","100000","50000"));
        Map<String,Object> payload=OperatingReportGrossMarginQuery.payload(rows,false);
        @SuppressWarnings("unchecked") var rank=(List<Map<String,Object>>)payload.get("rank");
        assertEquals(201,rank.size());
        assertTrue(rank.stream().anyMatch(p->p.get("productTypeId").equals("true-profit-leader")&&new BigDecimal("50000").equals(p.get("grossProfit"))));
    }
    @Test void reportAdapterUsesExactlyTheExistingSalesPresetAggregatePredicateAndExpressions()throws Exception{
        Path path=Path.of("../../python/smartbi/api/sales_preset.py");
        assertTrue(Files.isRegularFile(path),"Canonical Python source must be present");
        String source=Files.readString(path);
        int method=source.indexOf("async def gross_margin(");
        int start=source.indexOf("SELECT soi.product_type_id",method);
        int end=source.indexOf("\"\"\"",start);
        String canonical=source.substring(start,end).replace("$1","?").replace("$2","?").replace("$3","?");
        String expected = OperatingReportGrossMarginQuery.SQL
                .replace("FROM sales_order_items soi", "FROM margin_items soi")
                .replace("0 AS pending_count", "COALESCE(SUM(soi.pending_count), 0) AS pending_count");
        assertEquals(normalize(canonical),normalize(expected));
        assertFalse(OperatingReportGrossMarginQuery.SQL.toLowerCase().contains("limit"));
    }
    @Test void pendingCostMessagesRemainLocalizedThroughFetchAndRendering() {
        var day = java.time.LocalDate.of(2026,12,15);
        var jdbc = mock(JdbcTemplate.class);
        var costs = mock(PendingProductionCost.class);
        var query = new OperatingReportGrossMarginQuery(jdbc, costs);
        var item = row("mixed", "119", "6");
        when(jdbc.queryForList(OperatingReportGrossMarginQuery.SQL, "F006", java.sql.Date.valueOf(day),
                java.sql.Date.valueOf(day))).thenReturn(List.of(item));
        for (String language : List.of("en-US", "it-IT", "zh-CN")) {
            try (var ignored = RequestLocaleContext.bind(language)) {
                String full = switch (language) {
                    case "en-US" -> "Production cost pending on 2 shipment line(s). Gross profit and gross margin percentage are unavailable.";
                    case "it-IT" -> "Costo di produzione in attesa per 2 righe di spedizione. Margine lordo e margine lordo percentuale non disponibili.";
                    default -> "2 条发货明细成本待补，暂无法计算完整毛利和毛利率。";
                };
                for (int lines : List.of(2, 0)) {
                    item.put("pending_count", lines);
                    for (int plans : List.of(0, 3)) {
                        when(costs.countStoppedPlans("F006", day, day)).thenReturn(plans);
                        var result = query.fetch("F006", day, day);
                        assertEquals(lines + plans, result.get("pendingProductionCostCount"));
                        String message = (String) result.get("pendingProductionCostMessage");
                        if (lines > 0) assertTrue(message.startsWith(full), message);
                        if (plans > 0) assertTrue(message.endsWith(PendingProductionCost.message(plans)), message);
                        if (lines + plans == 0) assertNull(message);
                        var snapshot = new OperatingReportAssembler().assemble(new OperatingReportAssembler.Input(
                                "daily",day,day,day.toString(),List.of(),Map.of(),Map.of(),Map.of(),Map.of(),
                                result,result,List.of(),Map.of(),List.of(),Map.of()));
                        var margin = snapshot.sections().stream().filter(s -> s.id().equals("margin")).findFirst().orElseThrow();
                        if (!language.equals("zh-CN")) assertFalse(margin.basis().matches(".*[一-龥。].*"), margin.basis());
                        if (lines > 0) {
                            assertEquals(message, margin.basis());
                            assertTrue(new OperatingReportCodec(new ObjectMapper()).render(snapshot, true).contains(full));
                            for (String id : List.of("margin.profit", "margin.rate", "marginHigh.mixed.rate")) {
                                assertEquals(full, snapshot.sections().stream().flatMap(s -> s.metrics().stream())
                                        .filter(m -> m.id().equals(id)).findFirst().orElseThrow().missingReason());
                            }
                        }
                    }
                }
            }
        }
    }

    @Test void pendingCostsSurviveVisibleScopeRecalculationAndSignalMissingCost() {
        var mixed = row("mixed", "119", "6");
        mixed.put("pending_count", 2);
        mixed.put("costed_revenue", new BigDecimal("20"));
        var payload = OperatingReportGrossMarginQuery.payload(List.of(mixed, row("known","20","6")), false);
        var visible = OperatingReportGrossMarginQuery.withoutProducts(payload, Set.of("known"), Set.of("known"), true);
        assertEquals(2, visible.get("pendingProductionCostCount"));
        var day = java.time.LocalDate.of(2026,12,15);
        var snapshot = new OperatingReportAssembler().assemble(new OperatingReportAssembler.Input(
                "daily",day,day,day.toString(),List.of(),Map.of(),Map.of(),Map.of(),Map.of(),
                visible,visible,List.of(),Map.of(),List.of(),Map.of()));
        Map<String,Metric> metrics = new HashMap<>();
        snapshot.sections().forEach(s -> s.metrics().forEach(v -> metrics.put(v.id(), v)));
        for (String key : List.of("margin.profit","margin.rate","marginHigh.mixed.rate","profitLow.mixed.profit")) {
            assertNull(metrics.get(key).value());
            assertTrue(metrics.get(key).missingReason().contains("成本待补"));
        }
        assertFalse(OperatingReportCodec.signalGaps(metrics).isEmpty());
        var known = OperatingReportGrossMarginQuery.withoutProducts(payload, Set.of("mixed"), Set.of("mixed"), false);
        assertEquals(0, known.get("pendingProductionCostCount"));
        assertEquals(new BigDecimal("14"), ((Map<?,?>) known.get("summary")).get("grossProfit"));
    }

    private Map<String,Object> row(String id,String revenue,String cost){Map<String,Object> row=new HashMap<>();row.put("product_type_id",id);row.put("product_name",id);row.put("revenue",new BigDecimal(revenue));row.put("costed_revenue",new BigDecimal(revenue));row.put("cost",new BigDecimal(cost));row.put("costed_line_count",1);return row;}
    private String normalize(String text){return text.strip().replaceAll("\\s+"," ");}
}
