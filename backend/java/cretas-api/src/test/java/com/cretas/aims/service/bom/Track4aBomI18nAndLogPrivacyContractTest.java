package com.cretas.aims.service.bom;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.cretas.aims.ai.tool.impl.quality.QualityCheckQueryTool;
import com.cretas.aims.ai.tool.impl.report.EfficiencyComparisonTool;
import com.cretas.aims.dto.common.PageRequest;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.entity.ProductType;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.i18n.ErrorMessages;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.repository.ProductionReportRepository;
import com.cretas.aims.service.QualityInspectionService;
import com.cretas.aims.service.bom.impl.BomRecipeServiceImpl;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.slf4j.LoggerFactory;
import org.springframework.test.util.ReflectionTestUtils;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.CALLS_REAL_METHODS;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * Contract test covering Track 4A fixes:
 * - B884: Localized packaging/BOM 409 messages & hints (zh-CN / en-US / it-IT)
 * - B847 tail: Redacted userInput params in QualityCheckQueryTool & EfficiencyComparisonTool logs
 */
class Track4aBomI18nAndLogPrivacyContractTest {

    private static final Pattern CJK = Pattern.compile("[\\u3400-\\u9fff\\uff00-\\uffef\\u3000-\\u303f]");

    @ParameterizedTest
    @CsvSource({
            "zh-CN,SKU 未配置有效净含量，不能创建或激活 BOM,请先在产品档案中填写大于 0 的净含量及单位,成品尚未配置任何包材关系",
            "en-US,net content,product profile,packaging materials",
            "it-IT,contenuto netto,scheda prodotto,materiale di imballaggio"
    })
    void b884LocalizesNetContentAndPackagingMessages(
            String language, String expectedMsg, String expectedHint, String expectedPackaging) {
        try (var ignored = RequestLocaleContext.bind(language)) {
            ProductType product = new ProductType();
            product.setUnit("盒");

            assertThatThrownBy(() -> BomProductOutputMetadata.validate(product))
                    .isInstanceOf(BusinessException.class)
                    .satisfies(ex -> {
                        BusinessException be = (BusinessException) ex;
                        assertThat(be.getCode()).isEqualTo(409);
                        assertThat(be.getErrorCode()).isEqualTo("BOM_SKU_NET_CONTENT_REQUIRED");
                        assertThat(be.getMessage()).contains(expectedMsg);
                        assertThat(be.getActionHint()).contains(expectedHint);
                        if (!"zh-CN".equals(language)) {
                            assertThat(CJK.matcher(be.getMessage()).find()).isFalse();
                            assertThat(CJK.matcher(be.getActionHint()).find()).isFalse();
                        }
                    });

            BomRecipeServiceImpl service = mock(BomRecipeServiceImpl.class, CALLS_REAL_METHODS);
            assertThatThrownBy(() -> ReflectionTestUtils.invokeMethod(service, "validateProductOutputMetadata", product))
                    .isInstanceOf(BusinessException.class)
                    .satisfies(ex -> {
                        BusinessException be = (BusinessException) ex;
                        assertThat(be.getCode()).isEqualTo(409);
                        assertThat(be.getErrorCode()).isEqualTo("BOM_SKU_NET_CONTENT_REQUIRED");
                        assertThat(be.getMessage()).contains(expectedMsg);
                        assertThat(be.getActionHint()).contains(expectedHint);
                        if (!"zh-CN".equals(language)) {
                            assertThat(CJK.matcher(be.getMessage()).find()).isFalse();
                            assertThat(CJK.matcher(be.getActionHint()).find()).isFalse();
                        }
                    });

            String packagingMsg = ErrorMessages.text("bom.packagingRequired");
            assertThat(packagingMsg).contains(expectedPackaging);
            if (!"zh-CN".equals(language)) {
                assertThat(CJK.matcher(packagingMsg).find()).isFalse();
            }
        }
    }

    @Test
    void b884ReadinessServiceNoLongerHardcodesChinesePackagingMessage() throws Exception {
        String source = Files.readString(Path.of(
                "src/main/java/com/cretas/aims/service/validation/ProductConfigurationReadinessService.java"));
        assertThat(source).contains("ErrorMessages.text(\"bom.packagingRequired\")");
        assertThat(source).doesNotContain("\"成品尚未配置任何包材关系\"");
    }

