package com.cretas.aims.ai.tool.impl.production;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.security.FactoryModuleAccess;
import com.cretas.aims.service.execution.ToolDispatchService;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Component;

import java.time.Clock;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Component
public class ProductionBatchCountTool extends AbstractBusinessTool {
    private final ProductionBatchRepository batches;
    private final FactoryModuleAccess modules;
    private final Clock clock;

    public ProductionBatchCountTool(ProductionBatchRepository batches, FactoryModuleAccess modules,
                                    @Qualifier("productionReadClock") Clock clock) {
        this.batches = batches;
        this.modules = modules;
        this.clock = clock;
    }

    @Override
    public String getToolName() {
        return "production_batch_count";
    }

    @Override
    public String getDescription() {
        return "按创建日期统计生产批次数。不含已取消和内部在制批次，批次页全部列表包含这两类。可选按完工时间统计已完工批次。";
    }

    @Override
    public Map<String, Object> getParametersSchema() {
        Map<String, Object> properties = new LinkedHashMap<>();
        ProductionReadWindow.addParameters(properties, "month");
        properties.put("dateField", Map.of("type", "string", "enum", List.of("created", "completed"),
                "default", "created", "description", "统计日期口径：明确查询完工批次时选 completed（完工时间且状态已完工）；创建批次或未明确时选 created。"));
        return Map.of("type", "object", "properties", properties, ToolDispatchService.EXTRACT_OPTIONAL_FLAG, true);
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId, Map<String, Object> params, Map<String, Object> context) {
        modules.requireForExecution(factoryId, "production_plan");
        var window = ProductionReadWindow.resolve(getString(params, "period", "month"), getString(params, "startDate"),
                getString(params, "endDate"), ProductionReadWindow.today(clock));
        String dateField = getString(params, "dateField", "created");
        if (!Set.of("created", "completed").contains(dateField)) {
            throw new IllegalArgumentException("dateField 必须为 created 或 completed");
        }
        boolean completed = "completed".equals(dateField);
        var from = window.start().atStartOfDay();
        var until = window.end().plusDays(1).atStartOfDay();
        long count = completed ? batches.countVisibleCompletedBatches(factoryId, from, until)
                : batches.countVisibleCreatedBatches(factoryId, from, until);
        String message = com.cretas.aims.i18n.OutputMessages.render("ai-output",
                com.cretas.aims.i18n.RequestLocaleContext.currentLanguage(),
                completed ? "stock.count.completed" : "stock.count.created",
                window.start().toString(), window.end().toString(), Long.toString(count));
        return buildSimpleResult(message, Map.of("batchCount", count, "dateAxis", completed ? "endTime" : "createdAt",
                "startDate", window.start().toString(), "endDate", window.end().toString()));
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
