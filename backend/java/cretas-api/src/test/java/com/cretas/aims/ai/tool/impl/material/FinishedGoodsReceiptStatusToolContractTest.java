package com.cretas.aims.ai.tool.impl.material;

import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.entity.ProductionSettlement;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.repository.ProductionSettlementRepository;
import com.cretas.aims.security.FactoryModuleAccess;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.data.domain.Example;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class FinishedGoodsReceiptStatusToolContractTest {
    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"originalUserInput\":\"今天成品入库状态怎么样\"}", "{\"planNumber\":\"  \"}"})
    void optionalNumberListsRecentFactorySettlements(String args) throws Exception {
        var plans = mock(ProductionPlanRepository.class);
        var settlements = mock(ProductionSettlementRepository.class);
        var modules = mock(FactoryModuleAccess.class);
        var tool = new FinishedGoodsReceiptStatusTool(plans, settlements, modules);
        var mapper = new ObjectMapper();
        ReflectionTestUtils.setField(tool, "objectMapper", mapper);
        assertThat(tool.getParametersSchema().get("required")).isEqualTo(List.of());
        var row = new ProductionSettlement();
        row.setPlanNumber("P-02");
        row.setPostingStatus("POSTED");
        when(settlements.findAll(org.mockito.ArgumentMatchers.<Example<ProductionSettlement>>any(), any(Pageable.class)))
                .thenAnswer(call -> {
                    Example<ProductionSettlement> sample = call.getArgument(0);
                    Pageable page = call.getArgument(1);
                    assertThat(sample.getProbe().getFactoryId()).isEqualTo("F006");
                    assertThat(sample.getMatcher().getIgnoredPaths()).containsExactlyInAnyOrder(
                            "manualOverride", "actualSemiFinishedQuantity", "postingStatus");
                    assertThat(page.getPageSize()).isEqualTo(10);
                    assertThat(page.getSort().getOrderFor("settledAt").isDescending()).isTrue();
                    return new PageImpl<>(List.of(row));
                });
        var result = mapper.readTree(tool.execute(ToolCall.of("test", tool.getToolName(), args),
                Map.of("factoryId", "F006", "userId", 1L)));
        assertThat(result.path("success").asBoolean()).isTrue();
        assertThat(result.toString()).contains("生产计划单号", "P-02", "已完成入库过账", "POSTED")
                .doesNotContain("NEED_MORE_INFO");
        verify(modules).requireForExecution("F006", "warehouse");
        verifyNoInteractions(plans);
    }
}
