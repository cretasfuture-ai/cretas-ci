package com.cretas.aims.service.execution;

import com.cretas.aims.ai.dto.ChatCompletionResponse;
import com.cretas.aims.ai.dto.Tool;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.config.IntentKnowledgeBase.QuestionType;
import com.cretas.aims.controller.AIIntentConfigController;
import com.cretas.aims.dto.intent.IntentMatchResult;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.utils.JwtUtil;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;
import org.springframework.context.annotation.ClassPathScanningCandidateComponentProvider;
import org.springframework.core.type.filter.AssignableTypeFilter;
import org.springframework.http.MediaType;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.clearInvocations;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.spy;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.asyncDispatch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.request;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** B794 / B680 报表与财务读工具的条件保护。 */
class FinanceReportConditionGuardContractTest {

    private static boolean guarded(ToolExecutor tool) {
        return ToolDispatchService.guardsOptionalConditions(tool);
    }

    private final ObjectMapper mapper = new ObjectMapper().findAndRegisterModules();

    private final class Fixture {
        final StreamTurnCollectorEntryParityContractTest.Harness h = new IntentRetest1124EntryContractTest().harness();
        final AuthenticatedActor actor = h.actor();
        final MockMvc mvc;

        Fixture() throws Exception {
            ReflectionTestUtils.setField(h.toolDispatch, "dashScopeClient", h.llm);
            var jwt = mock(JwtUtil.class);
            when(jwt.getUserIdFromToken("test-only")).thenReturn(actor.id());
            when(jwt.getRoleFromToken("test-only")).thenReturn(actor.role());
            mvc = MockMvcBuilders.standaloneSetup(new AIIntentConfigController(
                    h.recognizer, h.facade(), null, null, null, jwt, h.configService)).build();
        }

        void modelAnswers(String input, Map<String, Object> extraction, ToolExecutor tool,
                          String code, String name) throws Exception {
            var intent = h.intent(code, name, tool.getToolName(), ToolExecutor.AccessMode.READ);
            // h.intent 会给同名工具登记一个替身, 真工具要在它之后登记
            when(h.toolRegistry.getExecutor(tool.getToolName())).thenReturn(Optional.of(tool));
            h.recognizerAnswers(IntentMatchResult.builder().userInput(input).questionType(QuestionType.OPERATIONAL_COMMAND)
                    .confidence(0.85).matchMethod(IntentMatchResult.MatchMethod.LLM).bestMatch(intent).build());
            var completion = mock(ChatCompletionResponse.class);
            when(h.llm.chatWithTools(anyString(), anyString(), anyList())).thenReturn(completion);
            when(h.llm.hasToolCalls(completion)).thenReturn(true);
            when(h.llm.getFirstToolCall(completion)).thenReturn(
                    ToolCall.of("1", "extract_parameters", mapper.writeValueAsString(extraction)));
            Object conditions = extraction.get("unsupportedConditions");
            @SuppressWarnings("unchecked")
            List<String> listed = conditions instanceof List<?> list ? (List<String>) list : List.of();
            var second = SubjectOverlapContradictionEntryContractTest.forcedModel(mapper.writeValueAsString(extraction),
                    SubjectOverlapContradictionEntryContractTest.Second.TOPIC_FOR_TOPIC_WORD, listed, "毛利");
            when(h.llm.chatWithTools(anyString(), anyString(), anyList(), any())).thenAnswer(second);
            when(h.llm.chatWithTools(anyString(), anyString(), anyList(), any(), anyString())).thenAnswer(second);
            if (Boolean.TRUE.equals(tool.getParametersSchema().get(ToolDispatchService.STRUCTURED_DATES))) {
                doReturn(completion).when(h.llm).chatWithTools(anyString(), anyString(), anyList(),
                        Mockito.eq(Map.of("type", "function", "function", Map.of("name", "extract_parameters"))));
            }
            clearInvocations(tool, h.llm);
        }

        JsonNode execute(String input) throws Exception {
            var response = mvc.perform(post("/api/mobile/{factory}/ai-intents/execute", actor.factoryId())
                            .header("Authorization", "Bearer test-only")
                            .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(mapper.writeValueAsBytes(Map.of("userInput", input))))
                    .andExpect(status().isOk()).andReturn().getResponse();
            return mapper.readTree(response.getContentAsByteArray()).path("data");
        }

