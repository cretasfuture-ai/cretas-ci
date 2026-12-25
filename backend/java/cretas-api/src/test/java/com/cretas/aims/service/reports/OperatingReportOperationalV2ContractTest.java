package com.cretas.aims.service.reports;

import com.cretas.aims.ai.client.PythonLLMClient;
import com.cretas.aims.entity.EquipmentAlert;
import com.cretas.aims.entity.Factory;
import com.cretas.aims.entity.ProductionBatch;
import com.cretas.aims.entity.QualityInspection;
import com.cretas.aims.entity.enums.AlertStatus;
import com.cretas.aims.entity.enums.DeviceAlertLevel;
import com.cretas.aims.entity.enums.FactoryType;
import com.cretas.aims.entity.enums.ProductionBatchStatus;
import com.cretas.aims.entity.enums.PurchaseOrderStatus;
import com.cretas.aims.entity.inventory.PurchaseOrder;
import com.cretas.aims.repository.EquipmentAlertRepository;
import com.cretas.aims.repository.FactoryRepository;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.QualityInspectionRepository;
import com.cretas.aims.repository.config.AIReportPromptConfigRepository;
import com.cretas.aims.repository.inventory.PurchaseOrderRepository;
import com.cretas.aims.service.PermissionService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class OperatingReportOperationalV2ContractTest {
    private static final String FACTORY = "LSMDEMO_TEST";
    private static final LocalDate DAY = LocalDate.of(2026, 12, 24);
    private final ObjectMapper mapper = new ObjectMapper().findAndRegisterModules();
    private final OperatingReportCodec codec = new OperatingReportCodec(mapper);

    private OperatingReportOperationalCollector collectorWithData() {
        var collector = new OperatingReportOperationalCollector();
        var pb = mock(ProductionBatchRepository.class);
        var qi = mock(QualityInspectionRepository.class);
        var po = mock(PurchaseOrderRepository.class);
        var ea = mock(EquipmentAlertRepository.class);

        ProductionBatch b1 = new ProductionBatch();
        b1.setStatus(ProductionBatchStatus.COMPLETED);
        b1.setYieldRate(new BigDecimal("94.50"));
        ProductionBatch b2 = new ProductionBatch();
        b2.setStatus(ProductionBatchStatus.IN_PROGRESS);
        b2.setYieldRate(null);
        when(pb.findByFactoryIdAndCreatedAtBetween(eq(FACTORY), any(), any())).thenReturn(List.of(b1, b2));

        QualityInspection q1 = new QualityInspection();
        q1.setResult("PASS");
        QualityInspection q2 = new QualityInspection();
        q2.setResult("FAIL");
        when(qi.searchForAdminList(eq(FACTORY), isNull(), isNull(), eq(DAY), eq(DAY), isNull(), eq(List.of()), eq(Pageable.unpaged())))
                .thenReturn(new PageImpl<>(List.of(q1, q2)));

        PurchaseOrder p1 = new PurchaseOrder();
        p1.setStatus(PurchaseOrderStatus.COMPLETED);
        PurchaseOrder p2 = new PurchaseOrder();
        p2.setStatus(PurchaseOrderStatus.APPROVED);
        PurchaseOrder p3 = new PurchaseOrder();
        p3.setStatus(PurchaseOrderStatus.CANCELLED);
        when(po.searchListPage(eq(FACTORY), isNull(), isNull(), eq(""), eq(DAY), eq(DAY), eq(Pageable.unpaged())))
                .thenReturn(new PageImpl<>(List.of(p1, p2, p3)));

        EquipmentAlert a1 = new EquipmentAlert();
        a1.setStatus(AlertStatus.ACTIVE);
        a1.setLevel(DeviceAlertLevel.CRITICAL);
        a1.setTriggeredAt(DAY.atTime(10, 0));
        EquipmentAlert a2 = new EquipmentAlert();
        a2.setStatus(AlertStatus.ACTIVE);
        a2.setLevel(DeviceAlertLevel.WARNING);
        a2.setTriggeredAt(DAY.minusDays(5).atTime(10, 0));
        when(ea.findByFactoryIdOrderByTriggeredAtDesc(FACTORY)).thenReturn(List.of(a1, a2));

        ReflectionTestUtils.setField(collector, "productionBatches", pb);
        ReflectionTestUtils.setField(collector, "qualityInspections", qi);
        ReflectionTestUtils.setField(collector, "purchaseOrders", po);
        ReflectionTestUtils.setField(collector, "equipmentAlerts", ea);
        return collector;
    }

    @Test
    void operationalCollectorComputesFourDomainsAndPreservesNullOnEmptyPeriod() {
        var result = collectorWithData().collect(FACTORY, DAY, DAY);
        assertEquals(4, result.sections().size());
        assertEquals(4, result.receipts().size());
        var prod = result.sections().get(0);
        assertEquals("production", prod.id());
        assertFalse(prod.priceSensitive());
        assertEquals(0, new BigDecimal("2").compareTo(prod.metrics().get(0).value()));
        assertEquals(0, new BigDecimal("1").compareTo(prod.metrics().get(1).value()));
        assertEquals(0, new BigDecimal("50").compareTo(prod.metrics().get(2).value()));
        assertEquals(0, new BigDecimal("94.50").compareTo(prod.metrics().get(3).value()));

        var qc = result.sections().get(1);
        assertEquals(0, new BigDecimal("2").compareTo(qc.metrics().get(0).value()));
        assertEquals(0, new BigDecimal("50").compareTo(qc.metrics().get(3).value()));

        var proc = result.sections().get(2);
        assertEquals(0, new BigDecimal("3").compareTo(proc.metrics().get(0).value()));
        assertEquals(0, new BigDecimal("1").compareTo(proc.metrics().get(1).value()));
        assertEquals(0, new BigDecimal("1").compareTo(proc.metrics().get(2).value()));

        var eq = result.sections().get(3);
        assertEquals(0, new BigDecimal("1").compareTo(eq.metrics().get(0).value()));
        assertEquals(0, new BigDecimal("1").compareTo(eq.metrics().get(2).value()));

        // Empty period keeps rates/yield null (never zero).
        var empty = new OperatingReportOperationalCollector();
        var pbEmpty = mock(ProductionBatchRepository.class);
        var qiEmpty = mock(QualityInspectionRepository.class);
        var poEmpty = mock(PurchaseOrderRepository.class);
        var eaEmpty = mock(EquipmentAlertRepository.class);
        when(pbEmpty.findByFactoryIdAndCreatedAtBetween(anyString(), any(), any())).thenReturn(List.of());
        when(qiEmpty.searchForAdminList(anyString(), any(), any(), any(), any(), any(), any(), any())).thenReturn(new PageImpl<>(List.of()));
        when(poEmpty.searchListPage(anyString(), any(), any(), anyString(), any(), any(), any())).thenReturn(new PageImpl<>(List.of()));
        when(eaEmpty.findByFactoryIdOrderByTriggeredAtDesc(anyString())).thenReturn(List.of());
        ReflectionTestUtils.setField(empty, "productionBatches", pbEmpty);
        ReflectionTestUtils.setField(empty, "qualityInspections", qiEmpty);
        ReflectionTestUtils.setField(empty, "purchaseOrders", poEmpty);
        ReflectionTestUtils.setField(empty, "equipmentAlerts", eaEmpty);

        var er = empty.collect(FACTORY, DAY, DAY);
        assertNull(er.sections().get(0).metrics().get(2).value());
        assertNull(er.sections().get(0).metrics().get(3).value());
        assertNull(er.sections().get(1).metrics().get(3).value());
    }

    @Test
    void generatorFlagOffStaysV1AndFlagOnUsesV2FourDomainsAndReasoningConfig() throws Exception {
        Factory factory = new Factory();
        factory.setId(FACTORY);
        factory.setType(FactoryType.FACTORY);
        var factories = mock(FactoryRepository.class);
        when(factories.findById(FACTORY)).thenReturn(Optional.of(factory));

        var collector = mock(OperatingReportCollector.class);
        var input = new OperatingReportAssembler.Input("daily", DAY, DAY, DAY + "T20:00:00", List.of(),
                Map.of("summary", Map.of("orderCount", 1, "totalAmountWithTax", 100)),
                Map.of(), Map.of(), Map.of(), Map.of(), Map.of(), List.of(), Map.of(), List.of(), Map.of());
        when(collector.collect(any(), eq("daily"), eq(DAY), eq(DAY))).thenReturn(input);

        var store = mock(OperatingReportStore.class);
        when(store.save(eq(FACTORY), any(), eq(true))).thenAnswer(inv -> {
            var r = new com.cretas.aims.entity.AIAnalysisResult();
            r.setAnalysisText(codec.encode(inv.getArgument(1)));
            return r;
        });

        var prompts = mock(AIReportPromptConfigRepository.class);
        var model = mock(PythonLLMClient.class);
        when(model.chatForAutomaticReport(any(), anyString(), anyString()))
                .thenReturn(OperatingReportTestResponse.completed());
        when(model.chatForAutomaticReport(any(), anyString(), anyString(), eq("medium"), eq(3072)))
                .thenReturn(OperatingReportTestResponse.completed());

        var gen = new OperatingReportGenerator(factories, mock(PermissionService.class), collector,
                new OperatingReportAssembler(), codec, store, model, prompts);
        ReflectionTestUtils.setField(gen, "operationalCollector", collectorWithData());

        // Flag OFF (default): v1 3-arg call, 12 sections (no ar-ap/ ledger receipt in mock input).
        var v1 = codec.decode(gen.scheduled(FACTORY, "daily", DAY, DAY).getAnalysisText()).orElseThrow();
        assertEquals(12, v1.sections().size());
        verify(model, times(1)).chatForAutomaticReport(any(), anyString(), anyString());
        verify(model, never()).chatForAutomaticReport(any(), anyString(), anyString(), anyString(), anyInt());

        // Flag ON: v2 5-arg call with medium/3072 and 16 sections (12 + 4 operational domains).
        ReflectionTestUtils.setField(gen, "v2Enabled", true);
        var v2 = codec.decode(gen.scheduled(FACTORY, "daily", DAY, DAY).getAnalysisText()).orElseThrow();
        assertEquals(16, v2.sections().size());
        verify(model, times(1)).chatForAutomaticReport(any(), anyString(), anyString(), eq("medium"), eq(3072));
    }

    @Test
    void modelInputV2ExpandsBudgetTo24kWithoutTouchingV1() {
        assertEquals(10_000, OperatingReportModelInput.MAX_CHARS);
        assertEquals(24_000, OperatingReportModelInput.MAX_CHARS_V2);
    }

    @Test
    void blacklakeFactoryRoutesProductionAndQualityToBlacklakeWithoutTouchingLocalTables() throws Exception {
        var collector = new OperatingReportOperationalCollector();
        var pb = mock(ProductionBatchRepository.class);
        var qi = mock(QualityInspectionRepository.class);
        var po = mock(PurchaseOrderRepository.class);
        var ea = mock(EquipmentAlertRepository.class);
        var ext = mock(com.cretas.aims.service.integration.ExternalIntegrationService.class);
        var bl = mock(com.cretas.aims.client.BlacklakeMetricClient.class);

        when(ext.hasActiveIntegration("LIUSHANMEN", com.cretas.aims.service.integration.ExternalSystem.BLACKLAKE))
                .thenReturn(true);
        when(bl.operationalSummary("LIUSHANMEN", DAY.minusDays(9), DAY))
                .thenReturn(new com.cretas.aims.client.BlacklakeMetricClient.OperationalSummary(
                        "answered", "2026-12-25T00:04:50+00:00", false, 8, 299, 14, 33, 241, 0,
                        BigDecimal.ZERO,
                        List.of(
                                new com.cretas.aims.client.BlacklakeMetricClient.UnitTotal("KG", new BigDecimal("73402.07"), BigDecimal.ZERO),
                                new com.cretas.aims.client.BlacklakeMetricClient.UnitTotal("盒", new BigDecimal("67812.5"), BigDecimal.ZERO)
                        )));
        when(po.searchListPage(eq("LIUSHANMEN"), isNull(), isNull(), eq(""), any(), any(), eq(Pageable.unpaged())))
                .thenReturn(new PageImpl<>(List.of()));
        when(ea.findByFactoryIdOrderByTriggeredAtDesc("LIUSHANMEN")).thenReturn(List.of());

        ReflectionTestUtils.setField(collector, "productionBatches", pb);
        ReflectionTestUtils.setField(collector, "qualityInspections", qi);
        ReflectionTestUtils.setField(collector, "purchaseOrders", po);
        ReflectionTestUtils.setField(collector, "equipmentAlerts", ea);
        ReflectionTestUtils.setField(collector, "externalIntegrationService", ext);
        ReflectionTestUtils.setField(collector, "blacklakeMetricClient", bl);

        var result = collector.collect("LIUSHANMEN", DAY.minusDays(9), DAY);
        assertEquals(4, result.sections().size());
        assertEquals("blacklake/operational-summary", result.receipts().get(0).endpoint());
        var prod = result.sections().get(0);
        assertFalse(prod.priceSensitive());
        assertEquals(6, prod.metrics().size()); // 4 counts + 2 separate units (never summed)
        assertEquals("KG", prod.metrics().get(4).unit());
        assertEquals(0, new BigDecimal("73402.07").compareTo(prod.metrics().get(4).value()));
        assertEquals("盒", prod.metrics().get(5).unit());
        assertEquals(0, new BigDecimal("67812.5").compareTo(prod.metrics().get(5).value()));
        var qc = result.sections().get(1);
        assertEquals(0, BigDecimal.ZERO.compareTo(qc.metrics().get(2).value()));
        verifyNoInteractions(pb, qi);
    }

    @Test
    void blacklakeFactoryFailsClosedWithNullMetricsWhenBlacklakeUnavailable() throws Exception {
        var collector = new OperatingReportOperationalCollector();
        var pb = mock(ProductionBatchRepository.class);
        var qi = mock(QualityInspectionRepository.class);
        var po = mock(PurchaseOrderRepository.class);
        var ea = mock(EquipmentAlertRepository.class);
        var ext = mock(com.cretas.aims.service.integration.ExternalIntegrationService.class);
        var bl = mock(com.cretas.aims.client.BlacklakeMetricClient.class);

        when(ext.hasActiveIntegration("LIUSHANMEN", com.cretas.aims.service.integration.ExternalSystem.BLACKLAKE))
                .thenReturn(true);
        when(bl.operationalSummary(eq("LIUSHANMEN"), any(), any()))
                .thenThrow(new java.io.IOException("blacklake unavailable"));
        when(po.searchListPage(eq("LIUSHANMEN"), isNull(), isNull(), eq(""), any(), any(), eq(Pageable.unpaged())))
                .thenReturn(new PageImpl<>(List.of()));
        when(ea.findByFactoryIdOrderByTriggeredAtDesc("LIUSHANMEN")).thenReturn(List.of());

        ReflectionTestUtils.setField(collector, "productionBatches", pb);
        ReflectionTestUtils.setField(collector, "qualityInspections", qi);
        ReflectionTestUtils.setField(collector, "purchaseOrders", po);
        ReflectionTestUtils.setField(collector, "equipmentAlerts", ea);
        ReflectionTestUtils.setField(collector, "externalIntegrationService", ext);
        ReflectionTestUtils.setField(collector, "blacklakeMetricClient", bl);

        var result = collector.collect("LIUSHANMEN", DAY.minusDays(9), DAY);
        assertTrue(result.sections().get(0).metrics().stream().allMatch(m -> m.value() == null));
        assertTrue(result.sections().get(1).metrics().stream().allMatch(m -> m.value() == null));
        assertTrue(result.receipts().get(0).basis().contains("unavailable"));
        verifyNoInteractions(pb, qi);
    }

    @Test
    void blacklakeFullDomainsSplitPriceSensitiveLedgerAndReplaceProcurement() throws Exception {
        var collector = new OperatingReportOperationalCollector();
        var pb = mock(ProductionBatchRepository.class);
        var qi = mock(QualityInspectionRepository.class);
        var po = mock(PurchaseOrderRepository.class);
        var ea = mock(EquipmentAlertRepository.class);
        var ext = mock(com.cretas.aims.service.integration.ExternalIntegrationService.class);
        var bl = mock(com.cretas.aims.client.BlacklakeMetricClient.class);

        when(ext.hasActiveIntegration("LIUSHANMEN", com.cretas.aims.service.integration.ExternalSystem.BLACKLAKE))
                .thenReturn(true);
        when(bl.operationalSummary(eq("LIUSHANMEN"), any(), any()))
                .thenReturn(new com.cretas.aims.client.BlacklakeMetricClient.OperationalSummary(
                        "answered", "2026-12-25T00:04:50+00:00", false, 8, 299, 14, 33, 241, 0,
                        BigDecimal.ZERO,
                        List.of(new com.cretas.aims.client.BlacklakeMetricClient.UnitTotal("KG", new BigDecimal("73402.07"), BigDecimal.ZERO)),
                        new com.cretas.aims.client.BlacklakeMetricClient.WorkOrderStats(459, 200, 100, 15, new BigDecimal("43.57")),
                        new com.cretas.aims.client.BlacklakeMetricClient.FinishedReceiptStats(468,
                                List.of(new com.cretas.aims.client.BlacklakeMetricClient.QtyByUnit("KG", new BigDecimal("5000")))),
                        new com.cretas.aims.client.BlacklakeMetricClient.InventoryStats("2026-12-25", 22, 373, 235, 35, List.of()),
                        new com.cretas.aims.client.BlacklakeMetricClient.ProcurementStats(67, 40, 27),
                        new com.cretas.aims.client.BlacklakeMetricClient.SalesFulfillmentStats(124, 50, 3, new BigDecimal("800000"), new BigDecimal("500000")),
                        new com.cretas.aims.client.BlacklakeMetricClient.BomStats(108, 42),
                        new com.cretas.aims.client.BlacklakeMetricClient.PartnerLedgerStats(23, 30, new BigDecimal("297968.29"), BigDecimal.ZERO, new BigDecimal("12000"))
                ));
        when(ea.findByFactoryIdOrderByTriggeredAtDesc("LIUSHANMEN")).thenReturn(List.of());

        ReflectionTestUtils.setField(collector, "productionBatches", pb);
        ReflectionTestUtils.setField(collector, "qualityInspections", qi);
        ReflectionTestUtils.setField(collector, "purchaseOrders", po);
        ReflectionTestUtils.setField(collector, "equipmentAlerts", ea);
        ReflectionTestUtils.setField(collector, "externalIntegrationService", ext);
        ReflectionTestUtils.setField(collector, "blacklakeMetricClient", bl);

        var result = collector.collect("LIUSHANMEN", DAY.minusDays(9), DAY);
        // production, quality, procurement, blacklakeInventory, blacklakeFulfillment, blacklakeLedger, equipment = 7
        assertEquals(7, result.sections().size());
        var byId = result.sections().stream().collect(java.util.stream.Collectors.toMap(
                OperatingReportSnapshot.Section::id, s -> s));
        assertFalse(byId.get("production").priceSensitive());
        assertFalse(byId.get("quality").priceSensitive());
        assertFalse(byId.get("procurement").priceSensitive());
        assertFalse(byId.get("blacklakeInventory").priceSensitive());
        assertFalse(byId.get("blacklakeFulfillment").priceSensitive());
        assertTrue(byId.get("blacklakeLedger").priceSensitive());
        assertEquals(0, new BigDecimal("35").compareTo(byId.get("blacklakeInventory").metrics().get(3).value()));
        assertEquals(0, new BigDecimal("67").compareTo(byId.get("procurement").metrics().get(0).value()));
        verifyNoInteractions(pb, qi, po);
    }
}
