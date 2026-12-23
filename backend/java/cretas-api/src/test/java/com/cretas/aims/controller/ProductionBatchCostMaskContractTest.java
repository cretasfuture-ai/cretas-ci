package com.cretas.aims.controller;

import com.cretas.aims.dto.yield.OrderCostBreakdownDTO;
import com.cretas.aims.dto.yield.BatchYieldDTO;
import com.cretas.aims.dto.yield.CostReconcileResult;
import com.cretas.aims.dto.yield.StepYieldDTO;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.security.PriceMaskResolver;
import com.cretas.aims.security.PriceSensitive;
import com.cretas.aims.service.yield.OrderCostBreakdownService;
import com.cretas.aims.service.yield.YieldReportService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ProductionBatchCostMaskContractTest {
    @ParameterizedTest
    @ValueSource(booleans = {true, false})
    void relatedBatchEndpointsRespectRevocation(boolean revoked) throws Exception {
        var resolver = mock(PriceMaskResolver.class);
        var yield = mock(YieldReportService.class);
        var mvc = MockMvcBuilders.standaloneSetup(new ProductionBatchCostController(yield,
                mock(OrderCostBreakdownService.class), resolver, mock(ProductionBatchRepository.class))).build();
        String auth = "Bearer synthetic";
        when(resolver.shouldMaskPrice(auth, PriceSensitive.PURCHASE_PRICE)).thenReturn(revoked);
        var money = new BigDecimal("23.45");
        when(yield.getBatchYieldByNumber("FACT", "PB")).thenReturn(BatchYieldDTO.builder()
                .totalMaterialCost(money).totalCost(money).totalLaborCost(BigDecimal.ONE)
                .steps(List.of(StepYieldDTO.builder().materialCost(money).stepCost(money)
                        .packagingDetail(List.of(java.util.Map.of("cost", money))).auxPotTotalCost(money).build())).build());
        when(yield.getBatchReconcile("FACT", "PB")).thenReturn(CostReconcileResult.builder()
                .standardAuxCostTotal(money).actualAuxCostTotal(money).auxOverCostTotal(money)
                .standardAuxCostPerUnit(money).actualAuxCostPerUnit(money).auxOverCostPerUnit(money)
                .portionCount(BigDecimal.ONE).steps(List.of(CostReconcileResult.StepReconcile.builder()
                        .auxUnitPrice(money).standardAuxCost(money).actualAuxCost(money).auxOverCost(money).build())).build());
        for (String route : List.of("yield-summary", "aux-cost-reconcile")) {
            var response = mvc.perform(get("/api/mobile/FACT/production/batches/PB/" + route)
                    .header("Authorization", auth)).andExpect(status().isOk()).andReturn().getResponse();
            var data = new ObjectMapper().readTree(response.getContentAsByteArray()).path("data");
            assertThat(data.path(route.equals("yield-summary") ? "totalLaborCost" : "portionCount").asInt()).isOne();
            assertThat(data.path("steps").size()).isOne();
            if (revoked) assertThat(data.toString()).doesNotContain("23.45");
            else assertThat(data.toString()).contains("23.45");
        }
    }

    @ParameterizedTest
    @ValueSource(booleans = {true, false})
    void financeBatchGetHonorsPurchasePriceRevocation(boolean revoked) throws Exception {
        var resolver = mock(PriceMaskResolver.class);
        var service = mock(OrderCostBreakdownService.class);
        var controller = new ProductionBatchCostController(mock(YieldReportService.class), service,
                resolver, mock(ProductionBatchRepository.class));
        String auth = "Bearer synthetic";
        when(resolver.shouldMaskOperationalCost(auth)).thenReturn(false);
        when(resolver.shouldMaskPrice(auth, PriceSensitive.PURCHASE_PRICE)).thenReturn(revoked);
        var price = new BigDecimal("12.34");
        var amount = new BigDecimal("24.68");
        var dto = OrderCostBreakdownDTO.builder()
                .rawMaterialCost(amount)
                .rawMaterialDetails(List.of(OrderCostBreakdownDTO.RawMaterialDetail.builder()
                        .batchNumber("RAW").quantity(BigDecimal.valueOf(2)).unit("kg").unitPrice(price).amount(amount).build()))
                .sources(List.of(OrderCostBreakdownDTO.SourceCost.builder().batchName("RAW")
                        .quantity(BigDecimal.valueOf(2)).unitPrice(price).cost(amount)
                        .weightSharePct(BigDecimal.TEN).costSharePct(new BigDecimal("25")).build()))
                .laborCost(BigDecimal.ONE).semiFeedCost(new BigDecimal("7"))
                .semiTransferredCost(new BigDecimal("6")).totalCost(new BigDecimal("99"))
                .perBoxCost(new BigDecimal("9.9")).knownCostSubtotal(new BigDecimal("88"))
                .knownPerBoxCost(new BigDecimal("8.8")).netTotalCost(new BigDecimal("90"))
                .netPerBoxCost(new BigDecimal("9")).sellablePerBoxCost(new BigDecimal("10")).build();
        when(service.computeByBatch("FACT", "PB", false)).thenReturn(dto);

        var response = MockMvcBuilders.standaloneSetup(controller).build()
                .perform(get("/api/mobile/FACT/production/batches/PB/cost-breakdown").header("Authorization", auth))
                .andExpect(status().isOk()).andReturn().getResponse();
        var data = new ObjectMapper().readTree(response.getContentAsByteArray()).path("data");
        assertThat(data.at("/rawMaterialDetails/0/quantity").asInt()).isEqualTo(2);
        assertThat(data.at("/sources/0/weightSharePct").asInt()).isEqualTo(10);
        assertThat(data.path("laborCost").asInt()).isEqualTo(1);
        if (revoked) {
            assertThat(data.path("rawMaterialCost").isNull()).isTrue();
            for (String path : List.of("/semiFeedCost", "/semiTransferredCost", "/totalCost",
                    "/perBoxCost", "/knownCostSubtotal", "/knownPerBoxCost", "/netTotalCost",
                    "/netPerBoxCost", "/sellablePerBoxCost")) {
                assertThat(data.at(path).isNull()).as(path).isTrue();
            }
            assertThat(data.path("priceMasked").asBoolean()).isTrue();
            assertThat(data.toString()).doesNotContain("12.34", "24.68", "99", "88");
            assertThat(data.at("/sources/0/costSharePct").isNumber()).isFalse();
        } else {
            assertThat(data.path("rawMaterialCost").decimalValue()).isEqualByComparingTo(amount);
            assertThat(data.path("totalCost").decimalValue()).isEqualByComparingTo("99");
            assertThat(data.path("knownCostSubtotal").decimalValue()).isEqualByComparingTo("88");
            assertThat(data.path("priceMasked").asBoolean()).isFalse();
            for (String path : List.of("/rawMaterialDetails/0/unitPrice", "/sources/0/unitPrice")) {
                assertThat(data.at(path).decimalValue()).isEqualByComparingTo(price);
            }
            assertThat(data.at("/rawMaterialDetails/0/amount").decimalValue()).isEqualByComparingTo(amount);
            assertThat(data.at("/sources/0/cost").decimalValue()).isEqualByComparingTo(amount);
            assertThat(data.at("/sources/0/costSharePct").asInt()).isEqualTo(25);
        }
        verify(resolver).shouldMaskOperationalCost(auth);
    }
}
