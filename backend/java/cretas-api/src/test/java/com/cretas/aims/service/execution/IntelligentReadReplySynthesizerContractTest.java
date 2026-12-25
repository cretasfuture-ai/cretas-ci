package com.cretas.aims.service.execution;

import com.cretas.aims.ai.client.RoutedLlmClient;
import com.cretas.aims.ai.tool.BlacklakeSourceAnswer;
import com.cretas.aims.ai.tool.ReadReplyNotices;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.service.consent.LlmEgressGuard;
import com.cretas.aims.service.consent.LlmEgressRedactor;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class IntelligentReadReplySynthesizerContractTest {

    private static final String BASELINE =
            "截至 2026-12-25：黑湖覆盖 20 个仓库共 373 条库存余额，正库存 235 条，负库存异常 35 条。来源：黑湖分仓库存快照。";

    private IntelligentReadReplySynthesizer synthesizer(RoutedLlmClient client, boolean enabled, String factories) {
        IntelligentReadReplySynthesizer s = new IntelligentReadReplySynthesizer(client);
        ReflectionTestUtils.setField(s, "enabled", enabled);
        ReflectionTestUtils.setField(s, "factoryIdsCsv", factories);
        return s;
    }

    private IntentExecuteResponse sampleResponse() {
        return IntentExecuteResponse.builder()
                .intentCode("REPORT_INVENTORY")
                .status("SUCCESS")
                .aiMode("READ")
                .formattedText(BASELINE)
                .message(BASELINE)
                .resultData(Map.of("warehouseCount", 20, "totalRows", 373, "negativeRows", 35))
                .build();
    }

    @Test
    void defaultOffDoesNotCallLlm() {
        RoutedLlmClient llm = mock(RoutedLlmClient.class);
        IntentExecuteResponse resp = sampleResponse();

        synthesizer(llm, false, "").apply(resp, "LIUSHANMEN", "库存有异常吗", true);

        assertThat(resp.getFormattedText()).isEqualTo(BASELINE);
        verifyNoInteractions(llm);
    }

    @Test
    void factoryAllowlistIsolatesCanary() {
        RoutedLlmClient llm = mock(RoutedLlmClient.class);
        IntentExecuteResponse resp = sampleResponse();

        synthesizer(llm, true, "LIUSHANMEN,LSMDEMO").apply(resp, "F006", "库存有异常吗", true);

        assertThat(resp.getFormattedText()).isEqualTo(BASELINE);
        verifyNoInteractions(llm);
    }

    @Test
    void groundedReplyReplacesRigidTemplate() {
        RoutedLlmClient llm = mock(RoutedLlmClient.class);
        String smart = "当前黑湖 20 个仓库共 373 条库存余额，其中正库存 235 条，但有 35 条负库存异常，建议优先排查出入库过账顺序。来源：黑湖分仓库存快照。";
        when(llm.chatFast(anyString(), anyString())).thenReturn(smart);
        IntentExecuteResponse resp = sampleResponse();

        synthesizer(llm, true, "LIUSHANMEN").apply(resp, "LIUSHANMEN", "库存有异常吗", true);

        assertThat(resp.getFormattedText()).isEqualTo(smart);
        assertThat(resp.getMessage()).isEqualTo(smart);
        verify(llm).chatFast(anyString(), anyString());
    }

    @Test
    void hallucinatedNumberFallsBackToBaseline() {
        RoutedLlmClient llm = mock(RoutedLlmClient.class);
        when(llm.chatFast(anyString(), anyString()))
                .thenReturn("当前库存有 99 条负库存异常，同比上涨 48%。来源：黑湖分仓库存快照。");
        IntentExecuteResponse resp = sampleResponse();

        synthesizer(llm, true, "LIUSHANMEN").apply(resp, "LIUSHANMEN", "库存有异常吗", true);

        assertThat(resp.getFormattedText()).isEqualTo(BASELINE);
    }

    @Test
    void unmaskedOrWriteOrFailedBlacklakeNeverCallsLlm() {
        RoutedLlmClient llm = mock(RoutedLlmClient.class);
        IntelligentReadReplySynthesizer s = synthesizer(llm, true, "");

        IntentExecuteResponse unmasked = sampleResponse();
        s.apply(unmasked, "LIUSHANMEN", "查库存", false);

        IntentExecuteResponse writeResp = sampleResponse();
        writeResp.setAiMode("WRITE");
        s.apply(writeResp, "LIUSHANMEN", "改库存", true);

        IntentExecuteResponse failedBl = sampleResponse();
        failedBl.setResultData(Map.of(BlacklakeSourceAnswer.FAILED, true, BlacklakeSourceAnswer.KEY, BASELINE));
        s.apply(failedBl, "LIUSHANMEN", "查库存", true);

        verify(llm, never()).chatFast(anyString(), anyString());
    }

    @Test
    void privacyRefusedEgressKeepsBaseline() {
        RoutedLlmClient llm = mock(RoutedLlmClient.class);
        LlmEgressGuard guard = mock(LlmEgressGuard.class);
        LlmEgressRedactor.Result refused = mock(LlmEgressRedactor.Result.class);
        when(refused.refused()).thenReturn(true);
        when(refused.refusal()).thenReturn("UNKNOWN_FACTORY");
        when(guard.structured(anyString(), anyString(), any())).thenReturn(refused);
        IntelligentReadReplySynthesizer s = synthesizer(llm, true, "");
        ReflectionTestUtils.setField(s, "egressGuard", guard);
        IntentExecuteResponse resp = sampleResponse();

        s.apply(resp, "LIUSHANMEN", "查库存", true);

        assertThat(resp.getFormattedText()).isEqualTo(BASELINE);
        verifyNoInteractions(llm);
    }

    @Test
    void preservesReadReplyNoticesPrefix() {
        RoutedLlmClient llm = mock(RoutedLlmClient.class);
        String smart = "当前黑湖 20 个仓库共 373 条库存余额，有 35 条负库存异常。来源：黑湖分仓库存快照。";
        when(llm.chatFast(anyString(), anyString())).thenReturn(smart);
        String notice = "（默认统计截至今日）";
        IntentExecuteResponse resp = IntentExecuteResponse.builder()
                .intentCode("REPORT_INVENTORY")
                .status("SUCCESS")
                .aiMode("READ")
                .formattedText(notice + "\n" + BASELINE)
                .message(notice + "\n" + BASELINE)
                .metadata(Map.of(ReadReplyNotices.METADATA_KEY, List.of(Map.of("code", ReadReplyNotices.DEFAULT_TIME_RANGE, "text", notice))))
                .resultData(Map.of("warehouseCount", 20, "totalRows", 373, "negativeRows", 35))
                .build();

        synthesizer(llm, true, "LIUSHANMEN").apply(resp, "LIUSHANMEN", "查库存", true);

        assertThat(resp.getFormattedText()).startsWith(notice + "\n").endsWith(smart);
    }
}
