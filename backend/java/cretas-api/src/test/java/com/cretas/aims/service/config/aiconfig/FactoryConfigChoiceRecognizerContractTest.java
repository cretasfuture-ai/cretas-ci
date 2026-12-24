package com.cretas.aims.service.config.aiconfig;

import com.cretas.aims.dto.finance.report.ShippedRevenueBasis;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class FactoryConfigChoiceRecognizerContractTest {
    @Test
    void acceptsTheTwoExplicitShippedRevenueBases() {
        var gross = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.SHIPPED_REVENUE_BASIS, ShippedRevenueBasis.GROSS));
        var net = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.SHIPPED_REVENUE_BASIS, "NET"));

        assertThat(gross.selected()).isTrue();
        assertThat(gross.value()).isEqualTo("GROSS");
        assertThat(net.selected()).isTrue();
        assertThat(net.value()).isEqualTo("NET");
    }

    @Test
    void acceptsTimeoutAsBooleanAndConvertsToTheExistingIntegerContract() {
        var on = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.PROCESS_TIME_LIMIT_BLOCK, true));
        var off = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.PROCESS_TIME_LIMIT_BLOCK, false));

        assertThat(on.value()).isEqualTo("1");
        assertThat(off.value()).isEqualTo("0");
    }

    @Test
    void acceptsOnlyTheTwoAiAskPolicies() {
        var conservative = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.AI_INTENT_ASK_POLICY,
                FactoryConfigChoiceRecognizer.AiAskPolicy.CONSERVATIVE));
        var aggressive = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.AI_INTENT_ASK_POLICY, "AGGRESSIVE"));

        assertThat(conservative.value()).isEqualTo("CONSERVATIVE");
        assertThat(aggressive.value()).isEqualTo("AGGRESSIVE");
    }

    @Test
    void unknownAndNaturalLanguageValuesStopAtClarification() {
        var unknown = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.SHIPPED_REVENUE_BASIS, "net"));
        var prose = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                FactoryConfigChoiceRecognizer.AI_INTENT_ASK_POLICY, "少问一点"));
        var unsupported = FactoryConfigChoiceRecognizer.recognize(new FactoryConfigChoiceRecognizer.TypedOutput(
                "globalTaxRate", "1"));

        assertThat(unknown.status()).isEqualTo(FactoryConfigChoiceRecognizer.Status.CLARIFY);
        assertThat(prose.status()).isEqualTo(FactoryConfigChoiceRecognizer.Status.CLARIFY);
        assertThat(unsupported.status()).isEqualTo(FactoryConfigChoiceRecognizer.Status.CLARIFY);
    }

    @Test
    void publishedChoicesAreExactAndImmutable() {
        assertThat(FactoryConfigChoiceRecognizer.allowedValues(
                FactoryConfigChoiceRecognizer.SHIPPED_REVENUE_BASIS))
                .containsExactly("GROSS", "NET");
        assertThat(FactoryConfigChoiceRecognizer.allowedValues(
                FactoryConfigChoiceRecognizer.PROCESS_TIME_LIMIT_BLOCK))
                .containsExactly("0", "1");
        assertThat(FactoryConfigChoiceRecognizer.allowedValues("missing")).isEqualTo(List.of());
    }
}
