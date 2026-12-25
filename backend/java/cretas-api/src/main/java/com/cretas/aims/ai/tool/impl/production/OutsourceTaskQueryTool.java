package com.cretas.aims.ai.tool.impl.production;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.ai.tool.BlacklakeSourceAnswer;
import com.cretas.aims.client.BlacklakeMetricClient;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * P2.4: 委外加工任务与收发退料查询 Tool (只读)。
 *
 * <p>黑湖来源工厂走 Python {@code outsource} 指标（含委外任务与发料/收货/退料流水，
 * 非财务权限自动隐藏加工单价与金额）；非黑湖工厂如实返回当前暂无本地委外加工台账。
 */
@Slf4j
@Component
public class OutsourceTaskQueryTool extends AbstractBusinessTool {

    @Autowired(required = false)
    private ExternalIntegrationService externalIntegrationService;

    @Autowired(required = false)
    private BlacklakeMetricClient blacklakeMetricClient;

    @Override
    public String getToolName() {
        return "outsource_task_query";
    }

    @Override
    public String getDescription() {
        return "查询委外加工任务进度与收发退料流水（只读），回答「委外加工进展」「哪些委外单还没收齐」「外协发料收货退料」。"
                + "可选按委外商、产品或工序名称筛选。";
    }

    @Override
    public Map<String, Object> getParametersSchema() {
        Map<String, Object> properties = new LinkedHashMap<>();
        properties.put("keyword", Map.of(
                "type", "string",
                "description", "可选 — 委外商名称、产品名/编码、工序名或委外单号关键字"
        ));
        Map<String, Object> schema = new LinkedHashMap<>();
        schema.put("type", "object");
        schema.put(com.cretas.aims.service.execution.ToolDispatchService.EXTRACT_OPTIONAL_FLAG, true);
        schema.put("properties", properties);
        schema.put("required", Collections.emptyList());
        return schema;
    }

    @Override
    protected List<String> getRequiredParameters() {
        return Collections.emptyList();
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId,
                                            Map<String, Object> params,
                                            Map<String, Object> context) throws Exception {
        log.info("outsource_task_query — factory={}", factoryId);
        String keyword = getString(params, "keyword");
        LocalDate today = LocalDate.now();
        Map<String, Object> blacklake = BlacklakeSourceAnswer.answerIfBlacklake(
                externalIntegrationService, blacklakeMetricClient, factoryId,
                "outsource", null, keyword, today.minusDays(180), today, "委外加工任务");
        if (blacklake != null) {
            return blacklake;
        }
        return buildSimpleResult(
                "当前工厂暂无委外加工台账数据（未接入外部委外快照）。",
                Map.of("factoryId", factoryId, "items", List.of(), "itemCount", 0));
    }

    @Override
    public AccessMode getAccessMode() {
        return AccessMode.READ;
    }

    @Override
    public Set<String> getRequiredPermissions() {
        return Set.of("production:read_write", "production:read");
    }
}
