package com.cretas.aims.service.execution;

import com.cretas.aims.ai.client.PythonLLMClient;
import com.cretas.aims.ai.dto.ChatCompletionResponse;
import com.cretas.aims.ai.dto.Tool;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.ai.tool.ToolRbacEnforcer;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.ai.tool.ToolRegistry;
import com.cretas.aims.ai.tool.WriteGuardService;
import com.cretas.aims.ai.tool.gateway.readperm.ToolReadPermissionGate;
import com.cretas.aims.ai.tool.impl.report.ReportSalesMarginSummaryTool;
import com.cretas.aims.ai.tool.impl.report.ReportShippedGrossProfitTool;
import com.cretas.aims.client.PythonSmartBIClient;
import com.cretas.aims.dto.ai.IntentExecuteRequest;
import com.cretas.aims.dto.intent.IntentMatchResult;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.config.AIIntentConfig;
import com.cretas.aims.entity.smartbi.enums.UploadStatus;
import com.cretas.aims.entity.smartbi.postgres.SmartBiPgExcelUpload;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.smartbi.postgres.SmartBiPgExcelUploadRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.security.InsightPriceAccess;
import com.cretas.aims.security.PriceFieldResponseAdvice;
import com.cretas.aims.security.PriceVisibility;
import com.cretas.aims.service.AIIntentService;
import com.cretas.aims.service.canvas.ThresholdKeys;
import com.cretas.aims.service.canvas.ThresholdResolverService;
import com.cretas.aims.service.consent.LlmEgressGuard;
import com.cretas.aims.service.execution.StreamTurnCollectorEntryParityContractTest.Entry;
import com.cretas.aims.service.execution.StreamTurnCollectorEntryParityContractTest.Harness;
import com.cretas.aims.service.impl.PermissionServiceImpl;
import com.cretas.aims.service.smartbi.GoldDashboardBuilder;
import com.cretas.aims.service.smartbi.SalesAnalysisService;
import com.cretas.aims.testutil.PermissionRepositoryFixtures;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.junit.jupiter.params.provider.NullSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.ObjectProvider;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;
import static org.springframework.test.util.ReflectionTestUtils.setField;

class ReadToolPathGoldToolsContractTest {
    private static final String F = "F006", ROLE = "finance_manager", CODE = "REPORT_SALES_MARGIN_SUMMARY";
    private static final String SALES = "report_sales_margin_summary", SHIPPED = "report_shipped_gross_profit";
    private static final long USER = 1707L;

    private final User user = new User();
    private final ToolRegistry registry = mock(ToolRegistry.class);
    private final AIIntentService intents = mock(AIIntentService.class);
    private final PythonLLMClient model = mock(PythonLLMClient.class);
    private final ReportSalesMarginSummaryTool sales = new ReportSalesMarginSummaryTool();
    private final ReportShippedGrossProfitTool shipped = new ReportShippedGrossProfitTool();
    private final AIIntentConfig intent = AIIntentConfig.builder().intentCode(CODE).intentCategory("REPORT")
            .intentName("销售额与毛利汇总").businessType("FACTORY").isActive(true).toolName(SALES)
            .requiredPermission("finance:read,finance:read_write").build();
    private final ObjectMapper mapper = new ObjectMapper();
    private ReadToolPath path;
    private List<String> offered;

    @BeforeEach
    void setup() {
        user.setId(USER);
        user.setFactoryId(F);
        user.setIsActive(true);
        user.setRoleCode(ROLE);
        var users = mock(UserRepository.class);
        when(users.findById(USER)).thenReturn(Optional.of(user));
        when(users.findByIdAndFactoryId(USER, F)).thenReturn(Optional.of(user));
        var permissions = new PermissionServiceImpl();
        PermissionRepositoryFixtures.installSuccessfulEmpty(permissions);
        var guard = new ToolRbacGuard();
        setField(guard, "userRepository", users);
        setField(guard, "permissionService", permissions);
        var rbac = new ToolRbacEnforcer();
        setField(rbac, "rbacGuard", guard);
        var intentGate = new IntentPermissionGate();
        setField(intentGate, "rbacGuard", guard);
        var read = new ToolReadPermissionGate(null, null, users, permissions, null, null, null);
        when(intents.getIntentByCode(F, CODE)).thenReturn(Optional.of(intent));
        for (ToolExecutor tool : List.of(sales, shipped)) {
            when(registry.getExecutor(tool.getToolName())).thenReturn(Optional.of(tool));
            when(registry.isToolEnabledForFactory(F, tool.getToolName())).thenReturn(true);
        }
        path = new ReadToolPath(new ReadToolPathSwitch("on", "chat", 8000, ""), registry, read,
                rbac, new WriteGuardService(), intentGate, intents, model, LlmEgressGuard.standalone(), mapper);
        setField(path, "insightPrices", new InsightPriceAccess(users, new PriceVisibility(permissions)));
    }

