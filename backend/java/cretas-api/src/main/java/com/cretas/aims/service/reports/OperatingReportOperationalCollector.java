package com.cretas.aims.service.reports;

import com.cretas.aims.client.BlacklakeMetricClient;
import com.cretas.aims.entity.EquipmentAlert;
import com.cretas.aims.entity.ProductionBatch;
import com.cretas.aims.entity.QualityInspection;
import com.cretas.aims.entity.enums.AlertStatus;
import com.cretas.aims.entity.enums.DeviceAlertLevel;
import com.cretas.aims.entity.enums.ProductionBatchStatus;
import com.cretas.aims.entity.enums.PurchaseOrderStatus;
import com.cretas.aims.entity.inventory.PurchaseOrder;
import com.cretas.aims.repository.EquipmentAlertRepository;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.QualityInspectionRepository;
import com.cretas.aims.repository.inventory.PurchaseOrderRepository;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import com.cretas.aims.service.integration.ExternalSystem;
import com.cretas.aims.service.reports.OperatingReportSnapshot.Metric;
import com.cretas.aims.service.reports.OperatingReportSnapshot.Section;
import com.cretas.aims.service.reports.OperatingReportSnapshot.SourceReceipt;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Component;

import java.io.IOException;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * P2 operating-v2 operational domain collector (strictly non-monetary, tenant-scoped).
 * Preserves null when observations/denominators are absent — never fabricates zero.
 */
@Slf4j
@Component
public class OperatingReportOperationalCollector {
    private static final String BLACKLAKE_UNAVAILABLE = "本厂生产数据来自黑湖，本次未能读取黑湖快照，不以本系统空表或 0 替代";
    private static final Set<PurchaseOrderStatus> PO_COMPLETED = Set.of(
            PurchaseOrderStatus.COMPLETED, PurchaseOrderStatus.CLOSED);
    private static final Set<PurchaseOrderStatus> PO_EXCLUDED = Set.of(
            PurchaseOrderStatus.CANCELLED, PurchaseOrderStatus.FINANCE_REJECTED);
    private static final Set<String> QC_FAIL = Set.of("FAIL", "FAILED", "UNQUALIFIED");
    private static final Set<AlertStatus> ALERT_OPEN = Set.of(AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED);

    @Autowired(required = false)
    private ProductionBatchRepository productionBatches;

    @Autowired(required = false)
    private QualityInspectionRepository qualityInspections;

    @Autowired(required = false)
    private PurchaseOrderRepository purchaseOrders;

    @Autowired(required = false)
    private EquipmentAlertRepository equipmentAlerts;

    @Autowired(required = false)
    private ExternalIntegrationService externalIntegrationService;

    @Autowired(required = false)
    private BlacklakeMetricClient blacklakeMetricClient;

    public record Result(List<Section> sections, List<SourceReceipt> receipts) { }

    public Result collect(String factoryId, LocalDate start, LocalDate end) {
        LocalDateTime from = start.atStartOfDay();
        LocalDateTime until = end.plusDays(1).atStartOfDay().minusNanos(1);
        String now = OffsetDateTime.now().toString();
        List<Section> sections = new ArrayList<>();
        List<SourceReceipt> receipts = new ArrayList<>();

        boolean blacklake = externalIntegrationService != null
                && externalIntegrationService.hasActiveIntegration(factoryId, ExternalSystem.BLACKLAKE);
        if (blacklake) {
            collectBlacklakeProductionAndQuality(factoryId, start, end, now, sections, receipts);
        } else {
            sections.add(productionSection(factoryId, from, until));
            receipts.add(new SourceReceipt("production-batches/summary", now, start + ".." + end));

            sections.add(qualitySection(factoryId, start, end));
            receipts.add(new SourceReceipt("quality-inspections/summary", now, start + ".." + end));
        }

        sections.add(procurementSection(factoryId, start, end));
        receipts.add(new SourceReceipt("purchase-orders/summary", now, start + ".." + end + " non-monetary counts"));

        sections.add(equipmentSection(factoryId, from, until));
        receipts.add(new SourceReceipt("equipment-alerts/summary", now, start + ".." + end));

        return new Result(List.copyOf(sections), List.copyOf(receipts));
    }

