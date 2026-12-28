package com.cretas.aims.service.execution;

import com.cretas.aims.ai.client.DashScopeClient;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.ai.tool.ToolRbacEnforcer;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.ai.tool.ToolRegistry;
import com.cretas.aims.ai.tool.WriteGuardService;
import com.cretas.aims.ai.tool.gateway.ConfirmationProof;
import com.cretas.aims.ai.tool.impl.finance.InvoiceApproveTool;
import com.cretas.aims.ai.tool.impl.finance.PaymentRecordTool;
import com.cretas.aims.config.DashScopeConfig;
import com.cretas.aims.config.IntentKnowledgeBase;
import com.cretas.aims.controller.finance.PaymentWritePermission;
import com.cretas.aims.dto.ai.IntentExecuteRequest;
import com.cretas.aims.entity.config.AIIntentConfig;
import com.cretas.aims.entity.enums.InvoiceStatus;
import com.cretas.aims.entity.enums.SalesOrderStatus;
import com.cretas.aims.entity.finance.InvoiceRecord;
import com.cretas.aims.entity.intent.IntentPreviewToken;
import com.cretas.aims.entity.intent.IntentPreviewToken.TokenStatus;
import com.cretas.aims.entity.inventory.SalesOrder;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.AIAnalysisResultRepository;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.repository.PaymentRecordRepository;
import com.cretas.aims.repository.finance.ArApTransactionRepository;
import com.cretas.aims.repository.inventory.SalesOrderRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.service.AIIntentService;
import com.cretas.aims.service.AgentOrchestrator;
import com.cretas.aims.service.AgenticRAGRouterService;
import com.cretas.aims.service.AnalysisRouterService;
import com.cretas.aims.service.ComplexityRouter;
import com.cretas.aims.service.ConversationMemoryService;
import com.cretas.aims.service.ConversationService;
import com.cretas.aims.service.IntentSemanticsParser;
import com.cretas.aims.service.ParameterExtractionLearningService;
import com.cretas.aims.service.QueryPreprocessorService;
import com.cretas.aims.service.ResultValidatorService;
import com.cretas.aims.service.RuleEngineService;
import com.cretas.aims.service.SemanticCacheService;
import com.cretas.aims.service.calibration.CorrectionAgentService;
import com.cretas.aims.service.calibration.ExternalVerifierService;
import com.cretas.aims.service.calibration.SelfCorrectionService;
import com.cretas.aims.service.calibration.ToolCallRedundancyService;
import com.cretas.aims.service.calibration.ToolResultValidatorService;
import com.cretas.aims.service.finance.ArApService;
import com.cretas.aims.service.finance.InvoiceService;
import com.cretas.aims.service.finance.PaymentRecordService;
import com.cretas.aims.service.finance.impl.PaymentRecordServiceImpl;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * Contract tests covering remaining B788 items (L1/L2/L5) and B844 preview-card metadata.
 */
class FinancePreviewConfirmAndMetadataContractTest {

    private static final String FACTORY = "F006";
    private static final long ACTOR_ID = 42L;
    private static final String ROLE = "finance_manager";
    private final ObjectMapper mapper = new ObjectMapper();
    private PaymentRecordService paymentService;
    private InvoiceService invoiceService;
    private SalesOrderRepository orderRepo;
    private PaymentRecordTool paymentTool;
    private InvoiceApproveTool invoiceTool;
    private ToolRegistry toolRegistry;
    private final Map<String, IntentPreviewToken> tokens = new HashMap<>();
    private final ToolRbacGuard intentRbac = mock(ToolRbacGuard.class);
    private AIIntentService aiIntentService;
    private ToolDispatchService dispatch;
    private IntentExecutionOrchestrator orchestrator;

