package com.cretas.aims.service.execution;

import com.cretas.aims.ai.tool.TimeRangeFilter;
import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.ai.tool.impl.report.ReportProductionTool;
import com.cretas.aims.ai.dto.ChatCompletionResponse;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.config.ColloquialMappings;
import com.cretas.aims.config.TimeNormalizationRules;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.dto.ai.IntentExecuteRequest;
import com.cretas.aims.dto.intent.IntentMatchResult;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.service.impl.QueryPreprocessorServiceImpl;
import com.cretas.aims.service.impl.ResultFormatterServiceImpl;
import com.cretas.aims.service.report.impl.ProductionReportServiceImpl;
import com.cretas.aims.service.ReportService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.Clock;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ProductionReportLocaleAndPeriodContractTest {

    private static final LocalDateTime NOW = LocalDateTime.of(2026, 12, 28, 18, 0);
    private final QueryPreprocessorServiceImpl preprocessor = new QueryPreprocessorServiceImpl(
            new TimeNormalizationRules(), new ColloquialMappings(), null, null, new ObjectMapper(), null, null);

    @Test
    void italianPrepositionAOttobreResolvesFullOctober() {
        String input = "Quanto abbiamo prodotto a ottobre e quanti lotti abbiamo prodotto?";
        var query = preprocessor.preprocessRulesOnly(input, NOW);
        assertThat(query.hasTimeRange()).isTrue();
        assertThat(TimeRangeFilter.mentionsTime(input)).isTrue();
        assertThat(query.getPrimaryTimeRange().getStart().toLocalDate()).isEqualTo(LocalDate.of(2026, 10, 1));
        assertThat(query.getPrimaryTimeRange().getEnd().toLocalDate()).isEqualTo(LocalDate.of(2026, 10, 31));
    }

    @Test
    void italianOctoberReportRunsDespiteSpuriousExtractedWeek() throws Exception {
        String input = "Quanto abbiamo prodotto a ottobre e quanti lotti abbiamo prodotto?";
        var h = new IntentRetest1124EntryContractTest().harness();
        try (var ignored = RequestLocaleContext.bind("it-IT")) {
            var mapper = new ObjectMapper().findAndRegisterModules();
            var service = mock(ReportService.class);
            LocalDate start = LocalDate.of(2026, 10, 1);
            LocalDate end = LocalDate.of(2026, 10, 31);
            var actor = h.actor();
            when(service.getProductionReport(actor.factoryId(), start, end))
                    .thenReturn(Map.of("totalBatches", 95));
            var tool = new ReportProductionTool();
            ReflectionTestUtils.setField(tool, "objectMapper", mapper);
            ReflectionTestUtils.setField(tool, "reportService", service);
            ReflectionTestUtils.setField(tool, "clock", Clock.systemUTC());
            ReflectionTestUtils.setField(h.toolDispatch, "factoryDateClock",
                    Clock.fixed(NOW.toInstant(ZoneOffset.UTC), ZoneOffset.UTC));
            ReflectionTestUtils.setField(h.toolDispatch, "dashScopeClient", h.llm);
            var completion = mock(ChatCompletionResponse.class);
            when(h.llm.chatWithTools(anyString(), anyString(), anyList())).thenReturn(completion);
            when(h.llm.hasToolCalls(completion)).thenReturn(true);
            when(h.llm.getFirstToolCall(completion)).thenReturn(ToolCall.of("1", "extract_parameters",
                    mapper.writeValueAsString(Map.of("week", "W41", "unsupportedConditions", List.of()))));
            var intent = h.intent("REPORT_PRODUCTION", "Production report", tool.getToolName(), ToolExecutor.AccessMode.READ);
            var request = IntentExecuteRequest.builder().userInput(input).build();
            var match = IntentMatchResult.builder().userInput(input).bestMatch(intent)
                    .preprocessedQuery(preprocessor.preprocessRulesOnly(input, NOW)).build();

            var response = h.toolDispatch.executeWithTool(tool, actor.factoryId(), request, intent,
                    actor.id(), actor.role(), match);

            assertThat(response.getStatus()).isEqualTo("SUCCESS");
            verify(h.llm).getFirstToolCall(completion);
            verify(service).getProductionReport(actor.factoryId(), start, end);
        }
    }

    @Test
    void standaloneItalianAndEnglishRelativeMonthsResolveCleanly() {
        for (String input : List.of(
                "Quanto abbiamo prodotto il mese scorso?",
                "How much did we produce last month?")) {
            var query = preprocessor.preprocessRulesOnly(input, NOW);
            assertThat(query.hasTimeRange()).as(input).isTrue();
            assertThat(TimeRangeFilter.mentionsTime(input)).as(input).isTrue();
            assertThat(query.getPrimaryTimeRange().getStart().toLocalDate()).isEqualTo(LocalDate.of(2026, 11, 1));
            assertThat(query.getPrimaryTimeRange().getEnd().toLocalDate()).isEqualTo(LocalDate.of(2026, 11, 30));
        }

        String comparison = "Produzione in ottobre rispetto al mese scorso";
        assertThat(preprocessor.preprocessRulesOnly(comparison, NOW).hasTimeRange()).isFalse();
        assertThat(TimeRangeFilter.mentionsTime(comparison)).isFalse();
    }

    @Test
    void productionReportPopulatesNonTrialBatchCounts() {
        var planRepo = mock(ProductionPlanRepository.class);
        var batchRepo = mock(ProductionBatchRepository.class);
        when(planRepo.sumOutputByUnitBetweenDates(eq("FOOD_0000_001"), any(), any()))
                .thenReturn(List.<Object[]>of(new Object[]{"kg", new BigDecimal("317273.44")}));
        when(batchRepo.countNonTrialFinishedBatchesBetweenDates(eq("FOOD_0000_001"), any(), any()))
                .thenReturn(95L);
        when(batchRepo.countCompletedNonTrialFinishedBatchesBetweenDates(eq("FOOD_0000_001"), any(), any()))
                .thenReturn(95L);

        var service = new ProductionReportServiceImpl(
                planRepo, null, null, null, null, null, null, null,
                batchRepo, null, null, null, null, null, null, null);
        Map<String, Object> report = service.getProductionReport(
                "FOOD_0000_001", LocalDate.of(2026, 10, 1), LocalDate.of(2026, 10, 31));
        assertThat(report).containsEntry("totalBatches", 95).containsEntry("completedBatches", 95);
    }

    @Test
    void formatProductionReportRespectsRequestedLocaleAndIncludesBatches() {
        var formatter = new ResultFormatterServiceImpl();
        Map<String, Object> payload = Map.of(
                "reportType", "PRODUCTION",
                "period", "month",
                "startDate", "2026-10-01",
                "endDate", "2026-10-31",
                "data", Map.of(
                        "totalOutput", new BigDecimal("317273.44"),
                        "outputUnit", "kg",
                        "totalBatches", 95,
                        "completedBatches", 95,
                        "dailyOutput", List.of(Map.of("date", "2026-10-15", "output", 18303.68))
                )
        );
        var response = IntentExecuteResponse.builder()
                .intentCode("REPORT_PRODUCTION")
                .intentCategory("REPORT")
                .resultData(payload)
                .build();

        try (var ignored = RequestLocaleContext.bind("it-IT")) {
            String it = formatter.format(response);
            assertThat(it).contains("Report di produzione", "317,273.44 kg", "Lotti: 95", "Completati: 95", "18,303.68 kg")
                    .doesNotContainPattern("\\p{IsHan}");
        }
        try (var ignored = RequestLocaleContext.bind("en-US")) {
            String en = formatter.format(response);
            assertThat(en).contains("Production report", "317,273.44 kg", "Batches: 95", "Completed: 95")
                    .doesNotContainPattern("\\p{IsHan}");
        }
        try (var ignored = RequestLocaleContext.bind("zh-CN")) {
            String zh = formatter.format(response);
            assertThat(zh).contains("生产报表", "总产量: 317,273.44 kg", "批次: 95", "已完成: 95");
        }
    }
}
