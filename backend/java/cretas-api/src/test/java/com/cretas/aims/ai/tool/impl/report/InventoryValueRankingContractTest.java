package com.cretas.aims.ai.tool.impl.report;

import com.cretas.aims.dto.material.MaterialStockSummaryDTO;
import com.cretas.aims.service.MaterialBatchService;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class InventoryValueRankingContractTest {
    private Map<String, Object> invoke(Object tool, Map<String, Object> params, Map<String, Object> context) {
        return ReflectionTestUtils.invokeMethod(tool, "doExecute", "F1", params, context);
    }

    private MaterialStockSummaryDTO row(String name, String unit, String value) {
        return new MaterialStockSummaryDTO(name, name, name, "raw", unit, BigDecimal.ONE,
                value == null ? null : new BigDecimal(value), 1L, 1L);
    }

    @Test
    void rankDistinctMaterialsByCompleteValuationWithBothAccessChecks() throws Exception {
        var tool = new com.cretas.aims.ai.tool.impl.material.MaterialBatchQueryTool();
        var service = mock(MaterialBatchService.class);
        var users = mock(com.cretas.aims.repository.UserRepository.class);
        var permissions = mock(com.cretas.aims.service.PermissionService.class);
        var access = new ReportSupplementAccess(users, permissions, service);
        var user = mock(com.cretas.aims.entity.User.class);
        when(user.getIsActive()).thenReturn(true);
        when(users.findByIdAndFactoryId(8L, "F1")).thenReturn(java.util.Optional.of(user));
        ReflectionTestUtils.setField(tool, "supplementAccess", access);
        var params = Map.<String, Object>of("topByValue", 2);
        var context = Map.<String, Object>of("userId", 8L);
        ReflectionTestUtils.setField(tool, "priceView", AiBiToolTestSupport.priceView(true));
        assertFalse(invoke(tool, params, context).toString().contains("ranking"));
        when(permissions.hasAnyPermission(user, "warehouse:read_write", "warehouse:read",
                "inventory:read_write", "inventory:read")).thenReturn(true);
        assertTrue(access.visibleStock("other", 8L).isEmpty());
        ReflectionTestUtils.setField(tool, "priceView", AiBiToolTestSupport.priceView(false));
        assertFalse(invoke(tool, params, context).toString().contains("ranking"));
        ReflectionTestUtils.setField(tool, "priceView", AiBiToolTestSupport.priceView(true));
        for (Object invalid : List.of(0, -1, 51, 4294967298L, 2.5, "lots")) {
            assertFalse(invoke(tool, Map.of("topByValue", invalid), context).toString().contains("ranking"));
        }
        invoke(tool, Map.of("topByValue", 1, "warehouseId", "W"), context);
        invoke(tool, Map.of("topByValue", 3, "queryScope", "FILTERED"), context);
        invoke(tool, Map.of("topByValue", 3, "queryScope", "ALL", "materialName", "A"), context);
        verifyNoInteractions(service);
        when(service.listStockSummary("F1")).thenReturn(List.of(row("A", "kg", "4"), row("A", "g", "7"),
                row("B", "kg", "10"), row("C", "kg", "1"), row("D", "kg", "100"), row("D", "g", null)));
        var result = invoke(tool, Map.of("topByValue", 2, "queryScope", "ALL"), context);
        var data = (Map<?, ?>) result.get("data");
        assertEquals(1, data.get("unpricedCount"));
        assertEquals(List.of(Map.of("materialName", "A", "materialTypeId", "A", "totalValue", new BigDecimal("11.00")),
                Map.of("materialName", "B", "materialTypeId", "B", "totalValue", new BigDecimal("10.00"))), data.get("ranking"));
        var formatter = new com.cretas.aims.service.impl.ResultFormatterServiceImpl();
        for (boolean allowed : List.of(true, false)) {
            var view = AiBiToolTestSupport.priceView(allowed);
            when(view.showsSpec(any(), any())).thenReturn(allowed);
            when(view.maskedViewFor(result, 8L)).thenReturn(result);
            ReflectionTestUtils.setField(formatter, "priceView", view);
            var response = com.cretas.aims.dto.ai.IntentExecuteResponse.builder()
                    .intentCode("MATERIAL_BATCH_QUERY").intentCategory("MATERIAL").status("SUCCESS")
                    .resultData(result).message((String) result.get("message")).build();
            String answer = formatter.formatAndSet(response, 8L).getFormattedText();
            assertEquals(allowed, answer.contains("¥11.00"));
            assertFalse(answer.contains("暂无原料批次"));
        }
    }
}