    @BeforeEach
    void setUp() {
        paymentService = mock(PaymentRecordService.class);
        invoiceService = mock(InvoiceService.class);
        orderRepo = mock(SalesOrderRepository.class);

        paymentTool = new PaymentRecordTool();
        ReflectionTestUtils.setField(paymentTool, "paymentRecordService", paymentService);
        ReflectionTestUtils.setField(paymentTool, "objectMapper", mapper);

        invoiceTool = new InvoiceApproveTool();
        ReflectionTestUtils.setField(invoiceTool, "invoiceService", invoiceService);
        ReflectionTestUtils.setField(invoiceTool, "salesOrderRepository", orderRepo);
        ReflectionTestUtils.setField(invoiceTool, "objectMapper", mapper);

        toolRegistry = mock(ToolRegistry.class);
        when(toolRegistry.isToolEnabledForFactory(anyString(), anyString())).thenReturn(true);
        when(toolRegistry.getExecutor("finance_payment_record")).thenReturn(Optional.of(paymentTool));
        when(toolRegistry.getExecutor("finance_invoice_approve")).thenReturn(Optional.of(invoiceTool));

        dispatch = new ToolDispatchService(
                toolRegistry,
                mapper,
                mock(DashScopeClient.class),
                mock(ToolCallRedundancyService.class),
                mock(SelfCorrectionService.class),
                mock(CorrectionAgentService.class),
                mock(ExternalVerifierService.class),
                mock(ToolResultValidatorService.class),
                mock(ParameterExtractionLearningService.class));
        var tokenService = MaterialPreviewDispatchContractTest.tokenService(mapper, tokens);
        ReflectionTestUtils.setField(dispatch, "previewTokenService", tokenService);
        ReflectionTestUtils.setField(dispatch, "writeGuardService", new WriteGuardService());
        ReflectionTestUtils.setField(dispatch, "writeConversationAdmission", mock(WriteConversationAdmission.class));
        ReflectionTestUtils.setField(dispatch, "paymentWritePermission", mock(PaymentWritePermission.class));
        ToolRbacGuard rbacGuard = mock(ToolRbacGuard.class);
        when(rbacGuard.hasAnyPermission(any(), any(String[].class))).thenReturn(true);
        ToolRbacEnforcer enforcer = new ToolRbacEnforcer();
        ReflectionTestUtils.setField(enforcer, "rbacGuard", rbacGuard);
        ReflectionTestUtils.setField(dispatch, "toolRbacEnforcer", enforcer);

        aiIntentService = mock(AIIntentService.class);
        orchestrator = new IntentExecutionOrchestrator(
                aiIntentService,
                mock(IntentSemanticsParser.class),
                mock(SemanticCacheService.class),
                mock(RuleEngineService.class),
                mock(ConversationService.class),
                mock(ConversationMemoryService.class),
                mapper,
                mock(DashScopeClient.class),
                mock(DashScopeConfig.class),
                mock(IntentKnowledgeBase.class),
                mock(AIAnalysisResultRepository.class),
                toolRegistry,
                mock(AnalysisRouterService.class),
                mock(ComplexityRouter.class),
                mock(AgentOrchestrator.class),
                mock(AgenticRAGRouterService.class),
                mock(ResultValidatorService.class),
                dispatch,
                mock(DynamicToolSelectionService.class),
                mock(QueryPreprocessorService.class));
        ReflectionTestUtils.setField(orchestrator, "previewTokenService", tokenService);
        ReflectionTestUtils.setField(orchestrator, "writeGuardService", new WriteGuardService());
        var gate = new IntentPermissionGate();
        ReflectionTestUtils.setField(gate, "rbacGuard", intentRbac);
        ReflectionTestUtils.setField(orchestrator, "intentPermissionGate", gate);
        FactoryAnalysisTestMetadata.bindNamedFactories(orchestrator);
    }

    private SalesOrder validOrder(BigDecimal paid) {
        SalesOrder order = new SalesOrder();
        order.setId("SO-1");
        order.setFactoryId(FACTORY);
        order.setOrderNumber("SO-788");
        order.setCustomerId("C1");
        order.setStatus(SalesOrderStatus.FINANCE_APPROVED);
        order.setTotalAmount(new BigDecimal("100.00"));
        order.setPaidAmount(paid);
        return order;
    }

    private InvoiceRecord pendingInvoice(InvoiceStatus status) {
        InvoiceRecord record = new InvoiceRecord();
        record.setId("INV-1");
        record.setFactoryId(FACTORY);
        record.setInvoiceNumber("INV-788");
        record.setSalesOrderId("SO-1");
        record.setCustomerName("测试客户");
        record.setAmount(BigDecimal.TEN);
        record.setTotalAmount(BigDecimal.TEN);
        record.setStatus(status);
        return record;
    }

