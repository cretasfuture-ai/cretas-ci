package com.cretas.aims.controller;

import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.entity.inventory.PurchaseOrder;
import com.cretas.aims.entity.rd.QuotationTask;
import com.cretas.aims.dto.production.ProductionPlanDTO;
import com.cretas.aims.repository.rd.QuotationTaskRepository;
import com.cretas.aims.service.ProductionPlanService;
import com.cretas.aims.service.inventory.PurchaseService;
import com.cretas.aims.security.PriceMaskResolver;
import org.junit.jupiter.api.Test;
import org.springframework.web.client.RestTemplate;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.util.ReflectionTestUtils.setField;

/** Print builders use real factory-scoped rows and never caller-supplied identity/amount overrides. */
class PrintControllerPayloadScopeContractTest {
    private final PrintController controller = new PrintController(
            mock(RestTemplate.class), "http://localhost:8083", mock(PriceMaskResolver.class));

    @Test
    void purchaseAndProductionBuildersUseFactoryScopedServices() throws Exception {
        PurchaseService purchases = mock(PurchaseService.class);
        PurchaseOrder order = new PurchaseOrder();
        order.setFactoryId("F006");
        order.setOrderNumber("PO-1");
        when(purchases.getPurchaseOrderById("F006", "po-1")).thenReturn(order);
        setField(controller, "purchaseService", purchases);

        ProductionPlanService plans = mock(ProductionPlanService.class);
        ProductionPlanDTO plan = ProductionPlanDTO.builder().id("plan-1").factoryId("F006")
                .planNumber("PT-1").plannedQuantity(java.math.BigDecimal.TEN).plannedUnit("kg").build();
        when(plans.getProductionPlanById("F006", "plan-1")).thenReturn(plan);
        setField(controller, "productionPlanService", plans);

        var payload = (Map<?, ?>) invoke("buildPurchaseOrderPayload", "po-1");
        assertThat(payload.get("orderNumber")).isEqualTo("PO-1");
        assertThat(payload.get("totalAmount")).isEqualTo(order.getTotalAmount());
        assertThat(payload.get("items")).isEqualTo(java.util.List.of());
        assertThat(((Map<?, ?>) invoke("buildProductionTaskPayload", "plan-1")).get("taskNumber")).isEqualTo("PT-1");
    }

    @Test
    void quotationsRespectRecordScopeAndDoNotExposeCosts() throws Exception {
        var quotes = mock(QuotationTaskRepository.class);
        var scope = mock(com.cretas.aims.security.BusinessRowScope.class);
        var quote = new QuotationTask();
        quote.setFactoryId("F006");
        quote.setQuotedBy(7L);
        quote.setFinalPrice(java.math.BigDecimal.TEN);
        when(quotes.findById("q")).thenReturn(java.util.Optional.of(quote));
        when(scope.recordCreatorIds("F006")).thenReturn(java.util.List.of(8L)).thenReturn(java.util.List.of(7L));
        setField(controller, "quotationTaskRepository", quotes);
        setField(controller, "printScope", scope);
        assertThatThrownBy(() -> invoke("buildQuotationPayload", "q")).isInstanceOf(BusinessException.class);
        var payload = (Map<?, ?>) invoke("buildQuotationPayload", "q");
        assertThat(payload.get("totalAmount")).isEqualTo(java.math.BigDecimal.TEN);
        for (String key : java.util.List.of("materialCost","laborCost","totalCost"))
            assertThat(payload.containsKey(key)).isFalse();
    }

    @Test
    void quotationBuilderRejectsCrossFactoryRow() {
        QuotationTaskRepository quotes = mock(QuotationTaskRepository.class);
        QuotationTask quote = new QuotationTask();
        quote.setFactoryId("OTHER");
        when(quotes.findById("q-1")).thenReturn(java.util.Optional.of(quote));
        setField(controller, "quotationTaskRepository", quotes);

        assertThatThrownBy(() -> invoke("buildQuotationPayload", "q-1"))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("不存在或不可访问");
    }

    private Object invoke(String name, String id) throws Exception {
        Method method = PrintController.class.getDeclaredMethod(
                name, String.class, String.class, Map.class);
        method.setAccessible(true);
        try {
            return method.invoke(controller, "F006", id,
                    Map.of("totalAmount", "999999", "items", "forged"));
        } catch (InvocationTargetException e) {
            throw (Exception) e.getCause();
        }
    }
}