        JsonNode stream(String input) throws Exception {
            var async = mvc.perform(post("/api/mobile/{factory}/ai-intents/execute/stream", actor.factoryId())
                            .header("Authorization", "Bearer test-only")
                            .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(mapper.writeValueAsBytes(Map.of("userInput", input))))
                    .andExpect(request().asyncStarted()).andReturn();
            async.getAsyncResult(5000);
            String wire = mvc.perform(asyncDispatch(async)).andExpect(status().isOk()).andReturn()
                    .getResponse().getContentAsString(StandardCharsets.UTF_8);
            for (String event : wire.split("\\r?\\n\\r?\\n")) {
                if (!event.contains("event:result")) continue;
                for (String line : event.split("\\r?\\n")) {
                    if (line.startsWith("data:")) return mapper.readTree(line.substring(5));
                }
            }
            throw new AssertionError("Missing SSE result event: " + wire);
        }

        void close() {
            h.sse.destroy();
        }
    }

    @Test
    void everyReportAndFinanceReadIsGuarded() throws Exception {
        var scanner = new ClassPathScanningCandidateComponentProvider(false);
        scanner.addIncludeFilter(new AssignableTypeFilter(ToolExecutor.class));
        int reads = 0;
        for (String pkg : List.of("com.cretas.aims.ai.tool.impl.report", "com.cretas.aims.ai.tool.impl.finance")) {
            for (var definition : scanner.findCandidateComponents(pkg)) {
                Class<?> type = Class.forName(definition.getBeanClassName());
                if (Modifier.isAbstract(type.getModifiers()) || !type.getPackageName().equals(pkg)) continue;
                var constructor = type.getDeclaredConstructor();
                constructor.setAccessible(true);
                ToolExecutor tool = (ToolExecutor) constructor.newInstance();
                if (tool.getAccessMode() != ToolExecutor.AccessMode.READ) continue;
                assertThat(guarded(tool)).as(type.getName()).isTrue();
                reads++;
            }
        }
        assertThat(reads).isGreaterThanOrEqualTo(28);
        for (var report : reports()) {
            assertThat(guarded(report.tool())).as(report.code()).isTrue();
            assertThat(report.tool().getParametersSchema().get(ToolDispatchService.EXTRACT_OPTIONAL_FLAG)).isEqualTo(true);
        }
    }

    record Statement(ToolExecutor tool, String name, String subject, String input) {
        String code() {
            return tool.getToolName().toUpperCase(java.util.Locale.ROOT);
        }
    }

    static List<Statement> statements() {
        return List.of(
                new Statement(new com.cretas.aims.ai.tool.impl.workdesk.IncomeStatementQueryTool(),
                        "利润表", "毛利", "2026年11月1日至30日线上渠道某客户毛利"),
                new Statement(new com.cretas.aims.ai.tool.impl.workdesk.BalanceSheetQueryTool(),
                        "资产负债表", "资产负债表", "2026年11月线上渠道某客户资产负债表"),
                new Statement(new com.cretas.aims.ai.tool.impl.workdesk.CashflowStatementQueryTool(),
                        "现金流量表", "现金流量表", "2026年11月线上渠道某客户现金流量表"));
    }

    static List<Statement> reports() {
        return List.of(
                new Statement(new com.cretas.aims.ai.tool.impl.report.ReportSalesTool(),
                        "销售报表", "销售额", "线上渠道某客户11月销售额"),
                new Statement(new com.cretas.aims.ai.tool.impl.report.ReportFinanceTool(),
                        "财务报表", "财务报表", "线上渠道某客户11月财务报表"),
                new Statement(new com.cretas.aims.ai.tool.impl.report.ReportInventoryTool(),
                        "库存报表", "库存报表", "线上渠道某客户今日库存报表"));
    }

    @ParameterizedTest
    @MethodSource({"statements", "reports"})
    void statementFiltersAreNamedAndRefused(Statement statement) throws Exception {
        var f = new Fixture();
        try {
            var tool = spy(statement.tool());
            doReturn("{\"success\":true}").when(tool).execute(any(), any());
            f.modelAnswers(statement.input(), Map.of("querySubject", statement.subject(),
                            "unsupportedConditions", List.of("渠道", "客户")),
                    tool, statement.code(), statement.name());
            for (var result : List.of(f.execute(statement.input()), f.stream(statement.input()))) {
                assertThat(result.path("status").asText()).as(statement.code()).isEqualTo("NEED_MORE_INFO");
                assertThat(result.path("message").asText()).contains("暂不支持按「渠道、客户」筛选");
            }
            verify(tool, never()).execute(any(), any());
            verify(f.h.llm, times(2)).chatWithTools(anyString(), anyString(),
                    Mockito.argThat((List<Tool> tools) -> tools.size() == 1
                            && tools.get(0).getFunction().getParameters().get("properties") instanceof Map<?, ?> props
                            && props.containsKey("querySubject")
                            && props.get("unsupportedConditions") instanceof Map<?, ?> conditions
                            && conditions.get("description") instanceof String description
                            && description.contains("限定范围的条件即使也出现在 querySubject 中，仍要列在这里")));
        } finally {
            f.close();
        }
    }