    private void collectBlacklakeProductionAndQuality(String factoryId, LocalDate start, LocalDate end,
                                                      String now, List<Section> sections,
                                                      List<SourceReceipt> receipts) {
        try {
            if (blacklakeMetricClient == null) {
                throw new IOException("blacklake metric client unavailable");
            }
            BlacklakeMetricClient.OperationalSummary s =
                    blacklakeMetricClient.operationalSummary(factoryId, start, end);
            String prodBasis = "来源：黑湖"
                    + (s.collectedAt() != null ? " · 采集于 " + s.collectedAt() : "")
                    + (s.stale() ? "（快照超过36小时）" : "")
                    + "；按计量单位分别汇总良品量，不跨单位相加。";
            List<Metric> prodMetrics = new ArrayList<>();
            prodMetrics.add(metric("production.blacklake.reports", "黑湖报工笔数",
                    BigDecimal.valueOf(s.reportCount()), "笔", null, null, "blacklake.reportCount"));
            prodMetrics.add(metric("production.blacklake.days", "有报工天数",
                    BigDecimal.valueOf(s.reportDays()), "天", null, null, "blacklake.reportDays"));
            prodMetrics.add(metric("production.blacklake.processes", "涉及工序数",
                    BigDecimal.valueOf(s.processCount()), "道", null, null, "blacklake.processCount"));
            prodMetrics.add(metric("production.blacklake.products", "涉及产品数",
                    BigDecimal.valueOf(s.productCount()), "种", null, null, "blacklake.productCount"));
            int limit = Math.min(4, s.unitTotals().size());
            for (int i = 0; i < limit; i++) {
                var ut = s.unitTotals().get(i);
                prodMetrics.add(metric("production.blacklake.good." + i,
                        "黑湖良品总量（" + ut.unit() + "）", ut.goodQty(), ut.unit(),
                        "期间内无该单位良品记录", null, "blacklake.unitTotals[" + ut.unit() + "].goodQty"));
            }
            sections.add(new Section("production", "生产执行（黑湖报工）", false, prodBasis, List.copyOf(prodMetrics)));

            String defectRateMissing = s.rowCount() == 0
                    ? "期间内黑湖无报工记录"
                    : "多计量单位混合含不良，不支持跨单位合并计算不良率";
            sections.add(new Section("quality", "质量检验与食安（黑湖报工不良）", false,
                    "来源：黑湖各工序报工不良统计（不区分缺陷分类与质检单状态）；无报工或多单位混合含不良时不良率保持空值。",
                    List.of(
                            metric("quality.blacklake.reports", "黑湖报工总笔数",
                                    BigDecimal.valueOf(s.reportCount()), "笔", null, null, "blacklake.reportCount"),
                            metric("quality.blacklake.defectItems", "有不良工序项数",
                                    BigDecimal.valueOf(s.nonzeroDefectRows()), "项", null, null, "blacklake.nonzeroDefectRows"),
                            metric("quality.blacklake.defectRate", "黑湖报工不良率",
                                    s.defectRatePct(), "%", defectRateMissing, null, "blacklake.defectRatePct")
                    )));
            receipts.add(new SourceReceipt("blacklake/operational-summary",
                    s.collectedAt() != null ? s.collectedAt() : now, start + ".." + end));
        } catch (Exception e) {
            log.warn("黑湖经营报告快照读取失败 factory={} {}~{}: {}", factoryId, start, end, e.getMessage());
            // B476 fail-closed: never fall back to empty local ERP tables or fabricate zero.
            sections.add(new Section("production", "生产执行（黑湖报工）", false, BLACKLAKE_UNAVAILABLE, List.of(
                    metric("production.blacklake.reports", "黑湖报工笔数", null, "笔", BLACKLAKE_UNAVAILABLE, null, "blacklake.reportCount"),
                    metric("production.blacklake.days", "有报工天数", null, "天", BLACKLAKE_UNAVAILABLE, null, "blacklake.reportDays"),
                    metric("production.blacklake.processes", "涉及工序数", null, "道", BLACKLAKE_UNAVAILABLE, null, "blacklake.processCount"),
                    metric("production.blacklake.products", "涉及产品数", null, "种", BLACKLAKE_UNAVAILABLE, null, "blacklake.productCount"))));
            sections.add(new Section("quality", "质量检验与食安（黑湖报工不良）", false, BLACKLAKE_UNAVAILABLE, List.of(
                    metric("quality.blacklake.reports", "黑湖报工总笔数", null, "笔", BLACKLAKE_UNAVAILABLE, null, "blacklake.reportCount"),
                    metric("quality.blacklake.defectItems", "有不良工序项数", null, "项", BLACKLAKE_UNAVAILABLE, null, "blacklake.nonzeroDefectRows"),
                    metric("quality.blacklake.defectRate", "黑湖报工不良率", null, "%", BLACKLAKE_UNAVAILABLE, null, "blacklake.defectRatePct"))));
            receipts.add(new SourceReceipt("blacklake/operational-summary", now, start + ".." + end + " unavailable"));
        }
    }

