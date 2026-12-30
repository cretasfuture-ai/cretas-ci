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
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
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
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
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

    @ParameterizedTest
    @CsvSource({
            "How many batches did we produce in October and how many kg in total?,2026-10-01,2026-10-31",
            "Output in February?,2026-02-01,2026-02-28",
            "How much did we produce in August 2026?,2026-08-01,2026-08-31",
            "Quanto abbiamo prodotto ad agosto 2026?,2026-08-01,2026-08-31",
            "Production in FEBRUARY 2024,2024-02-01,2024-02-29",
            "Produzione nel mese di gennaio 2027,2027-01-01,2027-01-31"
    })
    void namedMonthWithYearUsesExplicitCalendarInsteadOfRecentDays(String input, LocalDate start, LocalDate end) {
        var query = preprocessor.preprocessRulesOnly(input, NOW);
        assertThat(query.hasTimeRange()).isTrue();
        assertThat(TimeRangeFilter.mentionsTime(input)).isTrue();
        assertThat(query.getPrimaryTimeRange().getStart().toLocalDate()).isEqualTo(start);
        assertThat(query.getPrimaryTimeRange().getEnd().toLocalDate()).isEqualTo(end);
    }

    @Test
    void onlyExactMonthYearConditionsAreAlreadyApplied() {
        Map<String, Object> schema = new ReportProductionTool().getParametersSchema();
        Map<String, Object> params = Map.of(TimeRangeFilter.SAID, "2026-08-01~2026-08-31",
                "startDate", "2026-08-01", "endDate", "2026-08-31");
        List<String> remaining = ReflectionTestUtils.invokeMethod(ToolDispatchService.class,
                "remainingUnsupportedConditions", List.of("agosto 2026", "in August 2026", "agosto 2025",
                        "August 2026 line 2", "agosto 2026 sulla linea 2"), schema, params, NOW);
        assertThat(remaining).containsExactly("agosto 2025", "August 2026 line 2", "agosto 2026 sulla linea 2");
    }

    @ParameterizedTest
    @ValueSource(strings = {"in August 2026 vs July 2025", "ad agosto 2026 e settembre",
            "in August 2026 compared to last month", "on 5 August 2026", "ad agosto 2026-09",
            "in August 2026 and yesterday", "ad agosto 2026 rispetto a ieri"})
    void neverNarrowMultipleDatesOrDaysToOneNamedMonth(String input) {
        assertThat(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate())).isNull();
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "ottobre", "a ottobre", "linea 2"})
    void italianOctoberReportChecksExtractedConditions(String condition) throws Exception {
        String input = "Quanto abbiamo prodotto a ottobre e quanti lotti abbiamo prodotto?";
        boolean lineFilter = "linea 2".equals(condition);
        if (lineFilter) input = "Quanto abbiamo prodotto a ottobre sulla linea 2?";
        List<String> conditions = lineFilter ? List.of("ottobre", condition)
                : condition.isEmpty() ? List.of() : List.of(condition);
        checkReportDispatch("it-IT", input, conditions, LocalDate.of(2026, 10, 1), lineFilter);
    }

    @ParameterizedTest
    @CsvSource({
            "it-IT,Quanto abbiamo prodotto ad agosto 2026?,agosto 2026",
            "en-US,How much did we produce in August 2026?,August 2026"
    })
    void dispatchUsesTheRequestedMonthEvenWhenExtractionRepeatsIt(String locale, String input,
                                                                  String condition) throws Exception {
        checkReportDispatch(locale, input, List.of(condition), LocalDate.of(2026, 8, 1), false);
    }

    private void checkReportDispatch(String locale, String input, List<String> conditions,
                                     LocalDate start, boolean lineFilter) throws Exception {
        var h = new IntentRetest1124EntryContractTest().harness();
        try (var ignored = RequestLocaleContext.bind(locale)) {
            var mapper = new ObjectMapper().findAndRegisterModules();
            var service = mock(ReportService.class);
            LocalDate end = start.plusMonths(1).minusDays(1);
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
                    mapper.writeValueAsString(Map.of("week", "W41", "unsupportedConditions", conditions))));
            var intent = h.intent("REPORT_PRODUCTION", "Production report", tool.getToolName(), ToolExecutor.AccessMode.READ);
            var request = IntentExecuteRequest.builder().userInput(input).build();
            var query = preprocessor.preprocessRulesOnly(input, NOW);
            if (lineFilter) {
                // Exercise the guard after preprocessing has already bound October.
                query.setPrimaryTimeRange(TimeNormalizationRules.TimeRange.of(
                        start.atStartOfDay(), end.atTime(java.time.LocalTime.MAX)));
            }
            var match = IntentMatchResult.builder().userInput(input).bestMatch(intent)
                    .preprocessedQuery(query).build();

            var response = h.toolDispatch.executeWithTool(tool, actor.factoryId(), request, intent,
                    actor.id(), actor.role(), match);

            verify(h.llm).getFirstToolCall(completion);
            verify(h.llm).chatWithTools(contains(start + "~" + end),
                    eq(match.getPreprocessedQuery().getFinalQuery()), anyList());
            if (lineFilter) {
                assertThat(response.getStatus()).isEqualTo("NEED_MORE_INFO");
                assertThat(response.getMessage()).contains("linea 2").doesNotContain("ottobre");
                verifyNoInteractions(service);
            } else {
                assertThat(response.getStatus()).isEqualTo("SUCCESS");
                verify(service).getProductionReport(actor.factoryId(), start, end);
            }
        }
    }

    @Test
    void onlyEquivalentStandalonePeriodsAreCoveredByTheBoundRange() {
        var schema = new ReportProductionTool().getParametersSchema();
        var params = Map.of("startDate", "2026-10-01", "endDate", "2026-10-31",
                TimeRangeFilter.SAID, "2026-10-01~2026-10-31");
        var november = NOW.minusMonths(1);
        List<String> remaining = ReflectionTestUtils.invokeMethod(ToolDispatchService.class,
                "remainingUnsupportedConditions",
                List.of("in ottobre", "October", "in October", "10月", "il mese scorso", "last month",
                        "novembre", "ottobre sulla linea 2", "linea 2"), schema, params, november);
        assertThat(remaining).containsExactly("novembre", "ottobre sulla linea 2", "linea 2");

        List<String> conflictingRelative = ReflectionTestUtils.invokeMethod(ToolDispatchService.class,
                "remainingUnsupportedConditions", List.of("last month"), schema, params, NOW);
        assertThat(conflictingRelative).containsExactly("last month");

        schema.put(TimeRangeFilter.MODE, "none");
        assertThat(TimeRangeFilter.supported(schema)).isFalse();
        List<String> unsupported = ReflectionTestUtils.invokeMethod(ToolDispatchService.class,
                "remainingUnsupportedConditions", List.of("ottobre", "10月"), schema, params, NOW);
        assertThat(unsupported).containsExactly("ottobre", "10月");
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
        var empty = service.getProductionReport("F006", LocalDate.of(2026, 3, 1), LocalDate.of(2026, 3, 31));
        assertThat(empty).containsEntry("totalBatches", 0).containsEntry("completedBatches", 0);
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
                        "dailyOutput", List.of(Map.of("date", "2026-10-14", "output", 0),
                                Map.of("date", "2026-10-15", "output", 18303.68))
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
            assertThat(en).contains("2026-10-14  0 kg", "2026-10-15  18,303.68 kg");
            assertThat(en).contains("Production report", "317,273.44 kg", "Batches: 95", "Completed: 95")
                    .doesNotContainPattern("\\p{IsHan}");
        }
        try (var ignored = RequestLocaleContext.bind("zh-CN")) {
            String zh = formatter.format(response);
            assertThat(zh).contains("生产报表", "总产量: 317,273.44 kg", "批次: 95", "已完成: 95");
        }
    }

    @ParameterizedTest
    @CsvSource({"zh-CN,已完成 3 张,没有生产工单", "en-US,3 of 4,No production work orders",
            "it-IT,3 su 4,Nessun ordine"})
    void progressUsesWorkOrderCountsWithoutAddingMixedQuantities(String locale, String expected, String empty) {
        var formatter = new ResultFormatterServiceImpl();
        var summary = new java.util.HashMap<>(Map.of("totalWorkOrders", 4, "completedWorkOrders", 3,
                "overallProgressPct", 75, "totalReportedQuantity", 888));
        var response = IntentExecuteResponse.builder().intentCode("PRODUCTION_PROGRESS_DASHBOARD")
                .status("SUCCESS").intentCategory("PRODUCTION")
                .resultData(Map.of("data", Map.of("date", "2026-12-30", "summary", summary))).build();
        try (var ignored = RequestLocaleContext.bind(locale)) {
            assertThat(formatter.format(response)).contains("2026-12-30", expected, "75%").doesNotContain("888");
            summary.replaceAll((key, value) -> 0);
            assertThat(formatter.format(response)).contains(empty).doesNotContain("0%");
            summary.remove("totalWorkOrders");
            assertThat(java.util.Objects.toString(formatter.format(response), "")).doesNotContain(empty);
        }
    }
}
