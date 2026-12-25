package com.cretas.aims.service.execution;

import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.ai.tool.ToolRegistry;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.entity.config.AIIntentConfig;
import com.cretas.aims.service.AIIntentService;
import com.cretas.aims.service.intent.FrontlineAiWriteGrantService;
import com.cretas.aims.service.intent.FrontlineReadAudience;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/** Builds truthful, read-only next questions for the factory SSE result. */
@Service
public class FactoryFollowUpService {

    private static final List<Candidate> INVENTORY_READS = List.of(
            new Candidate("MATERIAL_TODAY_RECEIVING_QUERY", "今日待收货", "查询今日待收货清单"),
            new Candidate("MATERIAL_LOW_STOCK_ALERT", "查看低库存", "查询低库存原材料预警"),
            new Candidate("MATERIAL_EXPIRING_ALERT", "查看临期原料", "查询未来7天即将过期的原材料"));
    private static final List<Candidate> QUALITY_READS = List.of(
            new Candidate("QUALITY_CHECK_QUERY", "查看质检记录", "查询质检记录"),
            new Candidate("RECEIVE_QUALITY_CHECK_TODAY", "今日待质检", "查询今天待质检的批次"),
            new Candidate("QUALITY_STATS", "本月质检统计", "查询本月质检统计"));