    @ParameterizedTest
    @MethodSource("reports")
    void plainReportPeriodsReachBothEntries(Statement report) throws Exception {
        var f = new Fixture();
        try {
            var tool = spy(report.tool());
            doReturn("{\"success\":true}").when(tool).execute(any(), any());
            var period = switch (report.code()) {
                case "REPORT_SALES" -> Map.entry("本周销售报表", "weekly");
                case "REPORT_FINANCE" -> Map.entry("2026年11月财务报表", "month");
                case "REPORT_INVENTORY" -> Map.entry("今日库存报表", "today");
                default -> throw new AssertionError(report.code());
            };
            String input = period.getKey();
            f.modelAnswers(input, Map.of("querySubject", report.subject(), "unsupportedConditions", List.of(),
                    "period", period.getValue()), tool, report.code(), report.name());
            for (var result : List.of(f.execute(input), f.stream(input))) {
                assertThat(result.path("status").asText()).as(result.toString()).isEqualTo("SUCCESS");
            }
            var calls = ArgumentCaptor.forClass(ToolCall.class);
            verify(tool, times(2)).execute(calls.capture(), any());
            for (var call : calls.getAllValues()) {
                var args = mapper.readTree(call.getFunction().getArguments());
                assertThat(args.path("period").asText()).as(args.toString()).isEqualTo(period.getValue());
                if ("REPORT_FINANCE".equals(report.code())) {
                    assertThat(args.path("startDate").asText()).as(args.toString()).isEqualTo("2026-11-01");
                    assertThat(args.path("endDate").asText()).isEqualTo("2026-11-30");
                }
            }
            verify(f.h.llm, times(2)).chatWithTools(anyString(), anyString(), anyList());
        } finally {
            f.close();
        }
    }

    @Test
    void unrequestedDatesCannotOverrideTheReportDefaultInEitherEntry() throws Exception {
        var f = new Fixture();
        try {
            var tool = spy(new com.cretas.aims.ai.tool.impl.report.ReportSalesMarginSummaryTool());
            doReturn("{\"success\":true}").when(tool).execute(any(), any());
            String input = "整体毛利率是多少";
            f.modelAnswers(input, Map.of("startDate", "2025-12-01", "endDate", "2025-12-31",
                            "periodText", "去年十二月", "relativePeriod", "last_month"),
                    tool, "REPORT_SALES_MARGIN_SUMMARY", "销售额与毛利汇总");
            f.execute(input);
            f.stream(input);
            var calls = ArgumentCaptor.forClass(ToolCall.class);
            verify(tool, times(2)).execute(calls.capture(), any());
            for (var call : calls.getAllValues()) {
                var args = mapper.readTree(call.getFunction().getArguments());
                for (String key : List.of("startDate", "endDate", "period", "periodText", "relativePeriod")) {
                    assertThat(args.has(key)).as(key).isFalse();
                }
            }
        } finally {
            f.close();
        }
    }

    @Test
    void spokenUnboundedHistoryCannotSilentlyDefaultToThisMonth() throws Exception {
        var f = new Fixture();
        try {
            var tool = spy(new com.cretas.aims.ai.tool.impl.report.ReportSalesMarginSummaryTool());
            String input = "按所有历史订单计算销售毛利率";
            f.modelAnswers(input, Map.of("periodText", "所有历史订单", "relativePeriod", "other"),
                    tool, "REPORT_SALES_MARGIN_SUMMARY", "销售额与毛利汇总");
            for (var result : List.of(f.execute(input), f.stream(input))) {
                assertThat(result.path("status").asText()).isEqualTo("NEED_MORE_INFO");
            }
            verify(tool, never()).execute(any(), any());
        } finally {
            f.close();
        }
    }

    @Test
    void reportPeriodUsesFactoryCalendarAndNeverGeneratedBounds() {
        var today = java.time.LocalDate.of(2027, 1, 1);
        var fake = Map.<String, Object>of("startDate", "2025-12-01", "endDate", "2025-12-31");
        assertThat(StructuredReportDates.resolve("销售订单毛利率呢？", today, fake)).isNull();
        var previous = StructuredReportDates.resolve("上个月的订单毛利率是多少？", today, fake);
        assertThat(previous.getStartDate()).isEqualTo("2026-12-01");
        assertThat(previous.getEndDate()).isEqualTo("2026-12-31");
        var span = StructuredReportDates.resolve("汇总2023年12月到2024年2月的订单毛利率", today, fake);
        assertThat(span.getStartDate()).isEqualTo("2023-12-01");
        assertThat(span.getEndDate()).isEqualTo("2024-02-29");
        var day = StructuredReportDates.resolve("2026年9月14日毛利率多少？", today, fake);
        assertThat(day.getStartDate()).isEqualTo("2026-09-14");
        assertThat(day.getEndDate()).isEqualTo(day.getStartDate());
        var month = StructuredReportDates.resolve("上个完整自然月的订单毛利率", java.time.LocalDate.of(2024, 3, 14),
                Map.of("periodText", "上个完整自然月", "relativePeriod", "last_month"));
        assertThat(month.getEndDate()).isEqualTo("2024-02-29");
        for (String query : List.of("2026年2月29日毛利率", "2026年9月15日至2026年9月14日毛利率",
                "2026年12月至2025年1月毛利率", "2026年1月至2026年13月毛利率",
                "2026年9月14日和2026年9月15日毛利率", "春节期间的订单毛利率")) {
            org.assertj.core.api.Assertions.assertThatThrownBy(() -> StructuredReportDates.resolve(query, today, fake))
                    .as(query).isInstanceOf(java.time.DateTimeException.class);
        }
    }

