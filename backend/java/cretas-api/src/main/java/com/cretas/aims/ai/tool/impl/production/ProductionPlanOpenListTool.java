package com.cretas.aims.ai.tool.impl.production;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.ai.tool.BlacklakeSourceAnswer;
import com.cretas.aims.client.BlacklakeMetricClient;
import com.cretas.aims.entity.enums.ProductionPlanStatus;
import com.cretas.aims.security.FactoryModuleAccess;
import com.cretas.aims.service.ProductionPlanService;
import com.cretas.aims.service.ProductionPlanService.PlanStatusSummary;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Set;

import static com.cretas.aims.entity.enums.ProductionPlanStatus.*;

@Component
@RequiredArgsConstructor
public class ProductionPlanOpenListTool extends AbstractBusinessTool {
    private static final Set<ProductionPlanStatus> OPEN = Set.of(PLANNED, PENDING, IN_PROGRESS, PAUSED);
    private static final String STATUS_SCOPE = "含已计划、待处理、进行中和暂停。草稿、已完成、已取消、已完工待撤回审批均不计。";
    private final ProductionPlanService plans;
    private final FactoryModuleAccess modules;

    @Autowired(required = false)
    private ExternalIntegrationService externalIntegrationService;

    @Autowired(required = false)
    private BlacklakeMetricClient blacklakeMetricClient;

    @Override
    public String getToolName() {
        return "production_plan_open_list";
    }

    @Override
    public String getDescription() {
        return "查询本厂当前可见的未完成生产计划及状态。" + STATUS_SCOPE;
    }

    @Override
    public Map<String, Object> getParametersSchema() {
        return Map.of("type", "object", "properties", Map.of());
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId, Map<String, Object> params, Map<String, Object> context) {
        modules.requireForExecution(factoryId, "production_plan");
        LocalDate to = LocalDate.now();
        Map<String, Object> blacklake = BlacklakeSourceAnswer.answerIfBlacklake(
                externalIntegrationService, blacklakeMetricClient, factoryId,
                "work_order", null, to.minusDays(29), to, "未完工生产工单");
        if (blacklake != null) {
            return blacklake;
        }
        List<PlanStatusSummary> rows = plans.getProductionPlansByStatusForExecution(
                factoryId, OPEN, getLong(context, "userId"), getString(context, "userRole"));
        StringBuilder message = new StringBuilder("当前可见的未完成生产计划共 ").append(rows.size())
                .append(" 条。").append(STATUS_SCOPE);
        rows.stream().limit(10).forEach(row -> {
            message.append("\n").append(row.planNumber()).append(" ").append(row.status().getDisplayName());
        });
        if (rows.size() > 10) message.append("\n以上显示前 10 条。");
        return buildSimpleResult(message.toString(), Map.of("items", rows, "totalCount", rows.size(),
                "includedStatuses", OPEN, "statusScope", STATUS_SCOPE));
    }

    @Override
    protected List<String> getRequiredParameters() {
        return List.of();
    }

    @Override
    public ActionType getActionType() {
        return ActionType.READ;
    }

    @Override
    public Set<String> getDomainTags() {
        return Set.of("production");
    }

    @Override
    public AccessMode getAccessMode() {
        return AccessMode.READ;
    }
}
