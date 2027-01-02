package com.cretas.aims.service.execution;

import com.cretas.aims.ai.client.DashScopeClient;
import com.cretas.aims.ai.dto.ChatCompletionResponse;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.*;
import com.cretas.aims.ai.tool.impl.material.MaterialBatchQueryTool;
import com.cretas.aims.config.ColloquialMappings;
import com.cretas.aims.config.TimeNormalizationRules;
import com.cretas.aims.dto.intent.IntentMatchResult;
import com.cretas.aims.dto.ai.*;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.dto.material.MaterialBatchDTO;
import com.cretas.aims.dto.material.MaterialBatchListFilter;
import com.cretas.aims.entity.config.AIIntentConfig;
import com.cretas.aims.repository.FactoryEntityDirectoryRepository;
import com.cretas.aims.repository.intent.FlywheelMasterDataRepository;
import com.cretas.aims.service.MaterialBatchService;
import com.cretas.aims.service.ParameterExtractionLearningService;
import com.cretas.aims.service.calibration.*;
import com.cretas.aims.service.entity.FactoryEntityResolver;
import com.cretas.aims.service.impl.ResultFormatterServiceImpl;
import com.cretas.aims.service.impl.QueryPreprocessorServiceImpl;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.*;
import org.springframework.test.util.ReflectionTestUtils;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class MaterialBatchExtractionContractTest {
    private final ObjectMapper mapper = new ObjectMapper();
    private final DashScopeClient llm = mock(DashScopeClient.class);
    private final MaterialBatchService batches = mock(MaterialBatchService.class);
    private final FactoryEntityDirectoryRepository directory = mock(FactoryEntityDirectoryRepository.class);
    private ToolDispatchService dispatch;
    private MaterialBatchQueryTool tool;
    private ToolRbacEnforcer rbac;

    @BeforeEach void setup() {
        ToolRegistry registry = mock(ToolRegistry.class);
        when(registry.isToolEnabledForFactory(anyString(), anyString())).thenReturn(true);
        ToolCallRedundancyService redundancy = mock(ToolCallRedundancyService.class);
        when(redundancy.computeParametersHash(anyMap())).thenReturn("hash");
        dispatch = new ToolDispatchService(registry, mapper, llm, redundancy, mock(SelfCorrectionService.class),
                mock(CorrectionAgentService.class), mock(ExternalVerifierService.class),
                mock(ToolResultValidatorService.class), mock(ParameterExtractionLearningService.class));
        ReflectionTestUtils.setField(dispatch, "writeConversationAdmission", mock(WriteConversationAdmission.class));
        rbac = mock(ToolRbacEnforcer.class);
        when(rbac.check(any(), anyMap())).thenReturn(ToolRbacEnforcer.Decision.allow());
        ReflectionTestUtils.setField(dispatch, "toolRbacEnforcer", rbac);
        ReflectionTestUtils.setField(dispatch, "writeGuardService", new WriteGuardService());
        tool = new MaterialBatchQueryTool();
        ReflectionTestUtils.setField(tool, "objectMapper", mapper);
        ReflectionTestUtils.setField(tool, "materialBatchService", batches);
        var resolver = new FactoryEntityResolver(directory, mock(FlywheelMasterDataRepository.class));
        ReflectionTestUtils.setField(tool, "entityResolver", resolver);
        ReflectionTestUtils.setField(dispatch, "factoryEntityResolver", resolver);
        when(directory.findMaterialRows("F006")).thenReturn(List.of());
        when(batches.getMaterialBatchList(eq("F006"), any(), any())).thenReturn(PageResponse.of(List.of(), 1, 10, 0L));
    }

    private void returns(String json) {
        var response = mock(ChatCompletionResponse.class);
        when(llm.chatWithTools(anyString(), anyString(), anyList(), any())).thenReturn(response);
        when(llm.hasToolCalls(response)).thenReturn(true);
        when(llm.getFirstToolCall(response)).thenReturn(ToolCall.of("call", "extract_parameters", json));
    }

    private IntentExecuteResponse run(String input) throws Exception {
        var intent = AIIntentConfig.builder().intentCode("MATERIAL_BATCH_QUERY").intentCategory("QUERY")
                .intentName("原料批次").toolName(tool.getToolName()).build();
        return dispatch.executeWithTool(tool, "F006", IntentExecuteRequest.builder().userInput(input).context(Map.of()).build(),
                intent, 1L, "factory_super_admin", null);
    }

    private static final String PRODUCT = "QA1225-B369-CYCLE";
    private static final LocalDate TODAY = LocalDate.of(2027, 1, 2);

    private IntentExecuteResponse datedQuery(String input, String arguments) throws Exception {
        return datedQuery(input, arguments, Map.of());
    }

    private IntentExecuteResponse datedQuery(String input, String arguments, Map<String, Object> context) throws Exception {
        var preprocessor = new QueryPreprocessorServiceImpl(new TimeNormalizationRules(), new ColloquialMappings(),
                null, null, mapper, null, null);
        ReflectionTestUtils.setField(dispatch, "queryPreprocessorService", preprocessor);
        ReflectionTestUtils.setField(dispatch, "factoryDateClock", java.time.Clock.fixed(
                java.time.Instant.parse("2027-01-02T02:03:45Z"), java.time.ZoneOffset.UTC));
        var processed = preprocessor.preprocessRulesOnly(input, TODAY.atStartOfDay());
        assertThat(processed.hasTimeRange()).isTrue();
        when(directory.findMaterialRows("F006")).thenReturn(Collections.singletonList(
                new Object[]{"M1", PRODUCT, "M001", "肉类", "kg", true}));
        mapper.findAndRegisterModules();
        var prior = MaterialBatchDTO.builder().batchNumber("LOT-OLD").materialName(PRODUCT)
                .receiptDate(TODAY.minusDays(10)).currentQuantity(new BigDecimal("36")).unit("kg").build();
        when(batches.getMaterialBatchList(eq("F006"), any(), any())).thenAnswer(call -> {
            MaterialBatchListFilter filter = call.getArgument(2);
            boolean included = filter.receiptFrom() == null || !prior.getReceiptDate().isBefore(filter.receiptFrom());
            return PageResponse.of(included ? List.of(prior) : List.of(), 1, 20, included ? 1L : 0L);
        });
        returns(arguments);
        var intent = AIIntentConfig.builder().intentCode("MATERIAL_BATCH_QUERY").intentCategory("MATERIAL")
                .intentName("原料批次").toolName(tool.getToolName()).build();
        var request = IntentExecuteRequest.builder().userInput(input).context(context)
                .serverPaginationReplay(Boolean.TRUE.equals(context.get(ReadPaginationSupport.REPLAY_KEY))).build();
        var result = dispatch.executeWithTool(tool, "F006", request, intent, 1L, "factory_super_admin",
                IntentMatchResult.builder().preprocessedQuery(processed).build());
        assertThat(result.getStatus()).as(result.getMessage()).isEqualTo("SUCCESS");
        return result;
    }

    @Test void todayNamedStockIncludesEarlierReceiptsWithoutAnAppliedPeriod() throws Exception {
        var result = datedQuery("今天QA1225-B369-CYCLE库存多少",
                "{\"materialName\":\"" + PRODUCT + "\",\"queryScope\":\"FILTERED\",\"dateBasis\":\"CURRENT_STOCK\"}");
        verify(llm).chatWithTools(anyString(), anyString(), argThat(tools ->
                tools.get(0).getFunction().getParameters().get("required").equals(List.of("dateBasis"))), any());
        verify(batches).getMaterialBatchList(eq("F006"), any(), eq(new MaterialBatchListFilter("M1", null, null)));
        verifyNoMoreInteractions(batches);
        assertThat(String.valueOf(result.getResultData())).doesNotContain(TimeRangeFilter.APPLIED, "startDate", "endDate");
        assertThat(new ResultFormatterServiceImpl().format(result)).contains(PRODUCT, "LOT-OLD", "36kg", "当前剩余合计")
                .doesNotContain("没有时间在");
    }

    @Test void currentMonthBalanceIncludesPriorReceipts() throws Exception {
        var result = datedQuery("这个月" + PRODUCT + "还剩多少",
                mapper.writeValueAsString(Map.of("materialName", PRODUCT, "dateBasis", "CURRENT_STOCK")));
        verify(batches).getMaterialBatchList(eq("F006"), any(), eq(new MaterialBatchListFilter("M1", null, null)));
        assertThat(String.valueOf(result.getResultData())).doesNotContain(TimeRangeFilter.APPLIED, "startDate", "endDate");
        assertThat(new ResultFormatterServiceImpl().format(result)).contains("LOT-OLD", "36kg", "当前剩余合计");
    }

    @Test void currentMonthReceiptsKeepTheirWindowEvenForRemainingStock() throws Exception {
        var result = datedQuery("本月入库的" + PRODUCT + "还剩多少",
                mapper.writeValueAsString(Map.of("materialName", PRODUCT, "dateBasis", "RECEIPT_DATE")));
        verify(batches).getMaterialBatchList(eq("F006"), any(), eq(new MaterialBatchListFilter("M1",
                TODAY.withDayOfMonth(1), TODAY.withDayOfMonth(31))));
        assertThat(String.valueOf(result.getResultData())).contains(TimeRangeFilter.APPLIED).doesNotContain("LOT-OLD");
    }

    @Test void balancePageReplayDoesNotReinterpretOriginalDate() throws Exception {
        var result = datedQuery("今天QA1225-B369-CYCLE库存多少", "{}", Map.of(
                ReadPaginationSupport.REPLAY_KEY, true, "page", 2, "size", 20,
                "dateBasis", "CURRENT_STOCK", "materialName", PRODUCT));
        verifyNoInteractions(llm);
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> p.getPage() == 2),
                eq(new MaterialBatchListFilter("M1", null, null)));
        assertThat(String.valueOf(result.getResultData())).doesNotContain(TimeRangeFilter.APPLIED);
    }

    @Test void explicitReceiptDatesSurviveAnInferredSnapshot() throws Exception {
        LocalDate from = TODAY.minusDays(6);
        datedQuery("今天QA1225-B369-CYCLE库存多少", "{\"dateBasis\":\"CURRENT_STOCK\"}",
                Map.of("materialName", PRODUCT, "startDate", from.toString(), "endDate", TODAY.toString()));
        verify(batches).getMaterialBatchList(eq("F006"), any(), eq(new MaterialBatchListFilter("M1", from, TODAY)));
    }

    @Test void todayReceiptListStillFiltersByReceiptDate() throws Exception {
        var result = datedQuery("今天入库的批次", "{\"dateBasis\":\"RECEIPT_DATE\"}");
        verify(batches).getMaterialBatchList(eq("F006"), any(), eq(new MaterialBatchListFilter(null, TODAY, TODAY)));
        assertThat(new ResultFormatterServiceImpl().format(result)).contains("2027-01-02 至 2027-01-02")
                .doesNotContain("LOT-OLD");
    }

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.ValueSource(ints = {0, -1, Integer.MAX_VALUE})
    void modelCannotOverrideStockPageSize(int size) throws Exception {
        datedQuery("今天QA1225-B369-CYCLE库存多少", mapper.writeValueAsString(Map.of(
                "dateBasis", "CURRENT_STOCK", "materialName", PRODUCT, "size", size)));
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> p.getSize() == 20),
                eq(new MaterialBatchListFilter("M1", null, null)));
    }

    @Test void namedReceiptListKeepsItsWindowEvenWithASeparateBalance() throws Exception {
        var result = datedQuery("今天入库的QA1225-B369-CYCLE批次",
                "{\"materialName\":\"" + PRODUCT + "\",\"dateBasis\":\"RECEIPT_DATE\"}");
        verify(batches).getMaterialBatchList(eq("F006"), any(), eq(new MaterialBatchListFilter("M1", TODAY, TODAY)));
        assertThat(String.valueOf(result.getResultData())).contains(TimeRangeFilter.APPLIED).doesNotContain("LOT-OLD");
    }

    @Test void historicalPeriodCannotBeRemovedBySnapshotArgument() throws Exception {
        datedQuery("昨天入库的QA1225-B369-CYCLE批次",
                "{\"materialName\":\"" + PRODUCT + "\",\"dateBasis\":\"CURRENT_STOCK\"}");
        verify(batches).getMaterialBatchList(eq("F006"), any(),
                eq(new MaterialBatchListFilter("M1", TODAY.minusDays(1), TODAY.minusDays(1))));
    }

    @Test void unknownNameReachesQueryAndFormatter() throws Exception {
        returns("{\"materialName\":\"火星牛肉\"}");
        var result = run("查询火星牛肉的原料批次");
        assertThat(result.getStatus()).isEqualTo("SUCCESS");
        verify(llm).chatWithTools(anyString(), anyString(), anyList(), any());
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> "火星牛肉".equals(p.getKeyword())), any(MaterialBatchListFilter.class));
        assertThat(String.valueOf(result.getResultData())).contains("火星牛肉");
        assertThat(new ResultFormatterServiceImpl().format(result)).contains("没有找到名为 火星牛肉 的原料批次（0 条）");
    }

    @Test void explicitAllUsesUnfilteredList() throws Exception {
        returns("{}");
        run("查询原料批次");
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> p.getKeyword() == null), eq(MaterialBatchListFilter.NONE));
    }

    @Test void forcedExtractionWithoutToolCallNeverQueries() throws Exception {
        var response = mock(ChatCompletionResponse.class);
        when(llm.chatWithTools(anyString(), anyString(), anyList(), any())).thenReturn(response);
        var result = run("查询原料批次");
        assertThat(result.getStatus()).isEqualTo("NEED_MORE_INFO");
        assertThat(result.getMessage()).contains("无法识别", "未执行查询");
        verify(llm).chatWithTools(anyString(), anyString(), anyList(), eq(
                Map.of("type", "function", "function", Map.of("name", "extract_parameters"))));
        verifyNoInteractions(batches);
    }

    @Test void filteredScopeWithoutUsableConditionNeverQueries() throws Exception {
        returns("{\"queryScope\":\"FILTERED\"}");
        var result = run("查询有条件的原料批次");
        assertThat(result.getMessage()).contains("条件无法识别");
        verifyNoInteractions(batches);
    }

    @Test void allScopeUsesUnfilteredList() throws Exception {
        returns("{\"queryScope\":\"ALL\"}");
        run("查询原料批次");
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> p.getKeyword() == null), eq(MaterialBatchListFilter.NONE));
    }

    @Test void zeroResultNamesBothNameAndStatus() {
        var response = IntentExecuteResponse.builder().status("SUCCESS").intentCode("MATERIAL_BATCH_QUERY")
                .resultData(Map.of("content", List.of(), "totalElements", 0,
                        "queryConditions", Map.of("materialName", "青豆", "status", "EXPIRED"),
                        "appliedStatusFilter", Map.of("code", "EXPIRED", "label", "已过期"))).build();
        assertThat(new ResultFormatterServiceImpl().format(response))
                .isEqualTo("没有找到名为 青豆、状态为 已过期 的原料批次（0 条）");
    }

    @Test void extractionFailureNeverQueries() throws Exception {
        when(llm.chatWithTools(anyString(), anyString(), anyList(), any())).thenThrow(new RuntimeException("timeout"));
        var result = run("查询火星牛肉的原料批次");
        assertThat(result.getStatus()).isEqualTo("NEED_MORE_INFO");
        verifyNoInteractions(batches);
    }

    // 点名原料后另有一次不限入库日期的合计查询 (STOCK-REMAINING-TOTAL-1215): 下面三条改为「每次都带同样的条件」
    @Test void knownNameReturnsTwoAndKeepsStatus() throws Exception {
        when(directory.findMaterialRows("F006")).thenReturn(Collections.singletonList(
                new Object[]{"M1", "QA-ACC1204-B290-原料", "M001", "肉类", "kg", true}));
        var rows = List.of(MaterialBatchDTO.builder().batchNumber("B1").build(), MaterialBatchDTO.builder().batchNumber("B2").build());
        when(batches.getMaterialBatchList(eq("F006"), any(), any())).thenReturn(PageResponse.of(rows, 1, 10, 2L));
        returns("{\"materialName\":\"QA-ACC1204-B290-原料\"}");
        var result = run("查询QA-ACC1204-B290-原料已过期的原料批次");
        assertThat(result.getStatus()).isEqualTo("SUCCESS");
        verify(batches, org.mockito.Mockito.atLeastOnce()).getMaterialBatchList(eq("F006"), argThat(p -> "EXPIRED".equals(p.getStatus())),
                argThat(f -> "M1".equals(f.materialTypeId())));
        assertThat(String.valueOf(result.getResultData())).contains("B1", "B2");
    }

    @Test void materialNameMisplacedInBatchNumberUsesExactFactoryMasterData() throws Exception {
        when(directory.findMaterialRows("F006")).thenReturn(Collections.singletonList(
                new Object[]{"M1", "QA-ACC1204-B290-原料", "M001", "肉类", "kg", true}));
        var rows = List.of(MaterialBatchDTO.builder().batchNumber("QA-ACC1204-B290-RAW-OK").build(),
                MaterialBatchDTO.builder().batchNumber("QA-ACC1204-B290-RAW-CCP").build());
        when(batches.getMaterialBatchList(eq("F006"), any(), any())).thenReturn(PageResponse.of(rows, 1, 10, 2L));
        returns("{\"batchNumber\":\"QA-ACC1204-B290-原料\"}");
        var result = run("查询QA-ACC1204-B290-原料的批次");
        verify(batches, org.mockito.Mockito.atLeastOnce()).getMaterialBatchList(eq("F006"), argThat(p -> p.getKeyword() == null && p.getStatus() == null),
                argThat(f -> "M1".equals(f.materialTypeId())));
        assertThat(String.valueOf(result.getResultData())).contains("QA-ACC1204-B290-RAW-OK", "QA-ACC1204-B290-RAW-CCP", "materialName");
    }

    @Test void productionBadExtractionMustNotInventStatus() throws Exception {
        when(directory.findMaterialRows("F006")).thenReturn(Collections.singletonList(
                new Object[]{"M1", "QA-ACC1204-B290-原料", "M001", "肉类", "kg", true}));
        var rows = List.of(MaterialBatchDTO.builder().batchNumber("QA-ACC1204-B290-RAW-OK").build(),
                MaterialBatchDTO.builder().batchNumber("QA-ACC1204-B290-RAW-CCP").build());
        when(batches.getMaterialBatchList(eq("F006"), any(), any())).thenReturn(PageResponse.of(rows, 1, 10, 2L));
        returns("{\"batchNumber\":\"QA-ACC1204-B290-原料\",\"status\":\"IN_STOCK\"}");
        var result = run("查询QA-ACC1204-B290-原料的批次");
        verify(batches, org.mockito.Mockito.atLeastOnce()).getMaterialBatchList(eq("F006"), argThat(p -> p.getKeyword() == null && p.getStatus() == null),
                argThat(f -> "M1".equals(f.materialTypeId())));
        assertThat(new ResultFormatterServiceImpl().format(result)).contains("QA-ACC1204-B290-RAW-OK", "QA-ACC1204-B290-RAW-CCP");
    }

    @Test void ambiguousStatusesReachToolWithClearMessage() throws Exception {
        returns("{\"status\":\"EXPIRED\"}");
        for (String input : List.of("快过期的原料批次", "已用完和已过期的批次")) {
            var result = run(input);
            String shown = String.valueOf(result.getMessage()) + " " + String.valueOf(result.getFormattedText());
            assertThat(shown).doesNotContain("请稍后重试");
            assertThat(shown).containsAnyOf("没认出", "请分开问");
        }
        verifyNoInteractions(batches);
    }

    @Test void unspokenRealMaterialInBatchNumberIsNotMoved() throws Exception {
        when(directory.findMaterialRows("F006")).thenReturn(Collections.singletonList(
                new Object[]{"M1", "青豆", "M001", "肉类", "kg", true}));
        returns("{\"batchNumber\":\"青豆\"}");
        run("查询原料批次");
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> "青豆".equals(p.getKeyword())),
                argThat(f -> f.materialTypeId() == null));
    }

    @Test void existingStatusSurvivesDifferentUnspokenModelStatus() throws Exception {
        returns("{\"status\":\"EXPIRED\"}");
        var intent = AIIntentConfig.builder().intentCode("MATERIAL_BATCH_QUERY").intentCategory("QUERY")
                .intentName("原料批次").toolName(tool.getToolName()).build();
        dispatch.executeWithTool(tool, "F006", IntentExecuteRequest.builder().userInput("查询原料批次")
                .context(Map.of("status", "USED_UP")).build(), intent, 1L, "factory_super_admin", null);
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> "USED_UP".equals(p.getStatus())), any());
    }

    @Test void criticCorrectionDropsAmbiguousStatusWithoutThrowing() {
        var params = new HashMap<String, Object>();
        params.put("userInput", "快过期的原料批次");
        ReflectionTestUtils.invokeMethod(dispatch, "replaceWithGroundedCorrection", params,
                Map.of("status", "EXPIRED"), tool, "F006", 1L, "factory_super_admin");
        assertThat(params).doesNotContainKey("status");
    }

    @Test void skillGlobalAndPlanGroundingDropAmbiguousStatus() throws Exception {
        var registry = mock(ToolRegistry.class);
        String name = "cold_chain_temp_query";
        when(registry.getExecutor(name)).thenReturn(Optional.of(tool));
        when(registry.hasExecutor(name)).thenReturn(true);
        var skill = com.cretas.aims.dto.skill.SkillDefinition.builder()
                .name("cold-chain-monitoring").tools(List.of(name)).build();
        var context = com.cretas.aims.dto.skill.SkillContext.builder()
                .factoryId("F006").userId("1").userRole("factory_super_admin")
                .userQuery("快过期的原料批次").build();
        var executor = new com.cretas.aims.service.skill.impl.SkillExecutorImpl(registry, llm, mapper);
        var plans = mapper.readTree("[{\"tool_name\":\"cold_chain_temp_query\",\"params\":{\"status\":\"EXPIRED\"}}]");
        Map<String, Object> result = ReflectionTestUtils.invokeMethod(executor, "groundSkillParameters", skill,
                context, Map.of("status", "EXPIRED", "_tools_to_execute", plans), Map.of());
        assertThat(result).doesNotContainKey("status");
        assertThat(((com.fasterxml.jackson.databind.JsonNode) result.get("_tools_to_execute"))
                .get(0).path("params").has("status")).isFalse();
    }

    @Test void realBatchNumberAndExplicitStatusRemainFilters() throws Exception {
        returns("{\"batchNumber\":\"BN-001\",\"status\":\"USED_UP\"}");
        run("查询批号BN-001已用完的批次");
        verify(batches).getMaterialBatchList(eq("F006"),
                argThat(p -> "BN-001".equals(p.getKeyword()) && "USED_UP".equals(p.getStatus())), any());
    }

    @Test void spokenStatusOverridesDifferentModelStatus() throws Exception {
        returns("{\"status\":\"IN_STOCK\"}");
        run("查询已用完的原料批次");
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> "USED_UP".equals(p.getStatus())), any());
    }

    @Test void statusDescriptionForbidsDefaults() {
        var properties = (Map<?, ?>) tool.getParametersSchema().get("properties");
        var status = (Map<?, ?>) properties.get("status");
        assertThat(String.valueOf(status.get("description"))).contains("未提及状态必须省略", "不得默认或推测状态");
    }

    @Test void duplicateExtractedNamesAskForOneMaterial() throws Exception {
        when(directory.findMaterialRows("F006")).thenReturn(Arrays.asList(
                new Object[]{"M1", "青豆", "M001", "肉类", "kg", true},
                new Object[]{"M2", "青豆", "M002", "肉类", "kg", true}));
        returns("{\"materialName\":\"青豆\"}");
        var result = run("查询青豆的原料批次");
        assertThat(String.valueOf(result.getResultData())).contains("青豆");
        assertThat(new ResultFormatterServiceImpl().format(result)).contains("请选一个原料");
        verifyNoInteractions(batches);
    }

    @Test void duplicateNamedReadTargetsAskForOneMaterial() throws Exception {
        when(directory.findMaterialRows("F006")).thenReturn(Arrays.asList(
                new Object[]{"M1", "青豆", "M001", "肉类", "kg", true},
                new Object[]{"M2", "青豆", "M002", "肉类", "kg", true}));
        returns("{}");
        var result = run("查询青豆的原料批次");
        assertThat(String.valueOf(result.getResultData())).contains("青豆");
        assertThat(new ResultFormatterServiceImpl().format(result)).contains("请选一个原料");
        verifyNoInteractions(batches);
    }

    @Test void missingOrInventedModelResultCannotBroadenQuery() throws Exception {
        returns("{\"materialName\":\"模型编造\"}");
        var result = run("查询火星牛肉的原料批次");
        assertThat(result.getStatus()).isEqualTo("NEED_MORE_INFO");
        verifyNoInteractions(batches);
    }

    @Test void emptyPageDoesNotPretendTotalIsZero() {
        var response = IntentExecuteResponse.builder().status("SUCCESS").intentCode("MATERIAL_BATCH_QUERY")
                .intentCategory("MATERIAL").resultData(Map.of("content", List.of(), "totalElements", 2,
                        "queryConditions", Map.of("materialName", "青豆"))).build();
        assertThat(new ResultFormatterServiceImpl().format(response)).contains("共 2 条").doesNotContain("0 条");
    }

    @Test void serviceErrorNeverBecomesZeroResults() {
        var response = IntentExecuteResponse.builder().status("FAILED").intentCode("MATERIAL_BATCH_QUERY")
                .intentCategory("MATERIAL").message("查询服务失败")
                .resultData(Map.of("content", List.of(), "totalElements", 0,
                        "queryConditions", Map.of("materialName", "青豆"))).build();
        assertThat(new ResultFormatterServiceImpl().format(response)).isEqualTo("查询服务失败");
    }

    @Test void explicitNameAndBatchBothReachDatabaseFilters() throws Exception {
        returns("{\"materialName\":\"火星牛肉\",\"batchNumber\":\"BN-001\"}");
        run("查询「火星牛肉」批号BN-001的原料批次");
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> "BN-001".equals(p.getKeyword())),
                argThat(f -> "火星牛肉".equals(f.additionalKeyword())));
    }

    @Test void delimitedUnknownNameIsPreservedEvenWhenModelReturnsNoName() throws Exception {
        returns("{}");
        run("查询原料「火星牛肉」的批次");
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> "火星牛肉".equals(p.getKeyword())), any());
    }

    @Test void inventedTypeIdCannotReplaceLiteralName() throws Exception {
        returns("{\"materialName\":\"火星牛肉\",\"materialTypeId\":\"invented-id\"}");
        run("查询火星牛肉的原料批次");
        verify(batches).getMaterialBatchList(eq("F006"), argThat(p -> "火星牛肉".equals(p.getKeyword())),
                argThat(f -> f.materialTypeId() == null));
    }

    @Test void deniedOperatorCannotReachExtractionOrQuery() throws Exception {
        when(rbac.check(any(), anyMap())).thenReturn(ToolRbacEnforcer.Decision.deny("权限不足", Set.of("warehouse:read")));
        var intent = AIIntentConfig.builder().intentCode("MATERIAL_BATCH_QUERY").intentCategory("MATERIAL")
                .intentName("原料批次").toolName(tool.getToolName()).build();
        var response = dispatch.executeWithTool(tool, "F006", IntentExecuteRequest.builder()
                .userInput("查询原料批次").context(Map.of()).build(), intent, 1L, "operator", null);
        assertThat(response.getStatus()).isEqualTo("PERMISSION_DENIED");
        verifyNoInteractions(batches);
        verify(llm, never()).chatWithTools(anyString(), anyString(), anyList(), any());
    }
}
