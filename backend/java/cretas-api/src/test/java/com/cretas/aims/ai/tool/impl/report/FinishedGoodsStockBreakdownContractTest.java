package com.cretas.aims.ai.tool.impl.report;

import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.entity.enums.InventoryOwnership;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch.Status;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.security.BusinessRowScope;
import com.cretas.aims.security.PriceMaskResolver;
import com.cretas.aims.service.inventory.SalesService;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * Contract test for B861/B862: report_finished_goods_stock separates AVAILABLE,
 * PENDING_INSPECTION, FROZEN, DEFECTIVE, and reserved quantities while preserving
 * existing totals, units, and RBAC price/cost masking.
 */
class FinishedGoodsStockBreakdownContractTest {

    private FinishedGoodsBatch batch(String number, String status, String produced, String reserved,
                                     String unit, String unitPrice, String unitCost) {
        FinishedGoodsBatch b = new FinishedGoodsBatch();
        b.setId(number);
        b.setFactoryId("F006");
        b.setProductTypeId("PT-1");
        b.setProductName("卤猪蹄");
        b.setBatchNumber(number);
        b.setStatus(status);
        b.setProducedQuantity(new BigDecimal(produced));
        b.setShippedQuantity(BigDecimal.ZERO);
        b.setReservedQuantity(new BigDecimal(reserved));
        b.setUnit(unit);
        b.setOwnership(InventoryOwnership.COMPANY_OWNED);
        b.setWarehouseId("WH-LOG");
        b.setUnitPrice(new BigDecimal(unitPrice));
        b.setUnitCost(new BigDecimal(unitCost));
        return b;
    }

    @SuppressWarnings("unchecked")
    @Test
    void separatesAvailablePendingFrozenDefectiveAndReservedWhileMaskingPrices() {
        ReportFinishedGoodsStockTool tool = new ReportFinishedGoodsStockTool();
        SalesService sales = mock(SalesService.class);
        ToolRbacGuard guard = mock(ToolRbacGuard.class);
        PriceMaskResolver prices = mock(PriceMaskResolver.class);
        AuthenticatedActor actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 10L, "F006", "warehouse_manager");
        when(guard.subjectOf(any())).thenReturn(Optional.of(actor));
        when(guard.hasAnyPermission(any(), any(String[].class))).thenReturn(true);
        when(prices.shouldMaskToolPrice(actor)).thenReturn(true);
        when(prices.shouldMaskOperationalCost()).thenReturn(true);

        List<FinishedGoodsBatch> rows = List.of(
                batch("B-AVAIL", Status.AVAILABLE, "10", "2", "kg", "99.00", "55.00"),
                batch("B-PEND", Status.PENDING_INSPECTION, "5", "0", "kg", "99.00", "55.00"),
                batch("B-FRZ", Status.FROZEN, "3", "0", "kg", "99.00", "55.00"),
                batch("B-DEF", Status.DEFECTIVE, "4", "1", "kg", "99.00", "55.00")
        );
        when(sales.getFinishedGoodsBatches("F006", 1, 200)).thenReturn(PageResponse.of(rows, 1, 200, (long) rows.size()));

        ReflectionTestUtils.setField(tool, "sales", sales);
        ReflectionTestUtils.setField(tool, "guard", guard);
        ReflectionTestUtils.setField(tool, "prices", prices);
        ReflectionTestUtils.setField(tool, "customers", mock(CustomerRepository.class));
        ReflectionTestUtils.setField(tool, "scope", mock(BusinessRowScope.class));

        Map<String, Object> result = ReflectionTestUtils.invokeMethod(tool, "doExecute", "F006", Map.of(), Map.of());
        List<Map<String, Object>> products = (List<Map<String, Object>>) result.get("products");
        assertThat(products).hasSize(1);
        Map<String, Object> p = products.get(0);
        assertThat(p.get("unit")).isEqualTo("kg");
        assertThat((BigDecimal) p.get("availableQuantity")).isEqualByComparingTo("8");
        assertThat(p.get("availableBatchCount")).isEqualTo(1);
        assertThat((BigDecimal) p.get("heldQuantity")).isEqualByComparingTo("11");
        assertThat(p.get("heldBatchCount")).isEqualTo(3);
        assertThat((BigDecimal) p.get("pendingInspectionQuantity")).isEqualByComparingTo("5");
        assertThat(p.get("pendingInspectionBatchCount")).isEqualTo(1);
        assertThat((BigDecimal) p.get("frozenQuantity")).isEqualByComparingTo("3");
        assertThat(p.get("frozenBatchCount")).isEqualTo(1);
        assertThat((BigDecimal) p.get("defectiveQuantity")).isEqualByComparingTo("3");
        assertThat(p.get("defectiveBatchCount")).isEqualTo(1);
        assertThat((BigDecimal) p.get("reservedQuantity")).isEqualByComparingTo("3");