    @Test
    void b847QualityAndEfficiencyToolsRedactUserInputInLogs() throws Exception {
        String secretQuery = "查询张伟昨天质检不合格的秘密配方批次";

        QualityCheckQueryTool qcTool = new QualityCheckQueryTool();
        QualityInspectionService qcService = mock(QualityInspectionService.class);
        when(qcService.getInspectionsFiltered(eq("F006"), any(), any(), any(), any(), any(), any(PageRequest.class)))
                .thenReturn(PageResponse.of(List.of(), 1, 10, 0L));
        ReflectionTestUtils.setField(qcTool, "qualityInspectionService", qcService);

        Logger qcLogger = (Logger) LoggerFactory.getLogger(QualityCheckQueryTool.class);
        ListAppender<ILoggingEvent> qcAppender = new ListAppender<>();
        qcAppender.start();
        qcLogger.addAppender(qcAppender);
        try {
            ReflectionTestUtils.invokeMethod(qcTool, "doExecute", "F006",
                    new HashMap<>(Map.of("page", 1, "userInput", secretQuery)), Map.of());
        } finally {
            qcLogger.detachAppender(qcAppender);
        }
        String qcLogs = qcAppender.list.stream().map(ILoggingEvent::getFormattedMessage).reduce("", String::concat);
        assertThat(qcLogs).contains("inputHash=").contains("inputLength=" + secretQuery.length())
                .doesNotContain(secretQuery);

        EfficiencyComparisonTool effTool = new EfficiencyComparisonTool();
        ReflectionTestUtils.setField(effTool, "reportRepository", mock(ProductionReportRepository.class));

        Logger effLogger = (Logger) LoggerFactory.getLogger(EfficiencyComparisonTool.class);
        ListAppender<ILoggingEvent> effAppender = new ListAppender<>();
        effAppender.start();
        effLogger.addAppender(effAppender);
        try {
            ReflectionTestUtils.invokeMethod(effTool, "doExecute", "F006",
                    new HashMap<>(Map.of("period", "week", "userInput", secretQuery)), Map.of());
        } finally {
            effLogger.detachAppender(effAppender);
        }
        String effLogs = effAppender.list.stream().map(ILoggingEvent::getFormattedMessage).reduce("", String::concat);
        assertThat(effLogs).contains("inputHash=").contains("inputLength=" + secretQuery.length())
                .doesNotContain(secretQuery);
    }

    @Test
    void b847InventoryShipmentAndCostVarianceToolsRedactUserInputInLogs() {
        String secretQuery = "查询张伟昨天秘密配方的出货与成本差异";

        // ReportInventoryTool
        var invTool = new com.cretas.aims.ai.tool.impl.report.ReportInventoryTool();
        var invReportService = mock(com.cretas.aims.service.ReportService.class);
        when(invReportService.getInventoryReport(eq("F006"), any())).thenReturn(Map.of());
        ReflectionTestUtils.setField(invTool, "reportService", invReportService);
        Logger invLogger = (Logger) LoggerFactory.getLogger(com.cretas.aims.ai.tool.impl.report.ReportInventoryTool.class);
        ListAppender<ILoggingEvent> invAppender = new ListAppender<>();
        invAppender.start();
        invLogger.addAppender(invAppender);
        try {
            ReflectionTestUtils.invokeMethod(invTool, "doExecute", "F006",
                    new HashMap<>(Map.of("period", "today", "userInput", secretQuery)), Map.of());
        } finally {
            invLogger.detachAppender(invAppender);
        }
        String invLogs = invAppender.list.stream().map(ILoggingEvent::getFormattedMessage).reduce("", String::concat);
        assertThat(invLogs).contains("inputHash=").contains("inputLength=" + secretQuery.length())
                .doesNotContain(secretQuery);

        // ShipmentQueryTool
        var shipTool = new com.cretas.aims.ai.tool.impl.shipment.ShipmentQueryTool();
        var shipService = mock(com.cretas.aims.service.ShipmentRecordService.class);
        when(shipService.getByFactoryId(eq("F006"), any(Integer.class), any(Integer.class)))
                .thenReturn(org.springframework.data.domain.Page.empty());
        when(shipService.searchFiltered(eq("F006"), any(), any(), any(), any(), any(Integer.class), any(Integer.class)))
                .thenReturn(org.springframework.data.domain.Page.empty());
        ReflectionTestUtils.setField(shipTool, "shipmentRecordService", shipService);
        Logger shipLogger = (Logger) LoggerFactory.getLogger(com.cretas.aims.ai.tool.impl.shipment.ShipmentQueryTool.class);
        ListAppender<ILoggingEvent> shipAppender = new ListAppender<>();
        shipAppender.start();
        shipLogger.addAppender(shipAppender);
        try {
            ReflectionTestUtils.invokeMethod(shipTool, "doExecute", "F006",
                    new HashMap<>(Map.of("page", 0, "userInput", secretQuery)), Map.of());
        } finally {
            shipLogger.detachAppender(shipAppender);
        }
        String shipLogs = shipAppender.list.stream().map(ILoggingEvent::getFormattedMessage).reduce("", String::concat);
        assertThat(shipLogs).contains("inputHash=").contains("inputLength=" + secretQuery.length())
                .doesNotContain(secretQuery);

        // ReportCostVarianceTool
        var costTool = new com.cretas.aims.ai.tool.impl.report.ReportCostVarianceTool();
        var costReportService = mock(com.cretas.aims.service.ReportService.class);
        when(costReportService.getCostVarianceReport(eq("F006"), any(), any()))
                .thenReturn(new com.cretas.aims.dto.report.CostVarianceReportDTO());
        ReflectionTestUtils.setField(costTool, "reportService", costReportService);
        ReflectionTestUtils.setField(costTool, "priceMaskResolver", mock(com.cretas.aims.security.PriceMaskResolver.class));
        Logger costLogger = (Logger) LoggerFactory.getLogger(com.cretas.aims.ai.tool.impl.report.ReportCostVarianceTool.class);
        ListAppender<ILoggingEvent> costAppender = new ListAppender<>();
        costAppender.start();
        costLogger.addAppender(costAppender);
        try {
            ReflectionTestUtils.invokeMethod(costTool, "doExecute", "F006",
                    new HashMap<>(Map.of("period", "month", "userInput", secretQuery)), Map.of());
        } finally {
            costLogger.detachAppender(costAppender);
        }
        String costLogs = costAppender.list.stream().map(ILoggingEvent::getFormattedMessage).reduce("", String::concat);
        assertThat(costLogs).contains("inputHash=").contains("inputLength=" + secretQuery.length())
                .doesNotContain(secretQuery);
    }
}