    private Section productionSection(String factoryId, LocalDateTime from, LocalDateTime until) {
        if (productionBatches == null) {
            return new Section("production", "生产执行与出成率", false, "生产批次数据源未启用", List.of(
                    metric("production.batches", "生产批次数", null, "批", "生产批次数据源未启用", null, "production-batches.total"),
                    metric("production.completed", "已完成批次数", null, "批", "生产批次数据源未启用", null, "production-batches.completed"),
                    metric("production.completionRate", "批次完工率", null, "%", "生产批次数据源未启用", null, "production-batches.completionRate"),
                    metric("production.avgYield", "平均出成率", null, "%", "生产批次数据源未启用", null, "production-batches.avgYield")));
        }
        List<ProductionBatch> rows = productionBatches.findByFactoryIdAndCreatedAtBetween(factoryId, from, until);
        long total = rows.size();
        long completed = rows.stream().filter(b -> b.getStatus() == ProductionBatchStatus.COMPLETED).count();
        List<BigDecimal> yields = rows.stream()
                .map(ProductionBatch::getYieldRate)
                .filter(y -> y != null && y.signum() > 0)
                .toList();
        BigDecimal completionRate = percentage(OperatingReportAssembler.ratio(
                BigDecimal.valueOf(completed), BigDecimal.valueOf(total)));
        BigDecimal avgYield = yields.isEmpty() ? null : yields.stream()
                .reduce(BigDecimal.ZERO, BigDecimal::add)
                .divide(BigDecimal.valueOf(yields.size()), 4, RoundingMode.HALF_UP);
        BigDecimal yieldCoverage = total == 0 ? null : OperatingReportAssembler.ratio(
                BigDecimal.valueOf(yields.size()), BigDecimal.valueOf(total));
        return new Section("production", "生产执行与出成率", false,
                "按期间内创建且未删除的生产批次统计；无批次或无有效出成率时保持空值。", List.of(
                metric("production.batches", "生产批次数", BigDecimal.valueOf(total), "批", null, null, "production-batches.total"),
                metric("production.completed", "已完成批次数", BigDecimal.valueOf(completed), "批", null, null, "production-batches.completed"),
                metric("production.completionRate", "批次完工率", completionRate, "%",
                        completionRate == null ? "期间内无生产批次" : null, null, "production-batches.completionRate"),
                metric("production.avgYield", "平均出成率", avgYield, "%",
                        avgYield == null ? "期间内无有效出成率记录" : null, yieldCoverage, "production-batches.avgYield")));
    }

    private Section qualitySection(String factoryId, LocalDate start, LocalDate end) {
        if (qualityInspections == null) {
            return new Section("quality", "质量检验与食安", false, "质检数据源未启用", List.of(
                    metric("quality.inspections", "质检总次数", null, "次", "质检数据源未启用", null, "quality-inspections.total"),
                    metric("quality.passed", "质检合格次数", null, "次", "质检数据源未启用", null, "quality-inspections.passed"),
                    metric("quality.failed", "质检不合格次数", null, "次", "质检数据源未启用", null, "quality-inspections.failed"),
                    metric("quality.passRate", "质检合格率", null, "%", "质检数据源未启用", null, "quality-inspections.passRate")));
        }
        List<QualityInspection> rows = qualityInspections
                .searchForAdminList(factoryId, null, null, start, end, null, List.of(), Pageable.unpaged())
                .getContent();
        long total = rows.size();
        long passed = rows.stream().filter(q -> "PASS".equals(norm(q.getResult()))).count();
        long failed = rows.stream().filter(q -> QC_FAIL.contains(norm(q.getResult()))).count();
        BigDecimal passRate = percentage(OperatingReportAssembler.ratio(
                BigDecimal.valueOf(passed), BigDecimal.valueOf(total)));
        return new Section("quality", "质量检验与食安", false,
                "按检验日期统计未删除的质检记录；无质检记录时合格率保持空值。", List.of(
                metric("quality.inspections", "质检总次数", BigDecimal.valueOf(total), "次", null, null, "quality-inspections.total"),
                metric("quality.passed", "质检合格次数", BigDecimal.valueOf(passed), "次", null, null, "quality-inspections.passed"),
                metric("quality.failed", "质检不合格次数", BigDecimal.valueOf(failed), "次", null, null, "quality-inspections.failed"),
                metric("quality.passRate", "质检合格率", passRate, "%",
                        passRate == null ? "期间内无质检记录" : null, null, "quality-inspections.passRate")));
    }