    private static final Map<String, List<Candidate>> BY_COMPLETED_INTENT = Map.ofEntries(
            Map.entry("WORK_PROCESS_TASK_START", List.of(
                    new Candidate("PROCESS_TASK_QUERY", "我的工序任务", "查询今天我的工序任务"))),
            Map.entry("WORK_PROCESS_TASK_COMPLETE", List.of(
                    new Candidate("PROCESS_TASK_QUERY", "我的工序任务", "查询今天我的工序任务"))),
            Map.entry("MATERIAL_BATCH_USE", List.of(
                    new Candidate("MATERIAL_BATCH_QUERY", "查询原料库存", "查询原材料库存"),
                    new Candidate("MATERIAL_TODAY_RECEIVING_QUERY", "查询今日待收货", "查询今日待收货清单"))),
            Map.entry("MATERIAL_BATCH_CONSUME", INVENTORY_READS),
            Map.entry("QUALITY_CHECK_CREATE", QUALITY_READS),
            Map.entry("QUALITY_DEFECT_RECORD", QUALITY_READS),
            Map.entry("MATERIAL_BATCH_QUERY", INVENTORY_READS),
            Map.entry("MATERIAL_TODAY_RECEIVING_QUERY", List.of(
                    new Candidate("MATERIAL_BATCH_QUERY", "查看原料库存", "查询原材料库存"),
                    new Candidate("MATERIAL_LOW_STOCK_ALERT", "查看低库存", "查询低库存原材料预警"))),
            Map.entry("QUALITY_CHECK_QUERY", QUALITY_READS),
            Map.entry("QUALITY_STATS", QUALITY_READS),
            Map.entry("RECEIVE_QUALITY_CHECK_TODAY", QUALITY_READS),
            // P2.4: SmartBI & Blacklake operational follow-up chains (strictly read-only, permission-filtered).
            Map.entry("REPORT_PRODUCTION", List.of(
                    new Candidate("PROCESS_TASK_ANALYSIS", "看各工序产量", "最近一周各工序产量怎么样？"),
                    new Candidate("REPORT_BATCH_YIELD_RANK", "看出成率排行", "查询近期批次出成率排行"),
                    new Candidate("REPORT_FINISHED_GOODS_STOCK", "看成品入库", "查询近期成品入库情况"))),
            Map.entry("PROCESS_TASK_ANALYSIS", List.of(
                    new Candidate("PROCESS_TASK_QUERY", "看工序任务进度", "查询当前工序任务进度"),
                    new Candidate("PROCESS_COST_RANK_QUERY", "看工序人工成本", "哪道工序人工成本最高？"),
                    new Candidate("REPORT_BATCH_YIELD_RANK", "看出成率排行", "查询近期批次出成率排行"))),
            Map.entry("PROCESS_TASK_QUERY", List.of(
                    new Candidate("PROCESS_TASK_ANALYSIS", "看各工序产量", "最近一周各工序产量怎么样？"),
                    new Candidate("PRODUCTION_PLAN_OPEN_LIST", "看未完工工单", "查询当前未完工生产工单"),
                    new Candidate("OUTSOURCE_TASK_QUERY", "看委外加工进展", "查询委外加工任务进度"))),
            Map.entry("PRODUCTION_PROGRESS_DASHBOARD", List.of(
                    new Candidate("PRODUCTION_PLAN_OPEN_LIST", "看未完工工单", "查询当前未完工生产工单"),
                    new Candidate("PROCESS_TASK_QUERY", "看工序任务进度", "查询当前工序任务进度"),
                    new Candidate("REPORT_PRODUCTION", "看近期产量", "查询最近一周产量汇总"))),
            Map.entry("PRODUCTION_PLAN_OPEN_LIST", List.of(
                    new Candidate("PROCESS_TASK_QUERY", "看工序任务进度", "查询当前工序任务进度"),
                    new Candidate("PURCHASE_REQUIREMENT_QUERY", "看缺料需求", "查询采购需求与待下单缺料"),
                    new Candidate("OUTSOURCE_TASK_QUERY", "看委外加工进展", "查询委外加工任务进度"))),
            Map.entry("REPORT_BATCH_YIELD_RANK", List.of(
                    new Candidate("PROCESS_COST_RANK_QUERY", "看工序人工成本", "哪道工序人工成本最高？"),
                    new Candidate("BATCH_CONSUMPTION_QUERY", "看领料与BOM偏差", "查询近期生产领料与BOM对比"),
                    new Candidate("REPORT_PRODUCTION", "看各工序产量", "最近一周各工序产量怎么样？"))),
            Map.entry("REPORT_FINISHED_GOODS_STOCK", List.of(
                    new Candidate("REPORT_INVENTORY", "看分仓库存", "现在各仓库库存情况怎么样？"),
                    new Candidate("STOCK_ALERT", "看库存预警", "查询当前负库存和低库存预警"),
                    new Candidate("ORDER_LIST", "看销售订单", "查询近期销售订单履约情况"))),
            Map.entry("REPORT_INVENTORY", List.of(
                    new Candidate("STOCK_ALERT", "看负库存预警", "查询当前负库存和低库存预警"),
                    new Candidate("INVENTORY_INBOUND_PERIOD_SUMMARY", "看近期出入库", "查询近期出入库流水汇总"),
                    new Candidate("PURCHASE_REQUIREMENT_QUERY", "看采购缺料需求", "查询采购需求与待下单缺料"))),
            Map.entry("INVENTORY_INBOUND_PERIOD_SUMMARY", List.of(
                    new Candidate("REPORT_INVENTORY", "看当前分仓库存", "现在各仓库库存情况怎么样？"),
                    new Candidate("REPORT_FINISHED_GOODS_STOCK", "看成品入库汇总", "查询近期成品入库情况"),
                    new Candidate("STOCK_ALERT", "看库存预警", "查询当前负库存和低库存预警"))),
            Map.entry("STOCK_ALERT", List.of(
                    new Candidate("REPORT_INVENTORY", "看分仓库存", "现在各仓库库存情况怎么样？"),
                    new Candidate("PURCHASE_REQUIREMENT_QUERY", "看缺料需求", "查询采购需求与待下单缺料"),
                    new Candidate("INVENTORY_INBOUND_PERIOD_SUMMARY", "看近期出入库", "查询近期出入库流水汇总"))),
            Map.entry("BOM_RECIPE_QUERY", List.of(
                    new Candidate("BATCH_CONSUMPTION_QUERY", "看实领与偏差", "查询近期生产领料与BOM对比"),
                    new Candidate("REPORT_BATCH_YIELD_RANK", "看出成率排行", "查询近期批次出成率排行"),
                    new Candidate("REPORT_INVENTORY", "看分仓库存", "现在各仓库库存情况怎么样？"))),
            Map.entry("BATCH_CONSUMPTION_QUERY", List.of(
                    new Candidate("BOM_RECIPE_QUERY", "看标准BOM配方", "查询标准BOM配方"),
                    new Candidate("REPORT_BATCH_YIELD_RANK", "看出成率排行", "查询近期批次出成率排行"),
                    new Candidate("STOCK_ALERT", "看库存预警", "查询当前负库存和低库存预警"))),
            Map.entry("PURCHASE_ORDER_LIST", List.of(
                    new Candidate("PURCHASE_REQUIREMENT_QUERY", "看采购缺料需求", "查询采购需求与待下单缺料"),
                    new Candidate("ACCOUNTS_PAYABLE_QUERY", "看应付供应商", "我们欠供应商多少钱？"),
                    new Candidate("OUTSOURCE_TASK_QUERY", "看委外加工进展", "查询委外加工任务进度"))),
            Map.entry("PURCHASE_REQUIREMENT_QUERY", List.of(
                    new Candidate("PURCHASE_ORDER_LIST", "看已下单采购单", "查询采购订单进度"),
                    new Candidate("REPORT_INVENTORY", "看当前分仓库存", "现在各仓库库存情况怎么样？"),
                    new Candidate("PRODUCTION_PLAN_OPEN_LIST", "看未完工工单", "查询当前未完工生产工单"))),
            Map.entry("OUTSOURCE_TASK_QUERY", List.of(
                    new Candidate("PRODUCTION_PLAN_OPEN_LIST", "看未完工工单", "查询当前未完工生产工单"),
                    new Candidate("ACCOUNTS_PAYABLE_QUERY", "看应付供应商", "我们欠供应商多少钱？"),
                    new Candidate("PROCESS_TASK_QUERY", "看工序任务进度", "查询当前工序任务进度"))),
            Map.entry("ORDER_LIST", List.of(
                    new Candidate("PRODUCTION_DELIVERY_WARN_QUERY", "看逾期销售单", "查询销售逾期与交付风险"),
                    new Candidate("FINANCE_INVOICE_STATUS", "看开票进度", "查询待开票与开票流水情况"),
                    new Candidate("ACCOUNTS_RECEIVABLE_AGING", "看客户应收", "客户应收与待开票情况怎么样？"))),
            Map.entry("PRODUCTION_DELIVERY_WARN_QUERY", List.of(
                    new Candidate("FINANCE_INVOICE_STATUS", "看开票进度", "查询待开票与开票流水情况"),
                    new Candidate("PRODUCTION_PLAN_OPEN_LIST", "看未完工工单", "查询当前未完工生产工单"),
                    new Candidate("REPORT_FINISHED_GOODS_STOCK", "看成品入库", "查询近期成品入库情况"))),
            Map.entry("FINANCE_INVOICE_STATUS", List.of(
                    new Candidate("ACCOUNTS_RECEIVABLE_AGING", "看客户应收账龄", "客户应收与待开票情况怎么样？"),
                    new Candidate("CUSTOMER_RECEIPT_QUERY", "看收款单与回款", "查询客户收款单与逾期应收单"),
                    new Candidate("PRODUCTION_DELIVERY_WARN_QUERY", "看逾期销售单", "查询销售逾期与交付风险"))),
            Map.entry("ACCOUNTS_RECEIVABLE_AGING", List.of(
                    new Candidate("CUSTOMER_RECEIPT_QUERY", "看收款单与回款", "查询客户收款单与逾期应收单"),
                    new Candidate("FINANCE_INVOICE_STATUS", "看开票进度", "查询待开票与开票流水情况"),
                    new Candidate("ACCOUNTS_PAYABLE_QUERY", "看应付供应商", "我们欠供应商多少钱？"))),
            Map.entry("CUSTOMER_RECEIPT_QUERY", List.of(
                    new Candidate("ACCOUNTS_RECEIVABLE_AGING", "看客户应收汇总", "客户应收与待开票情况怎么样？"),
                    new Candidate("FINANCE_INVOICE_STATUS", "看开票进度", "查询待开票与开票流水情况"),
                    new Candidate("ACCOUNTS_PAYABLE_QUERY", "看应付供应商", "我们欠供应商多少钱？"))),
            Map.entry("ACCOUNTS_PAYABLE_QUERY", List.of(
                    new Candidate("PURCHASE_ORDER_LIST", "看采购订单进度", "查询采购订单进度"),
                    new Candidate("ACCOUNTS_RECEIVABLE_AGING", "看客户应收", "客户应收与待开票情况怎么样？"),
                    new Candidate("OUTSOURCE_TASK_QUERY", "看委外加工进展", "查询委外加工任务进度"))),
            Map.entry("COST_QUERY", List.of(
                    new Candidate("PROCESS_COST_RANK_QUERY", "看工序人工排行", "哪道工序人工成本最高？"),
                    new Candidate("REPORT_BATCH_YIELD_RANK", "看出成率排行", "查询近期批次出成率排行"),
                    new Candidate("BATCH_CONSUMPTION_QUERY", "看领料与BOM偏差", "查询近期生产领料与BOM对比"))),
            Map.entry("PROCESS_COST_RANK_QUERY", List.of(
                    new Candidate("PROCESS_TASK_ANALYSIS", "看各工序产量", "最近一周各工序产量怎么样？"),
                    new Candidate("REPORT_BATCH_YIELD_RANK", "看出成率排行", "查询近期批次出成率排行"),
                    new Candidate("PROCESS_TASK_QUERY", "看工序任务进度", "查询当前工序任务进度"))),
            Map.entry("REPORT_DASHBOARD_OVERVIEW", List.of(
                    new Candidate("PRODUCTION_DELIVERY_WARN_QUERY", "看逾期销售单", "查询销售逾期与交付风险"),
                    new Candidate("STOCK_ALERT", "看负库存异常", "查询当前负库存和低库存预警"),
                    new Candidate("FINANCE_INVOICE_STATUS", "看开票进度", "查询待开票与开票流水情况"))),
            Map.entry("PARTNER_PRICE_QUERY", List.of(
                    new Candidate("ORDER_LIST", "看销售订单", "查询近期销售订单履约情况"),
                    new Candidate("PURCHASE_ORDER_LIST", "看采购订单", "查询采购订单进度"),
                    new Candidate("ACCOUNTS_RECEIVABLE_AGING", "看客户应收", "客户应收与待开票情况怎么样？"))));