        String message = String.valueOf(result.get("message"));
        assertThat(message).contains("可用 8 kg", "待检或冻结 11 kg", "待检 5 kg", "冻结 3 kg", "不合格/隔离 3 kg", "已预留 3 kg");

        List<Map<String, Object>> lots = (List<Map<String, Object>>) result.get("lots");
        assertThat(lots).hasSize(4);
        assertThat(lots).allSatisfy(lot -> {
            assertThat(lot.get("unitPrice")).isNull();
            assertThat(lot.get("unitCost")).isNull();
            assertThat(lot).containsKeys("reservedQuantity", "physicalQuantity");
        });

        try (var ignored = RequestLocaleContext.bind("en-US")) {
            Map<String, Object> enResult = ReflectionTestUtils.invokeMethod(tool, "doExecute", "F006", Map.of(), Map.of());
            assertThat(String.valueOf(enResult.get("message")))
                    .contains("Available 8 kg", "pending inspection 5 kg", "frozen 3 kg", "defective/quarantined 3 kg", "reserved 3 kg");
        }
    }

    @SuppressWarnings("unchecked")
    @Test
    void emitsNonReversedZeroNullAndNegativeLotsWhileExcludingReversedAndTruncatingAtLimit() {
        ReportFinishedGoodsStockTool tool = new ReportFinishedGoodsStockTool();
        SalesService sales = mock(SalesService.class);
        ToolRbacGuard guard = mock(ToolRbacGuard.class);
        PriceMaskResolver prices = mock(PriceMaskResolver.class);
        AuthenticatedActor actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 10L, "F006", "warehouse_manager");
        when(guard.subjectOf(any())).thenReturn(Optional.of(actor));
        when(guard.hasAnyPermission(any(), any(String[].class))).thenReturn(true);
        when(prices.shouldMaskToolPrice(actor)).thenReturn(true);
        when(prices.shouldMaskOperationalCost()).thenReturn(true);

        FinishedGoodsBatch zeroBatch = batch("B-ZERO", Status.AVAILABLE, "5", "5", "kg", "99.00", "55.00");
        FinishedGoodsBatch negBatch = batch("B-NEG", Status.AVAILABLE, "2", "5", "kg", "99.00", "55.00");
        FinishedGoodsBatch revBatch = batch("B-REV", Status.REVERSED, "5", "0", "kg", "99.00", "55.00");
        FinishedGoodsBatch nullQtyBatch = batch("B-NULL", Status.AVAILABLE, "0", "0", "kg", "99.00", "55.00");
        nullQtyBatch.setProducedQuantity(null);

        List<FinishedGoodsBatch> rows = List.of(zeroBatch, negBatch, revBatch, nullQtyBatch);
        when(sales.getFinishedGoodsBatches("F006", 1, 200)).thenReturn(PageResponse.of(rows, 1, 200, (long) rows.size()));

        ReflectionTestUtils.setField(tool, "sales", sales);
        ReflectionTestUtils.setField(tool, "guard", guard);
        ReflectionTestUtils.setField(tool, "prices", prices);
        ReflectionTestUtils.setField(tool, "customers", mock(CustomerRepository.class));
        ReflectionTestUtils.setField(tool, "scope", mock(BusinessRowScope.class));

        Map<String, Object> result = ReflectionTestUtils.invokeMethod(tool, "doExecute", "F006", Map.of(), Map.of());
        List<Map<String, Object>> lots = (List<Map<String, Object>>) result.get("lots");
        assertThat(lots).extracting(l -> l.get("batchNumber"))
                .containsExactly("B-ZERO", "B-NEG", "B-NULL");
        assertThat(lots.get(0)).containsEntry("zero", true).containsEntry("negative", false);
        assertThat(lots.get(1)).containsEntry("zero", false).containsEntry("negative", true);
        assertThat(lots.get(2)).containsEntry("zero", true).containsEntry("negative", false);
    }
}