    private void select(String name) {
        var message = new ChatCompletionResponse.Message();
        message.setToolCalls(List.of(ToolCall.of("call", name, "{}")));
        var choice = new ChatCompletionResponse.Choice();
        choice.setMessage(message);
        var response = new ChatCompletionResponse();
        response.setChoices(List.of(choice));
        when(model.chatCompletionWithTools(anyList(), anyList(), any(), any(), any())).thenAnswer(call -> {
            offered = call.<List<Tool>>getArgument(1).stream().map(t -> t.getFunction().getName()).toList();
            return response;
        });
    }

    private ReadToolPath.Decision decide() {
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, USER, F, user.getRoleCode());
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            return path.decide(F, USER, user.getRoleCode(), "stream", "本月销售额", List.of());
        }
    }

    @Test
    void financeSeesBothSystemToolsAndSalesReadsGoldDailySummary() throws Exception {
        var analysis = mock(SalesAnalysisService.class);
        when(analysis.servesGoldPrimary(F)).thenReturn(true);
        var gold = mock(GoldDashboardBuilder.class);
        when(gold.emptyPeriodNotice(eq(F), any(), any())).thenReturn("期间没有记录");
        var view = mock(PriceFieldResponseAdvice.class);
        when(view.showsSpec(any(), any())).thenReturn(true);
        when(view.showsKey(any(), any())).thenReturn(true);
        setField(sales, "salesAnalysis", analysis);
        setField(sales, "gold", gold);
        setField(sales, "priceView", view);
        setField(sales, "objectMapper", mapper);
        select(SALES);
        var decision = decide();
        assertThat(offered).containsExactly(SALES, SHIPPED, ReadToolPath.HAND_OFF);
        assertThat(decision.tool()).isSameAs(sales);
        String result = decision.tool().execute(ToolCall.of("call", SALES, "{}"),
                TrustedExecutionContext.principal(F, USER, ROLE));
        assertThat(mapper.readTree(result).at("/data/data/source").asText()).isEqualTo("gold");
        verify(gold).emptyPeriodNotice(eq(F), any(), any());
    }

    @ParameterizedTest
    @ValueSource(strings = {"viewer", "sales_manager", "operator"})
    void missingModuleOrAmountAccessHidesBothEvenWhenIntentAllowsTheRole(String role) {
        intent.setRequiredPermission(null);
        when(intents.hasPermission(F, CODE, role)).thenReturn(true);
        user.setRoleCode(role);
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.NO_VISIBLE_TOOL);
        verifyNoInteractions(model);
        for (ToolExecutor tool : List.of(sales, shipped)) {
            assertThat(path.denyBeforeExecute(tool, F, USER, role, "stream")).isPresent();
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {SALES, SHIPPED})
    void factoryCanDisableEitherMemberAndModelCannotSelectIt(String disabled) {
        when(registry.isToolEnabledForFactory(F, disabled)).thenReturn(false);
        select(disabled);
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.TOOL_NOT_OFFERED);
        assertThat(offered).containsExactly(SALES.equals(disabled) ? SHIPPED : SALES, ReadToolPath.HAND_OFF);
        assertThat(path.denyBeforeExecute(registry.getExecutor(disabled).orElseThrow(), F, USER, ROLE, "stream"))
                .contains("TOOL_DISABLED");
    }

    @Test
    void foreignActorOrForeignInactiveReboundOrRestrictedIntentCannotOfferEitherMember() {
        user.setFactoryId("OTHER");
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.NO_VISIBLE_TOOL);
        user.setFactoryId(F);
        intent.setFactoryId("OTHER");
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.NO_VISIBLE_TOOL);
        intent.setFactoryId(F);
        intent.setIsActive(false);
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.NO_VISIBLE_TOOL);
        intent.setIsActive(true);
        intent.setToolName("report_sheet_gross_profit");
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.NO_VISIBLE_TOOL);
        intent.setToolName(SALES);
        intent.setRequiredPermission("ungranted:read");
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.NO_VISIBLE_TOOL);
        intent.setRequiredPermission(null);
        assertThat(decide().reason()).isEqualTo(ReadToolPath.Reason.NO_VISIBLE_TOOL);
        verify(intents, times(2)).hasPermission(F, CODE, ROLE);
        verifyNoInteractions(model);
    }

    private Harness entry(Entry entry) throws Exception {
        var h = new Harness(entry);
        h.role = ROLE;
        when(h.permissionGate.check(any(), eq(USER), eq(ROLE))).thenReturn(IntentPermissionGate.PermissionCheck.allowed());
        when(h.toolRegistry.getExecutor(SHIPPED)).thenReturn(Optional.of(shipped));
        when(h.toolRegistry.getExecutor(SALES)).thenReturn(Optional.of(sales));
        h.build();
        setField(h.sse, "intentToolGroups", new IntentToolGroups());
        setField(h.sse, "readToolPath", path);
        return h;
    }

    @ParameterizedTest @EnumSource(Entry.class)
    void dispatchesShippedProfitOnceWithoutChangingTheSharedSalesBinding(Entry entry) throws Exception {
        var h = entry(entry);
        select(SHIPPED);
        var result = h.send(IntentExecuteRequest.builder().mode("READ").userInput("发货毛利多少").build());
        assertThat(result.getStatus()).isEqualTo("SUCCESS");
        verify(h.toolDispatch).executeWithTool(same(shipped), eq(F), any(),
                argThat(i -> CODE.equals(i.getIntentCode()) && SHIPPED.equals(i.getToolName())
                        && intent.getRequiredPermission().equals(i.getRequiredPermission())), eq(USER), eq(ROLE), any());
        assertThat(intent.getToolName()).isEqualTo(SALES);
        assertThat(h.recognitionCalls()).isZero();
    }

    @ParameterizedTest @NullSource @ValueSource(strings = "expired")
    @SuppressWarnings("unchecked")
    void uploadProofFailureStopsBeforeEitherSystemReport(String token) throws Exception {
        var h = entry(Entry.STREAM);
        var thresholds = mock(ThresholdResolverService.class);
        when(thresholds.getString(F, ThresholdKeys.AI_UPLOAD_ENTRY_ENABLED, "false")).thenReturn("true");
        var repo = mock(SmartBiPgExcelUploadRepository.class);
        var upload = new SmartBiPgExcelUpload();
        upload.setId(77L);
        upload.setFactoryId(F);
        upload.setUploadStatus(UploadStatus.COMPLETED);
        when(repo.findById(77L)).thenReturn(Optional.of(upload));
        ObjectProvider<SmartBiPgExcelUploadRepository> provider = mock(ObjectProvider.class);
        when(provider.getIfAvailable()).thenReturn(repo);
        var client = mock(PythonSmartBIClient.class);
        doThrow(new PythonSmartBIClient.UploadReselectionRequired()).when(client)
                .streamGeneralAnalysis(eq(F), eq(String.valueOf(USER)), eq(ROLE), any(), any());
        setField(h.sse, "uploadAnalysisEntry", new UploadAnalysisEntryService(thresholds, provider, client));
        h.recognizerAnswers(IntentMatchResult.builder().confidence(0.95).requiresConfirmation(false)
                .bestMatch(AIIntentConfig.builder().intentCode(UploadAnalysisEntryService.CODE).build()).build());
        var result = h.send(IntentExecuteRequest.builder().mode("READ").userInput("这张表的毛利")
                .contractVersion(1).sourceScope("current_upload").uploadId(77L).uploadSelectionToken(token).build());
        assertThat(result.getStatus()).isEqualTo("FAILED");
        assertThat(result.getMetadata()).containsEntry("reasonCode", "GOLD_UPLOAD_SELECTION_REQUIRED");
        verify(client).streamGeneralAnalysis(eq(F), eq(String.valueOf(USER)), eq(ROLE),
                argThat(call -> java.util.Objects.equals(token, call.uploadSelectionToken())), any());
        verifyNoInteractions(model);
        verify(h.toolDispatch, never()).executeWithTool(any(), any(), any(), any(), any(), any(), any());
    }
}
