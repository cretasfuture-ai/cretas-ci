package com.cretas.aims.service.execution;

import com.cretas.aims.ai.grounding.ChatBusinessFactGuard;
import com.cretas.aims.service.execution.ChatNoFabricatedNumbersEntryContractTest.Entry;
import com.cretas.aims.service.execution.ChatNoFabricatedNumbersEntryContractTest.Harness;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.junit.jupiter.params.provider.ValueSource;

import static org.assertj.core.api.Assertions.assertThat;

class ConsultationNumberEvidenceContractTest {
    @ParameterizedTest
    @EnumSource(Entry.class)
    void formattedFiguresNeverReachTheClient(Entry entry) throws Exception {
        Harness h = new Harness(entry);
        String input = "怎么降低成本？";
        h.recognizerAnswers(PythonDecisionResponses.read("advice", input));
        String advice = "可以先复核采购批量和包装流程。";
        h.chatReplies(advice + "贵厂本月直接材料 ３５ 万。贵厂直接材料约占 65\u00a0%。");

        var shown = h.send(input);

        assertThat(h.chatCalls()).isOne();
        assertThat(shown.getFormattedText()).contains(advice, ChatBusinessFactGuard.ADVICE_DATA_NOTICE)
                .doesNotContain("３５", "65");
        assertThat(shown.getMessage()).isEqualTo(shown.getFormattedText());
        assertThat(String.join("", h.sentTokens())).doesNotContain("３５", "65");
        assertThat(h.guard.count(h.chatSite(), ChatBusinessFactGuard.Decision.BLOCKED)).isOne();
    }

    @ParameterizedTest
    @ValueSource(strings = {"贵厂本月直接材料 35 万。", "贵厂直接材料约占 65%。", "贵厂成本为 35 万元。"})
    void unrelatedUserFiguresAreNotEvidence(String reply) {
        var guard = new ChatBusinessFactGuard();
        assertThat(guard.check("advice", "库存35万件，湿度65%，怎么降低成本？", reply, true).decision())
                .isEqualTo(ChatBusinessFactGuard.Decision.BLOCKED);
        assertThat(guard.check("advice", "直接材料35万元，直接材料占比65%，怎么降低成本？",
                "直接材料35万，直接材料占比65%。", true).decision())
                .isEqualTo(ChatBusinessFactGuard.Decision.PASS);
    }
}
