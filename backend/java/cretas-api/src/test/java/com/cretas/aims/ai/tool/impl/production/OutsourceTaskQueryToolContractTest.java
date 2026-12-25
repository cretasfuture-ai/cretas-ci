package com.cretas.aims.ai.tool.impl.production;

import com.cretas.aims.ai.tool.BlacklakeSourceAnswer;
import com.cretas.aims.client.BlacklakeMetricClient;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import com.cretas.aims.service.integration.ExternalSystem;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.LocalDate;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class OutsourceTaskQueryToolContractTest {

    @Test
    void blacklakeFactoryRoutesToOutsourceMetricAndForwardsChartConfig() throws Exception {
        OutsourceTaskQueryTool tool = new OutsourceTaskQueryTool();
        ExternalIntegrationService integrations = mock(ExternalIntegrationService.class);
        BlacklakeMetricClient client = mock(BlacklakeMetricClient.class);
        ReflectionTestUtils.setField(tool, "externalIntegrationService", integrations);
        ReflectionTestUtils.setField(tool, "blacklakeMetricClient", client);

        when(integrations.hasActiveIntegration("LIUSHANMEN", ExternalSystem.BLACKLAKE)).thenReturn(true);
        Map<String, Object> chart = Map.of("type", "bar", "title", "委外对比", "option", Map.of("series", java.util.List.of()));
        when(client.query(eq("LIUSHANMEN"), eq("outsource"), any(LocalDate.class), any(LocalDate.class), eq(null), eq("华夏")))
                .thenReturn(new BlacklakeMetricClient.MetricQueryResult("黑湖委外任务 6 项。来源：黑湖。", chart));

        Map<String, Object> res = tool.doExecute("LIUSHANMEN", Map.of("keyword", "华夏"), Map.of());
        assertThat(res.get(BlacklakeSourceAnswer.KEY)).isEqualTo("黑湖委外任务 6 项。来源：黑湖。");
        assertThat(res.get("chartConfig")).isEqualTo(chart);
    }

    @Test
    void nonBlacklakeFactoryReturnsHonestEmptyResult() throws Exception {
        OutsourceTaskQueryTool tool = new OutsourceTaskQueryTool();
        ExternalIntegrationService integrations = mock(ExternalIntegrationService.class);
        ReflectionTestUtils.setField(tool, "externalIntegrationService", integrations);
        when(integrations.hasActiveIntegration("F001", ExternalSystem.BLACKLAKE)).thenReturn(false);

        Map<String, Object> res = tool.doExecute("F001", Map.of(), Map.of());
        assertThat(String.valueOf(res.get("message"))).contains("暂无委外加工台账数据");
    }
}
