package com.cretas.aims.service.execution;

import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.ai.tool.impl.report.SkuGrossMarginTool;
import com.cretas.aims.ai.tool.impl.workdesk.IncomeStatementQueryTool;
import org.junit.jupiter.api.Test;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class ReportReadFamilyContractTest {
    @Test
    void channelAndCustomerNeverFallThroughToFactoryTotalsOnEitherEntry() throws Exception {
        var entries = new FinanceReportConditionGuardContractTest();
        entries.statementFiltersAreNamedAndRefused(new FinanceReportConditionGuardContractTest.Statement(
                new SkuGrossMarginTool(), "SKU毛利", "SKU毛利", "线上渠道某客户11月SKU毛利"));
        entries.statementFiltersAreNamedAndRefused(new FinanceReportConditionGuardContractTest.Statement(
                new IncomeStatementQueryTool(), "利润表", "利润表", "线上渠道某客户11月利润表"));
    }

    @Test
    void independentDeclarationsOptInOnlyReads() {
        var tool = mock(ToolExecutor.class);
        when(tool.getAccessMode()).thenReturn(ToolExecutor.AccessMode.READ);
        when(tool.getToolName()).thenReturn("future_overview");
        assertThat(ToolDispatchService.guardsOptionalConditions(tool)).isFalse();
        when(tool.getDomainTags()).thenReturn(Set.of("margin"));
        assertThat(ToolDispatchService.guardsOptionalConditions(tool)).isTrue();
        when(tool.getDomainTags()).thenReturn(Set.of());
        when(tool.getRequiredPermissions()).thenReturn(Set.of("finance:statement_amount:view"));
        assertThat(ToolDispatchService.guardsOptionalConditions(tool)).isTrue();
        when(tool.getRequiredPermissions()).thenReturn(Set.of());
        when(tool.getAlsoRequiredPermissions()).thenReturn(Set.of("stats:read"));
        assertThat(ToolDispatchService.guardsOptionalConditions(tool)).isTrue();
        when(tool.getAccessMode()).thenReturn(ToolExecutor.AccessMode.WRITE);
        assertThat(ToolDispatchService.guardsOptionalConditions(tool)).isFalse();
    }
}