    private Section procurementSection(String factoryId, LocalDate start, LocalDate end) {
        if (purchaseOrders == null) {
            return new Section("procurement", "采购履约概览", false, "采购订单数据源未启用", List.of(
                    metric("procurement.orders", "采购单总数", null, "单", "采购订单数据源未启用", null, "purchase-orders.total"),
                    metric("procurement.completed", "采购已完成单数", null, "单", "采购订单数据源未启用", null, "purchase-orders.completed"),
                    metric("procurement.open", "采购待闭环单数", null, "单", "采购订单数据源未启用", null, "purchase-orders.open")));
        }
        List<PurchaseOrder> rows = purchaseOrders
                .searchListPage(factoryId, null, null, "", start, end, Pageable.unpaged())
                .getContent();
        long total = rows.size();
        long completed = rows.stream().filter(po -> PO_COMPLETED.contains(po.getStatus())).count();
        long open = rows.stream()
                .filter(po -> po.getStatus() != null && !PO_COMPLETED.contains(po.getStatus()) && !PO_EXCLUDED.contains(po.getStatus()))
                .count();
        return new Section("procurement", "采购履约概览", false,
                "按订单日期统计非金额履约单数（不含敏感采购价，不受价格权限遮挡影响）。", List.of(
                metric("procurement.orders", "采购单总数", BigDecimal.valueOf(total), "单", null, null, "purchase-orders.total"),
                metric("procurement.completed", "采购已完成单数", BigDecimal.valueOf(completed), "单", null, null, "purchase-orders.completed"),
                metric("procurement.open", "采购待闭环单数", BigDecimal.valueOf(open), "单", null, null, "purchase-orders.open")));
    }

    private Section equipmentSection(String factoryId, LocalDateTime from, LocalDateTime until) {
        if (equipmentAlerts == null) {
            return new Section("equipment", "设备与冷链告警", false, "设备告警数据源未启用", List.of(
                    metric("equipment.alerts", "设备告警总数", null, "条", "设备告警数据源未启用", null, "equipment-alerts.total"),
                    metric("equipment.active", "未解决设备告警数", null, "条", "设备告警数据源未启用", null, "equipment-alerts.active"),
                    metric("equipment.critical", "严重级告警数", null, "条", "设备告警数据源未启用", null, "equipment-alerts.critical")));
        }
        List<EquipmentAlert> all = equipmentAlerts.findByFactoryIdOrderByTriggeredAtDesc(factoryId);
        List<EquipmentAlert> rows = all.stream()
                .filter(a -> a.getTriggeredAt() != null && !a.getTriggeredAt().isBefore(from) && !a.getTriggeredAt().isAfter(until))
                .toList();
        long total = rows.size();
        long active = rows.stream().filter(a -> ALERT_OPEN.contains(a.getStatus())).count();
        long critical = rows.stream().filter(a -> a.getLevel() == DeviceAlertLevel.CRITICAL).count();
        return new Section("equipment", "设备与冷链告警", false,
                "按触发时间统计期间内设备与冷链告警（含未解决与严重级别计数）。", List.of(
                metric("equipment.alerts", "设备告警总数", BigDecimal.valueOf(total), "条", null, null, "equipment-alerts.total"),
                metric("equipment.active", "未解决设备告警数", BigDecimal.valueOf(active), "条", null, null, "equipment-alerts.active"),
                metric("equipment.critical", "严重级告警数", BigDecimal.valueOf(critical), "条", null, null, "equipment-alerts.critical")));
    }

    private static Metric metric(String id, String label, BigDecimal value, String unit,
                                 String missing, BigDecimal coverage, String path) {
        return new Metric(id, label, value, unit, value == null ? missing : null, coverage, path);
    }

    private static BigDecimal percentage(BigDecimal ratio) {
        return ratio == null ? null : ratio.multiply(BigDecimal.valueOf(100));
    }

    private static String norm(String raw) {
        return raw == null ? "" : raw.trim().toUpperCase(Locale.ROOT);
    }
}