    @Test
    void dateGroundingKeepsFactoryYearWhenModelInventsAnOlderYear() throws Exception {
        var f = new Fixture();
        try {
            var tool = spy(new com.cretas.aims.ai.tool.impl.report.ReportSalesMarginSummaryTool());
            doReturn("{\"success\":true}").when(tool).execute(any(), any());
            String input = "11月1日至30日线上渠道毛利";
            f.modelAnswers(input, Map.of("startDate", "2024-11-01", "endDate", "2024-11-30"),
                    tool, "REPORT_SALES_MARGIN_SUMMARY", "销售额与毛利汇总");
            f.execute(input);
            f.stream(input);
            var calls = ArgumentCaptor.forClass(ToolCall.class);
            verify(tool, times(2)).execute(calls.capture(), any());
            for (var call : calls.getAllValues()) {
                var args = mapper.readTree(call.getFunction().getArguments());
                int year = java.time.LocalDate.now(java.time.ZoneId.of("Asia/Shanghai")).getYear();
                assertThat(args.path("startDate").asText()).isEqualTo(year + "-11-01");
                assertThat(args.path("endDate").asText()).isEqualTo(year + "-11-30");
            }
        } finally {
            f.close();
        }
    }

    @Test
    void plainIncomePeriodSurvivesExtractionWithoutRoleCheck() throws Exception {
        var f = new Fixture();
        try {
            var tool = spy(new com.cretas.aims.ai.tool.impl.workdesk.IncomeStatementQueryTool());
            doReturn("{\"success\":true,\"data\":{\"message\":\"INCOME_RESULT\"}}").when(tool).execute(any(), any());
            String input = "2026年11月利润表";
            f.modelAnswers(input, Map.of("querySubject", "利润表", "unsupportedConditions", List.of()),
                    tool, "INCOME_STATEMENT_QUERY", "利润表");
            for (var result : List.of(f.execute(input), f.stream(input))) {
                assertThat(result.path("status").asText()).as(result.toString()).isEqualTo("SUCCESS");
                assertThat(result.toString()).doesNotContain("暂不支持按");
            }
            var calls = ArgumentCaptor.forClass(ToolCall.class);
            verify(tool, times(2)).execute(calls.capture(), any());
            for (var call : calls.getAllValues()) {
                var args = mapper.readTree(call.getFunction().getArguments());
                assertThat(args.path("startYear").asInt()).as(args.toString()).isEqualTo(2026);
                assertThat(args.path("startMonth").asInt()).isEqualTo(11);
                assertThat(args.path("endYear").asInt()).isEqualTo(2026);
                assertThat(args.path("endMonth").asInt()).isEqualTo(11);
            }
            verify(f.h.llm, times(2)).chatWithTools(anyString(), anyString(), anyList());
            verify(f.h.llm, never()).chatWithTools(anyString(), anyString(), anyList(), any());
            verify(f.h.llm, never()).chatWithTools(anyString(), anyString(), anyList(), any(), anyString());
        } finally {
            f.close();
        }
    }

    @Test
    void financialStatementToolsExtractAndAreGuardedAndOtherDomainsAreUntouched() {
        for (var statement : statements()) {
            var tool = statement.tool();
            assertThat(tool.getParametersSchema().get(ToolDispatchService.EXTRACT_OPTIONAL_FLAG))
                    .as(tool.getToolName()).isEqualTo(true);
            assertThat(guarded(tool)).as(tool.getToolName()).isTrue();
        }
        // 阴性对照: 域外的只读工具、域内的写工具都不受这条规则管
        var outside = Mockito.mock(ToolExecutor.class);
        when(outside.getToolName()).thenReturn("attendance_today");
        when(outside.getAccessMode()).thenReturn(ToolExecutor.AccessMode.READ);
        assertThat(guarded(outside)).isFalse();
        assertThat(guarded(
                new com.cretas.aims.ai.tool.impl.finance.PaymentRecordTool())).isFalse();
    }
}
