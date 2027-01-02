package com.cretas.aims.ai.tool.impl.material;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.entity.ProductionPlan;
import com.cretas.aims.entity.ProductionSettlement;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.repository.ProductionSettlementRepository;
import com.cretas.aims.security.FactoryModuleAccess;
import org.springframework.dao.IncorrectResultSizeDataAccessException;
import org.springframework.data.domain.Example;
import org.springframework.data.domain.ExampleMatcher;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

@Component
public class FinishedGoodsReceiptStatusTool extends AbstractBusinessTool {
    public static final String TOOL_NAME = "finished_goods_receipt_status";
    private final ProductionPlanRepository plans;
    private final ProductionSettlementRepository settlements;
    private final FactoryModuleAccess modules;

    public FinishedGoodsReceiptStatusTool(ProductionPlanRepository plans, ProductionSettlementRepository settlements,
                                          FactoryModuleAccess modules) {
        this.plans = plans;
        this.settlements = settlements;
        this.modules = modules;
    }

    @Override public String getToolName() { return TOOL_NAME; }

    @Override public String getDescription() {
        return "查询最近结单的成品入库确认状态。提供生产计划单号时只查该计划；此工具不确认入库。";
    }

    @Override public Map<String, Object> getParametersSchema() {
        return Map.of("type", "object", "properties", Map.of(
                "planNumber", Map.of("type", "string", "description", "生产计划单号；没有明确单号时留空")),
                "required", getRequiredParameters());
    }

    @Override protected List<String> getRequiredParameters() { return List.of(); }
    @Override protected List<String> validateRequiredParams(Map<String, Object> params) {
        if (getString(params, "planNumber", "").isBlank()) return List.of();
        return ReadLookupLiteral.validateIdentifier(params, "planNumber", super.validateRequiredParams(params));
    }
    @Override protected String getParameterQuestion(String paramName) {
        return "要查哪一张成品入库单？请提供对应的生产计划单号。";
    }
    @Override public AccessMode getAccessMode() { return AccessMode.READ; }
    @Override public ActionType getActionType() { return ActionType.READ; }
    @Override public Set<String> getRequiredPermissions() { return Set.of("warehouse:read_write"); }
    @Override public boolean requiresPermission() { return true; }

    @Override protected Map<String, Object> doExecute(String factoryId, Map<String, Object> params,
                                                      Map<String, Object> context) {
        modules.requireForExecution(factoryId, "warehouse");
        String number = getString(params, "planNumber", "").strip();
        if (number.isEmpty()) return recentReceipts(factoryId);
        Optional<ProductionPlan> matchingPlan;
        try {
            matchingPlan = plans.findByFactoryIdAndPlanNumber(factoryId, number);
        } catch (IncorrectResultSizeDataAccessException ambiguous) {
            throw new BusinessException(409, "本厂有多张相同计划单号的生产计划，请在生产结单列表中核对具体记录。");
        }
        return matchingPlan
                .map(plan -> receiptStatus(factoryId, plan))
                .orElseGet(() -> buildSimpleResult("本厂没有找到生产计划「" + number + "」。", Map.of("planNumber", number, "found", false)));
    }

    private Map<String, Object> recentReceipts(String factoryId) {
        var probe = new ProductionSettlement();
        probe.setFactoryId(factoryId);
        // Ignore entity defaults so manual entries and all posting states are included.
        var matcher = ExampleMatcher.matching().withIgnorePaths(
                "manualOverride", "actualSemiFinishedQuantity", "postingStatus");
        var page = PageRequest.of(0, 10, Sort.by(Sort.Direction.DESC, "settledAt", "id"));
        var recent = settlements.findAll(Example.of(probe, matcher), page).getContent();
        if (recent.isEmpty()) return buildSimpleResult("本厂暂无成品入库结单记录。", List.of());

        var message = new StringBuilder("最近结单的成品入库状态（生产计划单号）：");
        var rows = new ArrayList<Map<String, String>>();
        for (var row : recent) {
            message.append("\n").append(row.getPlanNumber()).append("：").append(statusText(row.getPostingStatus()));
            rows.add(Map.of("planNumber", row.getPlanNumber(), "postingStatus", row.getPostingStatus()));
        }
        return buildSimpleResult(message.toString(), rows);
    }

    private Map<String, Object> receiptStatus(String factoryId, ProductionPlan plan) {
        var settlement = settlements.findByFactoryIdAndProductionPlanIdAndDeletedAtIsNull(factoryId, plan.getId());
        String status = settlement.map(ProductionSettlement::getPostingStatus).orElse("");
        return buildSimpleResult("生产计划「" + plan.getPlanNumber() + "」" + statusText(status) + "。",
                Map.of("planNumber", plan.getPlanNumber(), "found", settlement.isPresent(), "postingStatus", status));
    }

    private String statusText(String status) {
        return switch (status) {
            case "PENDING_WAREHOUSE_RECEIPT" -> "待仓库确认入库";
            case "POSTED", "POSTED_WITH_TOLERANCE" -> "已完成入库过账";
            case "PENDING_CLEARING" -> "仓库已确认收货，入库差异待清";
            case "" -> "没有可用的入库状态记录";
            default -> "结单状态为 " + status + "，请在生产结单详情核对入库进度";
        };
    }
}
