package com.cretas.aims.service.execution;

import com.cretas.aims.ai.client.DashScopeClient;
import com.cretas.aims.ai.dto.ChatCompletionResponse;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.ToolRbacEnforcer;
import com.cretas.aims.ai.tool.ToolRegistry;
import com.cretas.aims.ai.tool.WriteGuardService;
import com.cretas.aims.ai.tool.impl.foodsafety.SupplierCanOrderCheckTool;
import com.cretas.aims.dto.ai.IntentExecuteRequest;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.entity.Supplier;
import com.cretas.aims.entity.config.AIIntentConfig;
import com.cretas.aims.repository.FactoryEntityDirectoryRepository;
import com.cretas.aims.repository.SupplierRepository;
import com.cretas.aims.repository.foodsafety.SupplierQualificationRepository;
import com.cretas.aims.service.ParameterExtractionLearningService;
import com.cretas.aims.service.calibration.CorrectionAgentService;
import com.cretas.aims.service.calibration.ExternalVerifierService;
import com.cretas.aims.service.calibration.SelfCorrectionService;
import com.cretas.aims.service.calibration.ToolCallRedundancyService;
import com.cretas.aims.service.calibration.ToolResultValidatorService;
import com.cretas.aims.service.entity.FactoryEntityResolver;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * B193 contract test: {@link SupplierCanOrderCheckTool} declares {@code x-llm-extract-any-of}
 * for {@code [supplierId, supplierName]} so {@link ToolDispatchService} extracts supplier names
 * even though schema {@code required} is empty.
 */
@DisplayName("SUPPLIER_CAN_ORDER_CHECK: x-llm-extract-any-of 触发供应商名抽参 (B193)")
class SupplierCanOrderCheckDispatchExtractionContractTest {

    private static final String FACTORY_ID = "F006";
    private static final String SAID = "检查一下恒丰牧业能不能下单";
    private static final String SUPPLIER_ID = "SUP-HF-1";
    private static final String SUPPLIER_NAME = "恒丰牧业";

    private final ObjectMapper mapper = new ObjectMapper();
    private DashScopeClient llm;
    private ToolDispatchService dispatch;
    private SupplierCanOrderCheckTool tool;

    @BeforeEach
    void setUp() {
        llm = mock(DashScopeClient.class);
        ToolRegistry registry = mock(ToolRegistry.class);
        when(registry.isToolEnabledForFactory(anyString(), anyString())).thenReturn(true);
        ToolCallRedundancyService redundancy = mock(ToolCallRedundancyService.class);
        when(redundancy.computeParametersHash(anyMap())).thenReturn("hash");
        dispatch = new ToolDispatchService(registry, mapper, llm, redundancy,
                mock(SelfCorrectionService.class), mock(CorrectionAgentService.class),
                mock(ExternalVerifierService.class), mock(ToolResultValidatorService.class),
                mock(ParameterExtractionLearningService.class));
        ReflectionTestUtils.setField(dispatch, "writeConversationAdmission",
                mock(WriteConversationAdmission.class));
        ToolRbacEnforcer rbac = mock(ToolRbacEnforcer.class);
        when(rbac.check(any(), anyMap())).thenReturn(ToolRbacEnforcer.Decision.allow());
        ReflectionTestUtils.setField(dispatch, "toolRbacEnforcer", rbac);
        ReflectionTestUtils.setField(dispatch, "writeGuardService", new WriteGuardService());

        tool = new SupplierCanOrderCheckTool();
        ReflectionTestUtils.setField(tool, "objectMapper", mapper);

        SupplierRepository suppliers = mock(SupplierRepository.class);
        SupplierQualificationRepository quals = mock(SupplierQualificationRepository.class);
        FactoryEntityDirectoryRepository directory = mock(FactoryEntityDirectoryRepository.class);
        when(directory.findSupplierRows(FACTORY_ID)).thenReturn(List.<Object[]>of(
                new Object[]{SUPPLIER_ID, SUPPLIER_NAME, null, "HF01", null, null, null, true}));
        when(suppliers.findByIdAndFactoryId(anyString(), anyString())).thenReturn(Optional.empty());
        Supplier supplier = new Supplier();
        supplier.setId(SUPPLIER_ID);
        supplier.setName(SUPPLIER_NAME);
        supplier.setFactoryId(FACTORY_ID);
        when(suppliers.findByIdAndFactoryId(SUPPLIER_ID, FACTORY_ID)).thenReturn(Optional.of(supplier));
        when(quals.findByFactoryIdAndSupplierIdAndStatusIn(anyString(), anyString(), any())).thenReturn(List.of());

        ReflectionTestUtils.setField(tool, "supplierRepository", suppliers);
        ReflectionTestUtils.setField(tool, "qualificationRepository", quals);
        ReflectionTestUtils.setField(tool, "entityResolver", new FactoryEntityResolver(directory,
                mock(com.cretas.aims.repository.intent.FlywheelMasterDataRepository.class)));
    }

    private IntentExecuteResponse run(Map<String, Object> context) throws Exception {
        AIIntentConfig intent = AIIntentConfig.builder()
                .intentCode("SUPPLIER_CAN_ORDER_CHECK")
                .intentCategory("QUERY")
                .intentName("供应商下单 gate 检查")
                .toolName(tool.getToolName())
                .build();
        return dispatch.executeWithTool(tool, FACTORY_ID,
                IntentExecuteRequest.builder().userInput(SAID).context(context).build(),
                intent, 1L, "factory_super_admin", null);
    }

    @Test
    @DisplayName("未带参数时仍叫抽参模型抽供应商名, 并解析命中恒丰牧业 (不反问哪个供应商)")
    void extractsSupplierNameWhenRequiredIsEmpty() throws Exception {
        ChatCompletionResponse resp = mock(ChatCompletionResponse.class);
        when(llm.chatWithTools(anyString(), anyString(), anyList())).thenReturn(resp);
        when(llm.hasToolCalls(resp)).thenReturn(true);
        when(llm.getFirstToolCall(resp)).thenReturn(
                ToolCall.of("c1", "extract_parameters", "{\"supplierName\":\"恒丰牧业\"}"));

        IntentExecuteResponse r = run(new HashMap<>());

        verify(llm).chatWithTools(anyString(), anyString(), anyList());
        assertThat(r.getStatus()).isEqualTo("SUCCESS");
        assertThat(String.valueOf(r.getMessage()))
                .contains(SUPPLIER_NAME)
                .doesNotContain("请问是哪个供应商");
    }

    @Test
    @DisplayName("对照: supplierName 已在上下文中时不重复调抽参模型")
    void skipsExtractionWhenSupplierNameAlreadyPresent() throws Exception {
        Map<String, Object> ctx = new HashMap<>();
        ctx.put("supplierName", SUPPLIER_NAME);

        IntentExecuteResponse r = run(ctx);

        verify(llm, never()).chatWithTools(anyString(), anyString(), anyList());
        assertThat(r.getStatus()).isEqualTo("SUCCESS");
        assertThat(String.valueOf(r.getMessage())).contains(SUPPLIER_NAME);
    }
}
