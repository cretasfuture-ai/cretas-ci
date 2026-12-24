package com.cretas.aims.service.config.aiconfig;

import com.cretas.aims.dto.finance.report.ShippedRevenueBasis;

import java.util.List;
import java.util.Map;

/**
 * Resolves the small, explicitly published set of AI configuration choices.
 *
 * <p>The input to this class is already a typed model decision.  It deliberately
 * does not inspect user prose or provide keyword/regex fallbacks: an absent,
 * ambiguous, or unsupported model value remains a clarification.</p>
 */
public final class FactoryConfigChoiceRecognizer {
    /** Contracts exposed by FactoryConfigAssistantPreview / FactoryPolicyConfigService. */
    public static final String SHIPPED_REVENUE_BASIS = "shipped-revenue-basis";
    public static final String PROCESS_TIME_LIMIT_BLOCK = "time-limit-block";
    public static final String AI_INTENT_ASK_POLICY = "ask-policy";

    public enum AiAskPolicy {
        CONSERVATIVE,
        AGGRESSIVE
    }

    public enum Status {
        SELECTED,
        CLARIFY
    }

    /** Model output after the existing decision layer has parsed its typed fields. */
    public record TypedOutput(String configuration, Object value) {
    }

    public record Recognition(Status status, String configuration, String value, String message) {
        public boolean selected() {
            return status == Status.SELECTED;
        }
    }

    private static final Map<String, List<String>> ALLOWED = Map.of(
            SHIPPED_REVENUE_BASIS, List.of(ShippedRevenueBasis.GROSS.name(), ShippedRevenueBasis.NET.name()),
            PROCESS_TIME_LIMIT_BLOCK, List.of("0", "1"),
            AI_INTENT_ASK_POLICY, List.of(AiAskPolicy.CONSERVATIVE.name(), AiAskPolicy.AGGRESSIVE.name())
    );

    private FactoryConfigChoiceRecognizer() {
    }

    /** Returns the exact values that may be shown as clarification choices. */
    public static List<String> allowedValues(String configuration) {
        return ALLOWED.getOrDefault(configuration, List.of());
    }

    /** Convenience entry point for the existing action/policyValue gateway fields. */
    public static Recognition recognize(String configuration, Object typedValue) {
        return recognize(new TypedOutput(configuration, typedValue));
    }

    /**
     * Converts only the typed values supported by the configuration contract.
     * Strings are accepted only as the exact serialized enum value emitted by
     * the trusted model adapter; human wording is never interpreted here.
     */
    public static Recognition recognize(TypedOutput output) {
        if (output == null || output.configuration() == null || output.configuration().isBlank()) {
            return clarify(null, "请选择一个已开放的工厂配置");
        }
        String configuration = output.configuration();
        if (!ALLOWED.containsKey(configuration)) {
            return clarify(configuration, "该配置尚未开放，无法选择");
        }

        String value = exactValue(configuration, output.value());
        if (value == null) {
            return clarify(configuration, "请在已列出的配置选项中明确选择");
        }
        return new Recognition(Status.SELECTED, configuration, value, null);
    }

    private static String exactValue(String configuration, Object value) {
        if (value == null) {
            return null;
        }
        if (SHIPPED_REVENUE_BASIS.equals(configuration)) {
            if (value instanceof ShippedRevenueBasis basis) {
                return basis.name();
            }
            return exactString(value, allowedValues(configuration));
        }
        if (PROCESS_TIME_LIMIT_BLOCK.equals(configuration)) {
            if (value instanceof Boolean enabled) {
                return enabled ? "1" : "0";
            }
            return null;
        }
        if (AI_INTENT_ASK_POLICY.equals(configuration)) {
            if (value instanceof AiAskPolicy policy) {
                return policy.name();
            }
            return exactString(value, allowedValues(configuration));
        }
        return null;
    }

    private static String exactString(Object value, List<String> allowed) {
        if (!(value instanceof String candidate)) {
            return null;
        }
        return allowed.contains(candidate) ? candidate : null;
    }

    private static Recognition clarify(String configuration, String message) {
        return new Recognition(Status.CLARIFY, configuration, null, message);
    }
}