    private JsonNode directPreview(AbstractBusinessTool tool, Map<String, Object> params) throws Exception {
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, ACTOR_ID, FACTORY, ROLE);
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            var result = mapper.readTree(tool.preview(
                    ToolCall.of("p", tool.getToolName(), mapper.writeValueAsString(params)),
                    Map.of("factoryId", FACTORY, "userId", ACTOR_ID, "userRole", ROLE)));
            assertThat(result.path("success").asBoolean()).isTrue();
            return result.required("data");
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void l1NoPaymentSpecialCaseInToolRbacEnforcer() {
        var map = (Map<String, Set<String>>) ReflectionTestUtils.getField(
                ToolRbacEnforcer.class, "TOOL_PERMISSION_MAP");
        assertThat(map).doesNotContainKey("finance_payment_record");
        var enforcer = new ToolRbacEnforcer();
        assertThat(enforcer.resolveRequiredPermissions(paymentTool))
                .containsExactlyInAnyOrderElementsOf(PaymentWritePermission.REGISTER);
    }

    @Test
    void l5SuccessfulPreviewIgnoresForgedUserIdAndFactoryId() throws Exception {
        when(paymentService.previewPayment(FACTORY, "SO-1", new BigDecimal("20")))
                .thenReturn(validOrder(new BigDecimal("30.00")));
        JsonNode paymentNode = directPreview(paymentTool, Map.of(
                "salesOrderId", "SO-1", "amount", 20, "factoryId", "OTHER", "userId", 999L));
        assertThat(paymentNode.path("newValues").path("recordedBy").asLong()).isEqualTo(ACTOR_ID);

        when(invoiceService.getInvoice(FACTORY, "INV-1")).thenReturn(pendingInvoice(InvoiceStatus.REQUESTED));
        when(orderRepo.findByIdAndFactoryId("SO-1", FACTORY)).thenReturn(Optional.of(validOrder(new BigDecimal("30.00"))));
        JsonNode invoiceNode = directPreview(invoiceTool, Map.of(
                "invoiceId", "INV-1", "factoryId", "OTHER", "userId", 999L));
        assertThat(invoiceNode.path("newValues").path("reviewedBy").asLong()).isEqualTo(ACTOR_ID);
    }

    @Test
    void l5PaymentPreviewRefusesOrderOutsideInvoiceableStatuses() {
        ArApTransactionRepository ledger = mock(ArApTransactionRepository.class);
        PaymentRecordRepository paymentRepo = mock(PaymentRecordRepository.class);
        PaymentRecordServiceImpl realService = new PaymentRecordServiceImpl(
                ledger, paymentRepo, orderRepo, mock(CustomerRepository.class),
                mock(ArApService.class), mock(ApplicationEventPublisher.class), mock(EntityManager.class));

        for (SalesOrderStatus disallowed : List.of(SalesOrderStatus.DRAFT, SalesOrderStatus.CANCELLED)) {
            SalesOrder order = validOrder(BigDecimal.ZERO);
            order.setStatus(disallowed);
            when(orderRepo.findByIdAndFactoryId("SO-BAD", FACTORY)).thenReturn(Optional.of(order));

            assertThatThrownBy(() -> realService.previewPayment(FACTORY, "SO-BAD", BigDecimal.TEN))
                    .isInstanceOfSatisfying(BusinessException.class, e -> {
                        assertThat(e.getCode()).isEqualTo(409);
                        assertThat(e.getMessage()).contains(disallowed.name());
                    });
        }
        verify(paymentRepo, never()).save(any());
    }

    private ConfirmationProof preview(ToolExecutor tool, String code, Map<String, Object> params) {
        var intent = AIIntentConfig.builder().intentCode(code).intentName(code)
                .intentCategory("DATA_OPERATION").toolName(tool.getToolName()).isActive(true)
                .requiredPermission(tool == paymentTool ? "finance:read_write,sales:read_write" : null).build();
        when(aiIntentService.getIntentByCode(FACTORY, code)).thenReturn(Optional.of(intent));
        when(aiIntentService.hasPermission(code, ROLE)).thenReturn(true);
        var request = IntentExecuteRequest.builder().intentCode(code).previewOnly(true)
                .userInput(code).context(new HashMap<>(params)).build();
        var response = dispatch.executeWithTool(tool, FACTORY, request, intent, ACTOR_ID, ROLE, null);
        assertThat(response.getStatus()).as(response.getMessage()).isEqualTo("PREVIEW");
        var action = response.getConfirmableAction();
        assertThat(action.getActionType()).isEqualTo("WRITE");
        assertThat(action.getRiskLevel()).isEqualTo("HIGH");
        assertThat(action.getImpactSummary()).contains("将写入");
        return new ConfirmationProof(action.getConfirmToken(), action.getCommandDigest(), action.getExpiresAt());
    }

