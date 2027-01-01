package com.cretas.aims.service.execution;

import com.cretas.aims.ai.client.RoutedLlmClient;
import com.cretas.aims.ai.dto.Tool;
import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.ai.tool.ToolRegistry;
import com.cretas.aims.ai.tool.impl.report.ReportSalesMarginSummaryTool;
import com.cretas.aims.ai.tool.impl.report.ReportShippedGrossProfitTool;
import com.cretas.aims.ai.tool.impl.report.ReportUploadedGrossProfitTool;
import com.cretas.aims.dto.ai.IntentExecuteRequest;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.entity.config.AIIntentConfig;
import com.cretas.aims.service.impl.ToolRouterServiceImpl;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class MarginGroupSelectionContractTest {
    private final RoutedLlmClient llm = mock(RoutedLlmClient.class);
    private final ToolDispatchService dispatch = mock(ToolDispatchService.class);
    private final ReportSalesMarginSummaryTool sales = new ReportSalesMarginSummaryTool();
    private final IntentExecuteRequest request = IntentExecuteRequest.builder()
            .userInput("上个月商超渠道的销售订单毛利率是多少？").build();
    private DynamicToolSelectionService service;
    private Set<String> names;

    @BeforeEach
    void setup() {
        var registry = mock(ToolRegistry.class);
        var mapper = new ObjectMapper();
        var router = new ToolRouterServiceImpl();
        ReflectionTestUtils.setField(router, "toolRegistry", registry);
        ReflectionTestUtils.setField(router, "objectMapper", mapper);
        ReflectionTestUtils.setField(router, "dashScopeClient", llm);
        service = new DynamicToolSelectionService(router, registry, mapper);
        var tools = List.<ToolExecutor>of(sales, new ReportShippedGrossProfitTool(), new ReportUploadedGrossProfitTool());
        names = tools.stream().map(ToolExecutor::getToolName).collect(java.util.stream.Collectors.toSet());
        for (var tool : tools) {
            when(registry.hasExecutor(tool.getToolName())).thenReturn(true);
            when(registry.getExecutor(tool.getToolName())).thenReturn(Optional.of(tool));
        }
        when(registry.getAllToolDefinitions()).thenReturn(tools.stream()
                .map(t -> Tool.of(t.getToolName(), t.getDescription(), t.getParametersSchema())).toList());
    }

    private IntentExecuteResponse run(String args) {
        when(llm.chat(anyString(), eq(request.getUserInput()))).thenReturn(
                "{\"selected_tools\":[{\"tool_name\":\"report_sales_margin_summary\",\"arguments\":" + args + "}]}");
        return service.executeConfiguredGroup("F1", request, AIIntentConfig.builder()
                .toolName(sales.getToolName()).build(), null, 1L, "finance_manager", names, dispatch, true);
    }

    @Test
    void singleChoiceKeepsChannelAndLeavesCalendarToDispatch() {
        when(dispatch.executeWithTool(same(sales), any(), same(request), any(), any(), any(), isNull()))
                .thenReturn(IntentExecuteResponse.builder().status("SUCCESS").build());
        assertThat(run("{\"channel\":\"商超\",\"channelRequested\":true,\"startDate\":\"2024-01-01\"}").getStatus())
                .isEqualTo("SUCCESS");
        var prompt = org.mockito.ArgumentCaptor.forClass(String.class);
        verify(llm).chat(prompt.capture(), eq(request.getUserInput()));
        assertThat(prompt.getValue()).contains("\"arguments\":{}", "channel:string", "otherFilter:string",
                        "customerName:string", "productName:string", "sku:string", "日期由系统", "默认口径的发货报表", "订单口径时选择销售订单报表",
                        "channel 只填渠道名称本身", "完整专名保留原文",
                        "订单口径本身不是渠道限制", "不得填写 channel 或 channelRequested",
                        "日期或相对时间都不属于筛选字段，不得放入 otherFilter")
                .containsOnlyOnce("channelRequested:boolean")
                .doesNotContain("startDate", "endDate", "period:string", "execution_order", "相似度", request.getUserInput());
        assertThat(request.getContext()).containsEntry("channel", "商超").containsEntry("channelRequested", true)
                .doesNotContainKeys("startDate", "endDate", "period");
    }

    @ParameterizedTest
    @ValueSource(strings = {"{\"channelRequested\":\"true\"}", "{\"unlisted\":true}", "{\"channel\":[\"商超\"]}"})
    void refusesInvalidArgumentsWithoutRunningAnUnfilteredReport(String args) {
        assertThat(run(args).getStatus()).isEqualTo("NEED_CLARIFICATION");
        verifyNoInteractions(dispatch);
    }
}
