package com.cretas.aims.ai.tool.impl.report;

import com.cretas.aims.entity.ProductType;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.repository.ProductTypeRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.security.PriceMaskResolver;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.service.impl.ResultFormatterServiceImpl;
import com.cretas.aims.service.inventory.SalesService;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.*;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class SmartBiP01225ContractTest {

    @Test
    @SuppressWarnings("unchecked")
    void finishedGoodsStockResolvesNullUuidNamesAndSummarizesByUnit() {
        String missingUuid = "45cb7589-eb49-400f-8c6f-1c8a013f6298";
        String orphanUuid = "f3220d83-87c2-40e5-bb64-57f362b15cc7";

        FinishedGoodsBatch resolvedBatch = new FinishedGoodsBatch();
        resolvedBatch.setFactoryId("F006");
        resolvedBatch.setBatchNumber("FG-1");
        resolvedBatch.setProductTypeId(missingUuid);
        resolvedBatch.setProductName(null);
        resolvedBatch.setProducedQuantity(new BigDecimal("5"));
        resolvedBatch.setUnit("kg");
        resolvedBatch.setStatus(FinishedGoodsBatch.Status.AVAILABLE);

        FinishedGoodsBatch orphanBatch = new FinishedGoodsBatch();
        orphanBatch.setFactoryId("F006");
        orphanBatch.setBatchNumber("FG-2");
        orphanBatch.setProductTypeId(orphanUuid);
        orphanBatch.setProductName(orphanUuid);
        orphanBatch.setProducedQuantity(new BigDecimal("3"));
        orphanBatch.setUnit("盒");
        orphanBatch.setStatus(FinishedGoodsBatch.Status.AVAILABLE);

        SalesService sales = mock(SalesService.class);
        when(sales.getFinishedGoodsBatches("F006", 1, 200))
                .thenReturn(PageResponse.of(List.of(resolvedBatch, orphanBatch), 1, 200, 2L));

        ProductTypeRepository productTypes = mock(ProductTypeRepository.class);
        ProductType pt = new ProductType();
        pt.setId(missingUuid);
        pt.setName("QA-PREP-B214-生产成品");
        when(productTypes.findByFactoryIdAndIdIn(eq("F006"), argThat(ids ->
                ids.contains(missingUuid) && ids.contains(orphanUuid))))
                .thenReturn(List.of(pt));

        ToolRbacGuard guard = mock(ToolRbacGuard.class);
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 1309L, "F006", "factory_super_admin");
        when(guard.subjectOf(anyMap())).thenReturn(Optional.of(actor));
        when(guard.hasAnyPermission(anyMap(), any(String[].class))).thenReturn(true);

        PriceMaskResolver prices = mock(PriceMaskResolver.class);
        when(prices.shouldMaskToolPrice(actor)).thenReturn(false);
        when(prices.shouldMaskOperationalCost()).thenReturn(false);

        ReportFinishedGoodsStockTool tool = new ReportFinishedGoodsStockTool();
        ReflectionTestUtils.setField(tool, "sales", sales);
        ReflectionTestUtils.setField(tool, "guard", guard);
        ReflectionTestUtils.setField(tool, "prices", prices);
        ReflectionTestUtils.setField(tool, "customers", mock(CustomerRepository.class));
        ReflectionTestUtils.setField(tool, "productTypes", productTypes);

        Map<String, Object> result = ReflectionTestUtils.invokeMethod(
                tool, "doExecute", "F006", Map.of(), Map.of("factoryId", "F006", "userId", 1309L));

        String message = (String) result.get("message");
        assertThat(message)
                .contains("QA-PREP-B214-生产成品")
                .contains("未知成品")
                .doesNotContain(missingUuid)
                .doesNotContain(orphanUuid)
                .contains("合计：");

        Map<String, Object> unitQuantities = (Map<String, Object>) result.get("unitQuantities");
        assertThat(unitQuantities).containsKeys("kg", "盒");
        assertThat(((Map<String, Object>) unitQuantities.get("kg")).get("availableQuantity"))
                .isEqualTo(new BigDecimal("5"));
        assertThat(((Map<String, Object>) unitQuantities.get("盒")).get("availableQuantity"))
                .isEqualTo(new BigDecimal("3"));
    }

    @Test
    void qualityStatsFormatterRendersRealToolMessageAndNestedStats() {
        ResultFormatterServiceImpl formatter = new ResultFormatterServiceImpl();

        IntentExecuteResponse withMessage = IntentExecuteResponse.builder()
                .intentCode("QUALITY_STATS")
                .intentCategory("QUALITY")
                .status("SUCCESS")
                .resultData(Map.of(
                        "counts", Map.of("totalInspections", 12),
                        "rates", Map.of("firstPassRate", "25.00%"),
                        "completedBatchCount", 10,
                        "inspectionPassRatePct", new BigDecimal("25.0"),
                        "message", "2026-12-01 至 2026-12-31：已完成生产批次 10 个；质检 12 次，合格率 25.0%（合格次数 ÷ 检验次数）。"
                ))
                .build();

        String renderedWithMessage = formatter.format(withMessage);
        assertThat(renderedWithMessage)
                .contains("合格率 25.0%")
                .contains("质检 12 次")
                .doesNotContain("当前暂无质检统计数据");

        IntentExecuteResponse nestedOnly = IntentExecuteResponse.builder()
                .intentCode("QUALITY_STATS")
                .intentCategory("QUALITY")
                .status("SUCCESS")
                .resultData(Map.of(
                        "counts", Map.of("totalInspections", 12),
                        "rates", Map.of("averagePassRate", "25.00%", "firstPassRate", "25.00%")
                ))
                .build();

        String renderedNested = formatter.format(nestedOnly);
        assertThat(renderedNested)
                .contains("12 次")
                .contains("25.00%")
                .doesNotContain("当前暂无质检统计数据");
    }
}