    @Test
    void paymentConfirmRechecksIntentPermission() {
        when(paymentService.previewPayment(FACTORY, "SO-1", new BigDecimal("20")))
                .thenReturn(validOrder(BigDecimal.ZERO));
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, ACTOR_ID, FACTORY, ROLE);
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            var proof = preview(paymentTool, "FINANCE_PAYMENT_RECORD", Map.of("salesOrderId", "SO-1", "amount", 20));
            var result = orchestrator.confirm(FACTORY, proof, ACTOR_ID, ROLE);
            assertThat(result.getStatus()).as(result.getMessage()).isEqualTo("NO_PERMISSION");
            verify(intentRbac).hasAnyPermission(Map.of("userId", ACTOR_ID), "finance:read_write", "sales:read_write");
        }
        verify(paymentService, never()).recordPayment(any(), any(), any(), any(), any(), any(), any(), any(), any());
    }

    @Test
    void paymentConfirmRechecksPaidAmount() {
        when(intentRbac.hasAnyPermission(any(), any(String[].class))).thenReturn(true);
        when(paymentService.previewPayment(FACTORY, "SO-1", new BigDecimal("20")))
                .thenReturn(validOrder(new BigDecimal("30.00")), validOrder(new BigDecimal("50.00")));
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, ACTOR_ID, FACTORY, ROLE);
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            var proof = preview(paymentTool, "FINANCE_PAYMENT_RECORD", Map.of("salesOrderId", "SO-1", "amount", 20));
            var result = orchestrator.confirm(FACTORY, proof, ACTOR_ID, ROLE);
            assertThat(result.getStatus()).as(result.getMessage()).isEqualTo(IntentExecutionOrchestrator.PREVIEW_STALE);
            assertThat(result.getMessage()).contains("paidAmount");
            assertThat(tokens.get(proof.proofToken()).getStatus()).isEqualTo(TokenStatus.FAILED);
        }
        verify(paymentService, never()).recordPayment(any(), any(), any(), any(), any(), any(), any(), any(), any());
    }

    @Test
    void invoiceStatusDriftRefusesConfirm() {
        when(invoiceService.getInvoice(FACTORY, "INV-1"))
                .thenReturn(pendingInvoice(InvoiceStatus.REQUESTED), pendingInvoice(InvoiceStatus.APPROVED));
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, ACTOR_ID, FACTORY, ROLE);
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            var proof = preview(invoiceTool, "FINANCE_INVOICE_APPROVE", Map.of("invoiceId", "INV-1"));
            var result = orchestrator.confirm(FACTORY, proof, ACTOR_ID, ROLE);
            assertThat(result.getStatus()).as(result.getMessage()).isEqualTo(IntentExecutionOrchestrator.PREVIEW_STALE);
        }
        verify(invoiceService, never()).approveInvoice(any(), any(), any(), any());
    }

    @Test
    void invoiceConfirmConsumesTokenOnceAsAuthenticatedActor() {
        when(invoiceService.getInvoice(FACTORY, "INV-1")).thenReturn(pendingInvoice(InvoiceStatus.REQUESTED));
        when(invoiceService.approveInvoice(eq(FACTORY), eq("INV-1"), eq(ACTOR_ID), any()))
                .thenReturn(pendingInvoice(InvoiceStatus.APPROVED));
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, ACTOR_ID, FACTORY, ROLE);
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            var proof = preview(invoiceTool, "FINANCE_INVOICE_APPROVE",
                    Map.of("invoiceId", "INV-1", "userId", 999L, "factoryId", "OTHER"));
            var result = orchestrator.confirm(FACTORY, proof, ACTOR_ID, ROLE);
            assertThat(result.getStatus()).as(result.getMessage()).isEqualTo("SUCCESS");
            assertThat(tokens.get(proof.proofToken()).getStatus()).isEqualTo(TokenStatus.CONFIRMED);
            assertThat(orchestrator.confirm(FACTORY, proof, ACTOR_ID, ROLE).getStatus())
                    .isEqualTo(IntentExecutionOrchestrator.ALREADY_EXECUTED);
        }
        verify(invoiceService).approveInvoice(eq(FACTORY), eq("INV-1"), eq(ACTOR_ID), any());
    }
}
