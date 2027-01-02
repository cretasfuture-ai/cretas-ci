package com.cretas.aims.service.execution;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.impl.material.MaterialBatchQueryTool;
import com.cretas.aims.ai.tool.impl.quality.QualityCheckQueryTool;
import com.cretas.aims.ai.tool.impl.report.ReportProductionTool;
import com.cretas.aims.ai.tool.impl.report.ReportTrendsTool;
import com.cretas.aims.ai.tool.impl.shipment.ShipmentStatsQueryTool;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.dto.common.PageRequest;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.entity.MaterialBatch;
import com.cretas.aims.entity.MaterialConsumption;
import com.cretas.aims.entity.QualityInspection;
import com.cretas.aims.entity.enums.SalesDeliveryStatus;
import com.cretas.aims.entity.inventory.SalesDeliveryItem;
import com.cretas.aims.entity.inventory.SalesDeliveryRecord;
import com.cretas.aims.repository.FactoryTimezoneRepository;
import com.cretas.aims.repository.MaterialBatchRepository;
import com.cretas.aims.repository.MaterialConsumptionRepository;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.repository.RawMaterialTypeRepository;
import com.cretas.aims.repository.inventory.SalesDeliveryItemRepository;
import com.cretas.aims.repository.inventory.SalesDeliveryRecordRepository;
import com.cretas.aims.security.PriceFieldResponseAdvice;
import com.cretas.aims.security.PriceMaskResolver;
import com.cretas.aims.security.PriceSensitive;
import com.cretas.aims.service.MaterialBatchService;
import com.cretas.aims.service.QualityInspectionService;
import com.cretas.aims.service.ReportService;
import com.cretas.aims.service.ShipmentRecordService;
import com.cretas.aims.service.entity.FactoryEntityResolver;
import com.cretas.aims.service.factory.WarehouseResolver;
import com.cretas.aims.service.impl.BatchConsumptionServiceImpl;
import com.cretas.aims.service.impl.ResultFormatterServiceImpl;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import com.cretas.aims.service.orchestration.BomExpansionService;
import com.cretas.aims.service.report.impl.ProductionReportServiceImpl;
import com.cretas.aims.utils.IntentLogPrivacy;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.data.domain.Page;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class Track3eJavaBugsContractTest {

    private final ObjectMapper mapper = new ObjectMapper();

    // ========== Bug 1: B193 / B355-S3A~1 / B835 ==========

    @Test
    void filterValidatorIgnoresEmptyArrayAndFalseButStillRejectsW41() {
        Map<String, Object> schema = Map.of(
                "type", "object",
                "properties", Map.of(
                        "period", Map.of("type", "string", "enum", List.of("today", "week", "month"))));

        Map<String, Object> bogusArgs = new LinkedHashMap<>();
        bogusArgs.put("period", List.of());
        bogusArgs.put("week", Boolean.FALSE);
        bogusArgs.put("startDate", "[]");
        bogusArgs.put("endDate", "false");
        List<String> ignoredPeriods = ReflectionTestUtils.invokeMethod(
                ToolDispatchService.class, "unsupportedPeriods", schema, bogusArgs);
        assertThat(ignoredPeriods).isEmpty();

        List<String> rejectedWeek = ReflectionTestUtils.invokeMethod(
                ToolDispatchService.class, "unsupportedPeriods", schema, Map.of("week", "W41"));
        assertThat(rejectedWeek).containsExactly("W41");

        List<String> bogusConditions = List.of("", "  ", "[]", "false", "null");
        List<String> remainingBogus = ReflectionTestUtils.invokeMethod(
                ToolDispatchService.class, "remainingUnsupportedConditions",
                bogusConditions, schema, Map.of(), LocalDateTime.of(2026, 12, 25, 10, 0));
        assertThat(remainingBogus).isEmpty();

        List<String> realAndBogus = List.of("[]", "false", "永辉供应商");
        List<String> remainingReal = ReflectionTestUtils.invokeMethod(
                ToolDispatchService.class, "remainingUnsupportedConditions",
                realAndBogus, schema, Map.of(), LocalDateTime.of(2026, 12, 25, 10, 0));
        assertThat(remainingReal).containsExactly("永辉供应商");
    }

    // ========== Bug 2: B627 ==========

    @Test
    void qualityCheckQueryListsFullPageOfTwentyInsteadOfTruncatingToThree() throws Exception {
        QualityCheckQueryTool tool = new QualityCheckQueryTool();
        QualityInspectionService qcService = mock(QualityInspectionService.class);
        ReflectionTestUtils.setField(tool, "objectMapper", mapper);
        ReflectionTestUtils.setField(tool, "qualityInspectionService", qcService);
        ReflectionTestUtils.setField(tool, "productionBatchRepository", mock(ProductionBatchRepository.class));
        ReflectionTestUtils.setField(tool, "materialBatchRepository", mock(MaterialBatchRepository.class));

        List<QualityInspection> rows = new ArrayList<>();
        for (int i = 0; i < 20; i++) {
            QualityInspection qi = new QualityInspection();
            qi.setId("qc-" + i);
            qi.setFactoryId("F006");
            qi.setResult("PASS");
            qi.setPassRate(new BigDecimal("98.0"));
            rows.add(qi);
        }
        when(qcService.getInspectionsFiltered(eq("F006"), any(), any(), any(), any(), any(), any(PageRequest.class)))
                .thenReturn(PageResponse.of(rows, 1, 20, 36L));

        String raw = tool.execute(ToolCall.of("1", "quality_check_query", "{\"page\":1,\"size\":20}"),
                Map.of("factoryId", "F006", "userId", 1L));
        JsonNode data = mapper.readTree(raw).path("data");
        String message = data.path("message").asText();

        assertThat(data.path("content")).hasSize(20);
        assertThat(message).contains("总计 36 条（第 1 页，本次列出 20 条）");
        assertThat(message.lines().filter(l -> l.contains(". 批次: ")).count()).isEqualTo(20);
        assertThat(message).contains("另有 16 条未列出");
    }

    // ========== Bug 3: B607 ==========

    @Test
    void materialBatchFormatterShowsPricesForAdminAndMasksForViewer() {
        ResultFormatterServiceImpl formatter = new ResultFormatterServiceImpl();
        PriceFieldResponseAdvice priceView = mock(PriceFieldResponseAdvice.class);
        when(priceView.maskedViewFor(any(), any())).thenAnswer(inv -> inv.getArgument(0));
        when(priceView.showsSpec(1L, PriceFieldResponseAdvice.PRICE_VIEW_PERMISSION)).thenReturn(true);
        when(priceView.showsSpec(1L, PriceSensitive.PURCHASE_OR_FINANCE)).thenReturn(true);
        when(priceView.showsSpec(2L, PriceFieldResponseAdvice.PRICE_VIEW_PERMISSION)).thenReturn(false);
        when(priceView.showsSpec(2L, PriceSensitive.PURCHASE_OR_FINANCE)).thenReturn(false);
        // B835: viewer with module read (procurement:read / finance:read) but NO procurement:price:view
        when(priceView.showsSpec(3L, PriceFieldResponseAdvice.PRICE_VIEW_PERMISSION)).thenReturn(false);
        when(priceView.showsSpec(3L, PriceSensitive.PURCHASE_OR_FINANCE)).thenReturn(true);
        ReflectionTestUtils.setField(formatter, "priceView", priceView);

        Map<String, Object> row = new LinkedHashMap<>();
        row.put("batchNumber", "MB-20261201-01");
        row.put("materialName", "牛前腱");
        row.put("currentQuantity", new BigDecimal("50"));
        row.put("quantityUnit", "kg");
        row.put("status", "AVAILABLE");
        row.put("unitPrice", new BigDecimal("42.50"));
        row.put("totalPrice", new BigDecimal("2125.00"));
        Map<String, Object> data = Map.of("content", List.of(row), "totalElements", 1);

        IntentExecuteResponse adminReply = formatter.formatAndSet(
                IntentExecuteResponse.builder()
                        .intentCode("MATERIAL_BATCH_QUERY")
                        .intentCategory("MATERIAL")
                        .status("SUCCESS")
                        .resultData(data)
                        .build(),
                1L);
        assertThat(adminReply.getFormattedText()).contains("单价 ¥42.50", "金额 ¥2,125.00");

        IntentExecuteResponse viewerReply = formatter.formatAndSet(
                IntentExecuteResponse.builder()
                        .intentCode("MATERIAL_BATCH_QUERY")
                        .intentCategory("MATERIAL")
                        .status("SUCCESS")
                        .resultData(data)
                        .build(),
                2L);
        assertThat(viewerReply.getFormattedText())
                .contains("MB-20261201-01", "牛前腱")
                .doesNotContain("42.50", "2,125.00", "单价", "金额");

        // B835: even when only totalValue is populated (unitPrice/totalPrice null), viewer with
        // module read but no procurement:price:view must never receive 金额 ¥885.00 in message/formattedText.
        Map<String, Object> totalValueOnlyRow = new LinkedHashMap<>();
        totalValueOnlyRow.put("batchNumber", "MT-20261217-8899");
        totalValueOnlyRow.put("materialName", "牛前腱");
        totalValueOnlyRow.put("currentQuantity", new BigDecimal("10"));
        totalValueOnlyRow.put("quantityUnit", "kg");
        totalValueOnlyRow.put("status", "AVAILABLE");
        totalValueOnlyRow.put("unitPrice", null);
        totalValueOnlyRow.put("totalPrice", null);
        totalValueOnlyRow.put("totalValue", new BigDecimal("885.00"));
        Map<String, Object> tvData = Map.of("content", List.of(totalValueOnlyRow), "totalElements", 1);

        IntentExecuteResponse moduleReadViewerReply = formatter.formatAndSet(
                IntentExecuteResponse.builder()
                        .intentCode("MATERIAL_BATCH_QUERY")
                        .intentCategory("MATERIAL")
                        .status("SUCCESS")
                        .resultData(tvData)
                        .build(),
                3L);
        assertThat(moduleReadViewerReply.getFormattedText())
                .contains("MT-20261217-8899", "牛前腱")
                .doesNotContain("885", "单价", "金额");

        IntentExecuteResponse authorizedTotalValueReply = formatter.formatAndSet(
                IntentExecuteResponse.builder()
                        .intentCode("MATERIAL_BATCH_QUERY")
                        .intentCategory("MATERIAL")
                        .status("SUCCESS")
                        .resultData(tvData)
                        .build(),
                1L);
        assertThat(authorizedTotalValueReply.getFormattedText()).contains("金额 ¥885.00");
    }

    @Test
    @SuppressWarnings("unchecked")
    void b835MaskedViewForStripsTotalValueOnPlainBatchMapsForViewer() {
        PriceFieldResponseAdvice advice = new PriceFieldResponseAdvice();
        com.cretas.aims.repository.UserRepository userRepo = mock(com.cretas.aims.repository.UserRepository.class);
        com.cretas.aims.service.PermissionService permService = mock(com.cretas.aims.service.PermissionService.class);
        ReflectionTestUtils.setField(advice, "userRepository", userRepo);
        ReflectionTestUtils.setField(advice, "permissionService", permService);

        com.cretas.aims.entity.User viewer = new com.cretas.aims.entity.User();
        viewer.setId(20L);
        viewer.setFactoryId("F006");
        viewer.setRoleCode("viewer");
        viewer.setIsActive(true);
        when(userRepo.findByIdAndFactoryId(20L, "F006")).thenReturn(Optional.of(viewer));
        when(userRepo.findById(20L)).thenReturn(Optional.of(viewer));
        when(permService.hasPermission(viewer, PriceFieldResponseAdvice.PRICE_VIEW_PERMISSION)).thenReturn(false);
        when(permService.hasPermission(viewer, PriceFieldResponseAdvice.FINANCE_READ_PERMISSION)).thenReturn(false);
        when(permService.hasConfiguredPermission(eq(viewer), eq("procurement:read"), any())).thenReturn(false);
        when(permService.hasConfiguredPermission(eq(viewer), eq(PriceSensitive.FINANCE), any())).thenReturn(false);

        com.cretas.aims.entity.User admin = new com.cretas.aims.entity.User();
        admin.setId(1L);
        admin.setFactoryId("F006");
        admin.setRoleCode("factory_super_admin");
        admin.setIsActive(true);
        when(userRepo.findByIdAndFactoryId(1L, "F006")).thenReturn(Optional.of(admin));
        when(userRepo.findById(1L)).thenReturn(Optional.of(admin));
        when(permService.hasPermission(eq(admin), org.mockito.ArgumentMatchers.anyString())).thenReturn(true);
        when(permService.hasConfiguredPermission(eq(admin), org.mockito.ArgumentMatchers.anyString(), any())).thenReturn(true);
        when(permService.hasFreshFinanceRead(admin)).thenReturn(true);

        Map<String, Object> row = new LinkedHashMap<>();
        row.put("batchNumber", "MT-20261217-8899");
        row.put("materialName", "牛前腱");
        row.put("unitPrice", new BigDecimal("88.50"));
        row.put("totalPrice", new BigDecimal("885.00"));
        row.put("totalValue", new BigDecimal("885"));
        Map<String, Object> page = Map.of("content", List.of(row), "totalElements", 1);

        Map<String, Object> viewerView;
        var viewerActor = new com.cretas.aims.security.AuthenticatedActor(
                com.cretas.aims.security.AuthenticatedActorType.FACTORY_USER, 20L, "F006", "viewer");
        try (var ignored = com.cretas.aims.security.AuthenticatedActor.trustedAsyncScope(viewerActor)) {
            viewerView = (Map<String, Object>) advice.maskedViewFor(page, 20L);
        }
        Map<String, Object> viewerRow = ((List<Map<String, Object>>) viewerView.get("content")).get(0);
        assertThat(viewerRow.get("unitPrice")).isNull();
        assertThat(viewerRow.get("totalPrice")).isNull();
        assertThat(viewerRow.get("totalValue")).isNull();

        Map<String, Object> adminView;
        var adminActor = new com.cretas.aims.security.AuthenticatedActor(
                com.cretas.aims.security.AuthenticatedActorType.FACTORY_USER, 1L, "F006", "factory_super_admin");
        try (var ignored = com.cretas.aims.security.AuthenticatedActor.trustedAsyncScope(adminActor)) {
            adminView = (Map<String, Object>) advice.maskedViewFor(page, 1L);
        }
        Map<String, Object> adminRow = ((List<Map<String, Object>>) adminView.get("content")).get(0);
        assertThat(adminRow.get("unitPrice")).isEqualTo(new BigDecimal("88.50"));
        assertThat(adminRow.get("totalPrice")).isEqualTo(new BigDecimal("885.00"));
        assertThat(adminRow.get("totalValue")).isEqualTo(new BigDecimal("885"));
    }

    @Test
    @SuppressWarnings("unchecked")
    void b835ViewerWithModuleReadButNoPriceViewGetsMaskedJsonEverywhere() throws Exception {
        PriceFieldResponseAdvice advice = new PriceFieldResponseAdvice();
        com.cretas.aims.repository.UserRepository userRepo = mock(com.cretas.aims.repository.UserRepository.class);
        com.cretas.aims.service.PermissionService permService = mock(com.cretas.aims.service.PermissionService.class);
        ReflectionTestUtils.setField(advice, "userRepository", userRepo);
        ReflectionTestUtils.setField(advice, "permissionService", permService);

        com.cretas.aims.entity.User viewer = new com.cretas.aims.entity.User();
        viewer.setId(1561L);
        viewer.setFactoryId("F006");
        viewer.setRoleCode("viewer");
        viewer.setIsActive(true);
        when(userRepo.findByIdAndFactoryId(1561L, "F006")).thenReturn(Optional.of(viewer));
        when(userRepo.findById(1561L)).thenReturn(Optional.of(viewer));
        // F006 viewer holds module read (procurement:read / finance:read) but NOT procurement:price:view
        when(permService.hasPermission(viewer, PriceFieldResponseAdvice.PRICE_VIEW_PERMISSION)).thenReturn(false);
        when(permService.hasPermission(viewer, PriceFieldResponseAdvice.FINANCE_READ_PERMISSION)).thenReturn(false);
        when(permService.hasConfiguredPermission(eq(viewer), eq("procurement:read"), any())).thenReturn(true);
        when(permService.hasConfiguredPermission(eq(viewer), eq(PriceSensitive.FINANCE), any())).thenReturn(true);

        var viewerActor = new com.cretas.aims.security.AuthenticatedActor(
                com.cretas.aims.security.AuthenticatedActorType.FACTORY_USER, 1561L, "F006", "viewer");
        var req = new org.springframework.mock.web.MockHttpServletRequest();
        req.setAttribute("userId", 1561L);
        req.setAttribute(com.cretas.aims.security.AuthenticatedActor.REQUEST_ATTRIBUTE, viewerActor);
        var serverReq = new org.springframework.http.server.ServletServerHttpRequest(req);

        com.cretas.aims.dto.material.MaterialBatchDTO detailDto = com.cretas.aims.dto.material.MaterialBatchDTO.builder()
                .id("mb-1").batchNumber("MB-1").factoryId("F006")
                .unitPrice(new BigDecimal("88.5")).totalPrice(new BigDecimal("1770.0")).totalValue(new BigDecimal("1770.0"))
                .build();
        var listPage = com.cretas.aims.dto.common.PageResponse.of(List.of(detailDto), 1, 5, 1L);

        ObjectMapper json = new ObjectMapper().findAndRegisterModules();
        try {
            // 1. GET /material-batches?page=1&size=5
            var listOut = advice.beforeBodyWrite(com.cretas.aims.dto.common.ApiResponse.success(listPage),
                    null, org.springframework.http.MediaType.APPLICATION_JSON, null, serverReq, null);
            JsonNode listRow = json.readTree(json.writeValueAsBytes(listOut)).at("/data/content/0");
            assertThat(listRow.path("unitPrice").isNull()).isTrue();
            assertThat(listRow.path("totalPrice").isNull()).isTrue();
            assertThat(listRow.path("totalValue").isNull()).isTrue();

            // 2. GET /material-batches/{id}
            com.cretas.aims.security.PriceSensitiveContext.clear();
            var detailOut = advice.beforeBodyWrite(com.cretas.aims.dto.common.ApiResponse.success(
                    com.cretas.aims.dto.material.MaterialBatchDTO.builder()
                            .id("mb-2").batchNumber("MB-2").factoryId("F006")
                            .unitPrice(new BigDecimal("88.5")).totalPrice(new BigDecimal("1770.0"))
                            .totalValue(new BigDecimal("1770.0")).build()),
                    null, org.springframework.http.MediaType.APPLICATION_JSON, null, serverReq, null);
            JsonNode detailNode = json.readTree(json.writeValueAsBytes(detailOut)).path("data");
            assertThat(detailNode.path("unitPrice").isNull()).isTrue();
            assertThat(detailNode.path("totalPrice").isNull()).isTrue();
            assertThat(detailNode.path("totalValue").isNull()).isTrue();

            // 3. AI MATERIAL_BATCH_QUERY resultData.content[0] (HTTP advice)
            com.cretas.aims.security.PriceSensitiveContext.clear();
            Map<String, Object> rawRow = new LinkedHashMap<>();
            rawRow.put("id", "mb-3");
            rawRow.put("batchNumber", "MB-3");
            rawRow.put("factoryId", "F006");
            rawRow.put("unitPrice", new BigDecimal("88.5"));
            rawRow.put("totalPrice", new BigDecimal("1770.0"));
            rawRow.put("totalValue", new BigDecimal("1770.0"));
            IntentExecuteResponse aiReply = IntentExecuteResponse.builder()
                    .intentCode("MATERIAL_BATCH_QUERY").status("SUCCESS")
                    .resultData(Map.of("content", List.of(rawRow))).build();
            var aiOut = advice.beforeBodyWrite(com.cretas.aims.dto.common.ApiResponse.success(aiReply),
                    null, org.springframework.http.MediaType.APPLICATION_JSON, null, serverReq, null);
            JsonNode aiRow = json.readTree(json.writeValueAsBytes(aiOut)).at("/data/resultData/content/0");
            assertThat(aiRow.path("unitPrice").isNull()).isTrue();
            assertThat(aiRow.path("totalPrice").isNull()).isTrue();
            assertThat(aiRow.path("totalValue").isNull()).isTrue();

            // 4. maskedViewFor with bound ToolPriceDecision (PURCHASE_OR_FINANCE=true, PRICE_VIEW_PERMISSION=false)
            try (var ignored = com.cretas.aims.security.AuthenticatedActor.trustedAsyncScope(viewerActor)) {
                var decision = advice.toolPriceDecision(viewerActor);
                try (var bound = decision.bind()) {
                    Map<String, Object> view = (Map<String, Object>) advice.maskedViewFor(
                            Map.of("content", List.of(rawRow)), 1561L);
                    Map<String, Object> viewRow = ((List<Map<String, Object>>) view.get("content")).get(0);
                    assertThat(viewRow.get("unitPrice")).isNull();
                    assertThat(viewRow.get("totalPrice")).isNull();
                    assertThat(viewRow.get("totalValue")).isNull();
                }
            }
        } finally {
            com.cretas.aims.security.PriceSensitiveContext.clear();
        }
    }

    // ========== Bug 4: B333 / B411 ==========

    @Test
    void shipmentStatsUsesFullCalendarMonthAndReadsSalesDeliveryRecordsWhenLegacyTableEmpty() throws Exception {
        ShipmentStatsQueryTool tool = new ShipmentStatsQueryTool();
        ShipmentRecordService legacyService = mock(ShipmentRecordService.class);
        FactoryTimezoneRepository tzRepo = mock(FactoryTimezoneRepository.class);
        SalesDeliveryRecordRepository deliveryRepo = mock(SalesDeliveryRecordRepository.class);
        SalesDeliveryItemRepository itemRepo = mock(SalesDeliveryItemRepository.class);

        when(tzRepo.findTimezoneByFactoryId("F006")).thenReturn(Optional.of("Asia/Shanghai"));
        LocalDate expectedStart = LocalDate.of(2026, 12, 1);
        LocalDate expectedEnd = LocalDate.of(2026, 12, 31);
        when(legacyService.searchFiltered(eq("F006"), isNull(), isNull(),
                eq(expectedStart), eq(expectedEnd), eq(0), anyInt()))
                .thenReturn(Page.empty());

        SalesDeliveryRecord d1 = new SalesDeliveryRecord();
        d1.setId("sdr-1");
        d1.setFactoryId("F006");
        d1.setStatus(SalesDeliveryStatus.SHIPPED);
        d1.setDeliveryDate(LocalDate.of(2026, 12, 28));
        SalesDeliveryRecord d2 = new SalesDeliveryRecord();
        d2.setId("sdr-2");
        d2.setFactoryId("F006");
        d2.setStatus(SalesDeliveryStatus.DELIVERED);
        d2.setDeliveryDate(LocalDate.of(2026, 12, 10));
        when(deliveryRepo.findForShipmentStats("F006", null, expectedStart, expectedEnd))
                .thenReturn(List.of(d1, d2));

        SalesDeliveryItem item1 = new SalesDeliveryItem();
        item1.setDeliveryRecordId("sdr-1");
        item1.setDeliveredQuantity(new BigDecimal("10"));
        item1.setUnit("盒");
        SalesDeliveryItem item2 = new SalesDeliveryItem();
        item2.setDeliveryRecordId("sdr-2");
        item2.setDeliveredQuantity(new BigDecimal("25"));
        item2.setUnit("kg");
        when(itemRepo.findByDeliveryRecordIdIn(List.of("sdr-1", "sdr-2")))
                .thenReturn(List.of(item1, item2));

        ReflectionTestUtils.setField(tool, "objectMapper", mapper);
        ReflectionTestUtils.setField(tool, "shipmentRecordService", legacyService);
        ReflectionTestUtils.setField(tool, "factoryTimezoneRepository", tzRepo);
        ReflectionTestUtils.setField(tool, "salesDeliveryRecordRepository", deliveryRepo);
        ReflectionTestUtils.setField(tool, "salesDeliveryItemRepository", itemRepo);
        ReflectionTestUtils.setField(tool, "clock",
                Clock.fixed(Instant.parse("2026-12-15T04:00:00Z"), ZoneOffset.UTC));

        String raw = tool.execute(ToolCall.of("1", "shipment_stats_query", "{\"period\":\"month\"}"),
                Map.of("factoryId", "F006", "userId", 1L));
        JsonNode data = mapper.readTree(raw).path("data");

        assertThat(data.path("stats").path("total").asInt()).isEqualTo(2);
        assertThat(data.path("stats").path("shipped").asInt()).isEqualTo(1);
        assertThat(data.path("stats").path("delivered").asInt()).isEqualTo(1);
        assertThat(data.path("quantitiesByUnit").path("盒").decimalValue()).isEqualByComparingTo("10");
        assertThat(data.path("quantitiesByUnit").path("kg").decimalValue()).isEqualByComparingTo("25");
        assertThat(data.path("summary").asText()).contains("2026-12-01 至 2026-12-31", "单据总计2条");
    }

    // ========== Bug 5: B314 / B423 / B689 ==========

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.CsvSource({"en-US,boxes", "it-IT,confezioni"})
    void productionUnitsUseExistingTranslationsAndPreserveUnknownUnits(String locale, String boxes) {
        try (var ignored = com.cretas.aims.i18n.RequestLocaleContext.bind(locale)) {
            var formatter = new ResultFormatterServiceImpl();
            var response = IntentExecuteResponse.builder().intentCode("REPORT_PRODUCTION").intentCategory("REPORT")
                    .status("SUCCESS").resultData(Map.of("data", Map.of("totalOutput", 100, "outputUnit", "盒",
                            "dailyOutput", List.of(Map.of("date", "2026-12-16", "output", 100))))).build();
            assertThat(formatter.format(response)).contains("100 " + boxes, "100 " + boxes + " (12-16)")
                    .doesNotContain("盒", "kg");
            response.setResultData(Map.of("data", Map.of("outputByUnit", Map.of("盒", 100, "crate-X", 7))));
            assertThat(formatter.format(response)).contains("100 " + boxes, "7 crate-X").doesNotContain("107", "盒");
        }
    }

    @Test
    void productionReportPreservesSingleUnitAndGroupsMixedUnitsWithoutSummingAsKg() {
        ProductionPlanRepository planRepo = mock(ProductionPlanRepository.class);
        ProductionReportServiceImpl service = new ProductionReportServiceImpl(
                planRepo, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null);

        LocalDate start = LocalDate.of(2026, 12, 1);
        LocalDate end = LocalDate.of(2026, 12, 1);
        when(planRepo.sumOutputByUnitBetweenDates(eq("F006"), any(), any()))
                .thenReturn(Collections.singletonList(new Object[]{"盒", new BigDecimal("100")}));
        when(planRepo.calculateTotalCostBetweenDates(eq("F006"), any(), any()))
                .thenReturn(BigDecimal.ZERO);
        when(planRepo.calculateOutputBetweenDates(eq("F006"), any(), any()))
                .thenReturn(new BigDecimal("100"));

        Map<String, Object> singleUnitReport = service.getProductionReport("F006", start, end);
        assertThat(singleUnitReport).containsEntry("outputUnit", "盒")
                .containsEntry("outputMixedUnits", false)
                .containsEntry("totalOutput", new BigDecimal("100"));

        ResultFormatterServiceImpl formatter = new ResultFormatterServiceImpl();
        String singleFormatted = formatter.format(IntentExecuteResponse.builder()
                .intentCode("REPORT_PRODUCTION")
                .intentCategory("REPORT")
                .status("SUCCESS")
                .resultData(Map.of("startDate", "2026-12-01", "endDate", "2026-12-01", "data", singleUnitReport))
                .build());
        assertThat(singleFormatted).contains("总产量: 100 盒").doesNotContain("kg");

        // Mixed units case (2026-10: kg + 袋 + 盒)
        when(planRepo.sumOutputByUnitBetweenDates(eq("F006"), any(), any()))
                .thenReturn(List.of(
                        new Object[]{"kg", new BigDecimal("10000")},
                        new Object[]{"袋", new BigDecimal("506")},
                        new Object[]{"盒", new BigDecimal("100")}));
        Map<String, Object> mixedReport = service.getProductionReport("F006", start, end);
        assertThat(mixedReport).containsEntry("outputMixedUnits", true);
        assertThat(mixedReport.get("totalOutput")).isNull();

        String mixedFormatted = formatter.format(IntentExecuteResponse.builder()
                .intentCode("REPORT_PRODUCTION")
                .intentCategory("REPORT")
                .status("SUCCESS")
                .resultData(Map.of("startDate", "2026-10-01", "endDate", "2026-10-31", "data", mixedReport))
                .build());
        assertThat(mixedFormatted)
                .contains("不混加", "10,000 kg", "506 袋", "100 盒")
                .doesNotContain("10,606");

        // Verify ReportProductionTool retains unit fields when operational cost is masked
        ReportProductionTool tool = new ReportProductionTool();
        ReportService reportService = mock(ReportService.class);
        PriceMaskResolver maskResolver = mock(PriceMaskResolver.class);
        when(maskResolver.shouldMaskOperationalCost()).thenReturn(true);
        when(reportService.getProductionReport(eq("F006"), any(), any())).thenReturn(mixedReport);
        ReflectionTestUtils.setField(tool, "reportService", reportService);
        ReflectionTestUtils.setField(tool, "priceMaskResolver", maskResolver);
        ReflectionTestUtils.setField(tool, "externalIntegrationService", mock(ExternalIntegrationService.class));
        ReflectionTestUtils.setField(tool, "clock", Clock.fixed(Instant.parse("2026-12-25T00:00:00Z"), ZoneOffset.UTC));

        Map<String, Object> toolResult = ReflectionTestUtils.invokeMethod(
                tool, "doExecute", "F006", new HashMap<>(Map.of("period", "month")), Map.of());
        @SuppressWarnings("unchecked")
        Map<String, Object> maskedData = (Map<String, Object>) toolResult.get("data");
        assertThat(maskedData).containsKeys("outputByUnit", "outputMixedUnits")
                .doesNotContainKey("totalCost");
    }

    // ========== Bug 6: B877 ==========

    @Test
    @SuppressWarnings("unchecked")
    void consumptionSummaryIncludesRowsWhoseMaterialTypeIdIsNull() {
        MaterialConsumptionRepository consumptionRepo = mock(MaterialConsumptionRepository.class);
        MaterialBatchRepository batchRepo = mock(MaterialBatchRepository.class);
        RawMaterialTypeRepository typeRepo = mock(RawMaterialTypeRepository.class);
        when(typeRepo.findById(any())).thenReturn(Optional.empty());

        MaterialConsumption c1 = new MaterialConsumption();
        c1.setFactoryId("F006");
        c1.setProductionBatchId(16003L);
        c1.setBatchId("mb-1");
        c1.setMaterialTypeId(null); // missing directly on consumption row
        c1.setQuantity(new BigDecimal("12.5"));
        c1.setUnitPrice(new BigDecimal("10"));
        c1.setTotalCost(new BigDecimal("125"));

        MaterialBatch mb = new MaterialBatch();
        mb.setId("mb-1");
        mb.setFactoryId("F006");
        mb.setMaterialTypeId("RMT-chicken");
        mb.setBatchNumber("MB-CHICKEN-01");

        when(consumptionRepo.findByProductionBatchIdAndFactoryId(16003L, "F006")).thenReturn(List.of(c1));
        when(batchRepo.findAllById(Set.of("mb-1"))).thenReturn(List.of(mb));

        BatchConsumptionServiceImpl service = new BatchConsumptionServiceImpl(
                mock(BomExpansionService.class),
                mock(MaterialBatchService.class),
                batchRepo,
                consumptionRepo,
                mock(ProductionBatchRepository.class),
                typeRepo,
                mock(WarehouseResolver.class));

        Map<String, Object> summary = service.getConsumptionSummary("F006", 16003L);
        List<Map<String, Object>> items = (List<Map<String, Object>>) summary.get("items");
        assertThat(items).hasSize(1);
        assertThat(items.get(0).get("materialTypeId")).isEqualTo("RMT-chicken");
        assertThat((BigDecimal) items.get(0).get("actualQty")).isEqualByComparingTo("12.5");
        assertThat(summary.get("overallAchievementRate")).isNull();
    }

    // ========== Bug 7: B847 ==========

    @Test
    void toolLogsRedactRawUserInputWithSha256Fingerprint() throws Exception {
        String secretQuery = "青瓷秘密查牛前腱库存单价12345";
        String expectedHash = HexFormat.of().formatHex(
                MessageDigest.getInstance("SHA-256").digest(secretQuery.getBytes(StandardCharsets.UTF_8)));

        Map<String, Object> redacted = IntentLogPrivacy.safeParamsSummary(Map.of(
                "userInput", secretQuery,
                "originalUserInput", secretQuery,
                "period", "month"));
        assertThat(redacted.get("period")).isEqualTo("month");
        assertThat(String.valueOf(redacted.get("userInput")))
                .contains("inputHash=" + expectedHash, "inputLength=" + secretQuery.length())
                .doesNotContain(secretQuery);
        assertThat(String.valueOf(redacted.get("originalUserInput")))
                .contains("inputHash=" + expectedHash, "inputLength=" + secretQuery.length())
                .doesNotContain(secretQuery);

        MaterialBatchQueryTool materialTool = new MaterialBatchQueryTool();
        MaterialBatchService batchService = mock(MaterialBatchService.class);
        FactoryEntityResolver resolver = mock(FactoryEntityResolver.class);
        var catalogCtor = FactoryEntityResolver.ReadCatalog.class.getDeclaredConstructor(
                com.cretas.aims.service.entity.EntityKind.class, Map.class, List.class);
        catalogCtor.setAccessible(true);
        FactoryEntityResolver.ReadCatalog emptyCatalog = catalogCtor.newInstance(
                com.cretas.aims.service.entity.EntityKind.MATERIAL, Map.of(), List.of());
        when(resolver.materialReadCatalog("F006")).thenReturn(emptyCatalog);
        when(batchService.getMaterialBatchList(eq("F006"), any(), any()))
                .thenReturn(PageResponse.of(List.of(), 1, 10, 0L));
        ReflectionTestUtils.setField(materialTool, "materialBatchService", batchService);
        ReflectionTestUtils.setField(materialTool, "entityResolver", resolver);

        Logger logger = (Logger) LoggerFactory.getLogger(MaterialBatchQueryTool.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        logger.addAppender(appender);
        try {
            ReflectionTestUtils.invokeMethod(materialTool, "doExecute", "F006",
                    new HashMap<>(Map.of("userInput", secretQuery, "originalUserInput", secretQuery)),
                    Map.of("factoryId", "F006"));
        } finally {
            logger.detachAppender(appender);
            appender.stop();
        }
        assertThat(appender.list).extracting(ILoggingEvent::getFormattedMessage)
                .anySatisfy(line -> assertThat(line).contains("inputHash=" + expectedHash))
                .allSatisfy(line -> assertThat(line).doesNotContain(secretQuery));

        // Verify ReportProductionTool & ReportTrendsTool also use safeParamsSummary
        ReportProductionTool prodTool = new ReportProductionTool();
        ReportService reportService = mock(ReportService.class);
        when(reportService.getProductionReport(eq("F006"), any(), any())).thenReturn(Map.of("totalOutput", BigDecimal.ZERO));
        ReflectionTestUtils.setField(prodTool, "reportService", reportService);
        ReflectionTestUtils.setField(prodTool, "externalIntegrationService", mock(ExternalIntegrationService.class));
        ReflectionTestUtils.setField(prodTool, "clock", Clock.fixed(Instant.parse("2026-12-25T00:00:00Z"), ZoneOffset.UTC));

        Logger prodLogger = (Logger) LoggerFactory.getLogger(ReportProductionTool.class);
        ListAppender<ILoggingEvent> prodAppender = new ListAppender<>();
        prodAppender.start();
        prodLogger.addAppender(prodAppender);
        try {
            ReflectionTestUtils.invokeMethod(prodTool, "doExecute", "F006",
                    new HashMap<>(Map.of("period", "week", "userInput", secretQuery)), Map.of());
        } finally {
            prodLogger.detachAppender(prodAppender);
            prodAppender.stop();
        }
        assertThat(prodAppender.list).extracting(ILoggingEvent::getFormattedMessage)
                .anySatisfy(line -> assertThat(line).contains("inputHash=" + expectedHash))
                .allSatisfy(line -> assertThat(line).doesNotContain(secretQuery));

        ReportTrendsTool trendsTool = new ReportTrendsTool();
        assertThat(trendsTool.getToolName()).isEqualTo("report_trends");
    }
}