    private final AIIntentService aiIntentService;
    private final FrontlineAiWriteGrantService frontlineWriteGrants;
    private final ToolRegistry toolRegistry;
    private final IntentPermissionGate intentPermissionGate;
    private final BusinessTypeGate businessTypeGate;
    private final ToolPermissionChain toolPermissionChain;

    @org.springframework.beans.factory.annotation.Autowired
    public FactoryFollowUpService(AIIntentService aiIntentService,
                                  FrontlineAiWriteGrantService frontlineWriteGrants,
                                  ToolRegistry toolRegistry,
                                  IntentPermissionGate intentPermissionGate,
                                  BusinessTypeGate businessTypeGate,
                                  ToolPermissionChain toolPermissionChain) {
        this.aiIntentService = aiIntentService;
        this.frontlineWriteGrants = frontlineWriteGrants;
        this.toolRegistry = toolRegistry;
        this.intentPermissionGate = intentPermissionGate;
        this.businessTypeGate = businessTypeGate;
        this.toolPermissionChain = toolPermissionChain;
    }

    public List<IntentExecuteResponse.FollowUpSuggestion> suggest(
            String factoryId, Long userId, String userRole, AIIntentConfig completedIntent, String status) {
        if (completedIntent == null || userId == null || userRole == null || factoryId == null
                || !"FACTORY".equalsIgnoreCase(businessTypeGate.resolveDomain(factoryId))
                || !("COMPLETED".equals(status) || "SUCCESS".equals(status))) {
            return List.of();
        }
        if (BY_COMPLETED_INTENT.get(completedIntent.getIntentCode()) == null) {
            return List.of();
        }

        Map<String, IntentExecuteResponse.FollowUpSuggestion> unique = new LinkedHashMap<>();
        for (Candidate candidate : BY_COMPLETED_INTENT.getOrDefault(completedIntent.getIntentCode(), List.of())) {
            if (candidate.intentCode().equals(completedIntent.getIntentCode())) {
                continue;
            }
            if (!FrontlineReadAudience.offeredTo(candidate.intentCode(), userRole)) {
                continue;
            }
            Optional<AIIntentConfig> target = aiIntentService.getIntentByCode(factoryId, candidate.intentCode());
            if (target.isEmpty() || !Boolean.TRUE.equals(target.get().getIsActive())
                    || !toolRegistry.isToolEnabledForFactory(factoryId, target.get().getToolName())
                    || !permissionAllowed(factoryId, userId, target.get(), userRole)
                    || businessTypeGate.check(factoryId, target.get()).isPresent()) {
                continue;
            }
            AIIntentConfig targetIntent = target.get();
            if (frontlineWriteGrants.isWrite(executor(targetIntent.getToolName()).orElse(null), targetIntent)) {
                continue;
            }
            if (targetIntent.getToolName() == null || executor(targetIntent.getToolName()).isEmpty()) {
                continue;
            }
            unique.put(candidate.intentCode(), IntentExecuteResponse.FollowUpSuggestion.builder()
                    .label(candidate.label()).question(candidate.question()).intentCode(candidate.intentCode()).build());
            if (unique.size() == 3) break;
        }
        return List.copyOf(unique.values());
    }

    private boolean permissionAllowed(String factoryId, Long userId, AIIntentConfig intent, String userRole) {
        IntentPermissionGate.PermissionCheck check = intentPermissionGate.check(intent, userId, userRole);
        if (check.isDenied() || (check.isLegacy()
                && !aiIntentService.hasPermission(factoryId, intent.getIntentCode(), userRole))) return false;
        ToolExecutor targetTool = executor(intent.getToolName()).orElse(null);
        if (toolPermissionChain.denyReason(targetTool, factoryId, userRole, intent,
                Map.of("factoryId", factoryId, "userId", userId, "userRole", userRole)).isPresent()) {
            return false;
        }
        return true;
    }

    private Optional<ToolExecutor> executor(String toolName) {
        return toolName == null || toolName.isBlank() ? Optional.empty() : toolRegistry.getExecutor(toolName);
    }

    private record Candidate(String intentCode, String label, String question) {}
}
