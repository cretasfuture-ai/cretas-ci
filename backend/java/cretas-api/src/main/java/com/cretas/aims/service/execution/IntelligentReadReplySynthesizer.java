package com.cretas.aims.service.execution;

import com.cretas.aims.ai.client.RoutedLlmClient;
import com.cretas.aims.ai.grounding.FactoryNumberProvenance;
import com.cretas.aims.ai.tool.BlacklakeSourceAnswer;
import com.cretas.aims.ai.tool.ReadReplyNotices;
import com.cretas.aims.ai.tool.TimeRangeFilter;
import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.i18n.AiOutputLanguage;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.service.consent.LlmEgressGuard;
import com.cretas.aims.service.consent.LlmEgressRedactor;
import com.cretas.aims.service.processsecret.ProcessSecretLlmCostScope;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.util.Arrays;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * P2.3: Grounded natural-language reply synthesizer for normal READ Q&A responses.
 *
 * <p>Replaces rigid semicolon-delimited templates with concise, analyst-style Chinese answers
 * while keeping strict zero-hallucination guarantees:
 * <ul>
 *   <li>Default-OFF behind {@code cretas.ai.qa-smart-reply.enabled=false}, with optional
 *       factory canary allowlist {@code cretas.ai.qa-smart-reply.factory-ids}.</li>
 *   <li>Fail-closed on {@code priceMasked == false}, {@code WRITE} mode,
 *       {@link BlacklakeSourceAnswer#FAILED}, empty/short text, or egress redaction refusal.</li>
 *   <li>Every number in the synthesized reply must pass
 *       {@link FactoryNumberProvenance#enforceWithUnits}; otherwise the deterministic
 *       {@code formattedText} is kept verbatim.</li>
 *   <li>Preserves {@link ReadReplyNotices} prefixes and leaves {@link ArApReportProjection}
 *       notices to {@link IntentTurnSharedSteps}.</li>
 * </ul>
 */
@Slf4j
@Service
public class IntelligentReadReplySynthesizer {

    static final String PROVENANCE_SITE = "qa-smart-reply";
    private static final int MIN_BASELINE_CHARS = 25;
    private static final int MAX_BASELINE_INPUT_CHARS = 2000;

    private final RoutedLlmClient dashScopeClient;

    @Autowired(required = false)
    private LlmEgressGuard egressGuard = LlmEgressGuard.standalone();

    @Autowired(required = false)
    private FactoryNumberProvenance numberProvenance = new FactoryNumberProvenance();

    @Autowired(required = false)
    private ProcessSecretLlmCostScope llmCostScope = ProcessSecretLlmCostScope.standalone();

    @Value("${cretas.ai.qa-smart-reply.enabled:false}")
    private boolean enabled;

    @Value("${cretas.ai.qa-smart-reply.factory-ids:}")
    private String factoryIdsCsv;

    @Value("${cretas.ai.qa-smart-reply.max-chars:520}")
    private int maxChars = 520;

    @Autowired
    public IntelligentReadReplySynthesizer(RoutedLlmClient dashScopeClient) {
        this.dashScopeClient = dashScopeClient;
    }

    public boolean isEnabledFor(String factoryId) {
        if (!enabled || dashScopeClient == null) {
            return false;
        }
        String raw = factoryIdsCsv == null ? "" : factoryIdsCsv.trim();
        if (raw.isEmpty()) {
            return true;
        }
        if (factoryId == null || factoryId.isBlank()) {
            return false;
        }
        Set<String> allowed = Arrays.stream(raw.split(","))
                .map(String::trim)
                .filter(s -> !s.isEmpty())
                .collect(Collectors.toSet());
        return allowed.contains(factoryId.trim());
    }

    public void apply(IntentExecuteResponse response, String factoryId, String userInput, boolean priceMasked) {
        if (!priceMasked || response == null || !isEnabledFor(factoryId)) {
            return;
        }
        String status = response.getStatus();
        if (!"SUCCESS".equals(status) && !"COMPLETED".equals(status)) {
            return;
        }
        if ("WRITE".equalsIgnoreCase(response.getAiMode())) {
            return;
        }
        Object resultData = response.getResultData();
        if (resultData == null || isBlacklakeFailed(resultData)) {
            return;
        }
        String formatted = response.getFormattedText();
        if (formatted == null || formatted.isBlank()) {
            return;
        }

        // Preserve ReadReplyNotices prefix verbatim when rewriting only the body.
        var notices = ReadReplyNotices.texts(response.getMetadata());
        String prefix = notices.isEmpty() ? "" : String.join("\n", notices) + "\n";
        String baselineBody = !prefix.isEmpty() && formatted.startsWith(prefix)
                ? formatted.substring(prefix.length()).strip()
                : formatted.strip();
        if (baselineBody.length() < MIN_BASELINE_CHARS) {
            return;
        }
        String inputBody = baselineBody.length() > MAX_BASELINE_INPUT_CHARS
                ? baselineBody.substring(0, MAX_BASELINE_INPUT_CHARS)
                : baselineBody;

        LlmEgressRedactor.Result redacted;
        try {
            redacted = egressGuard.structured(PROVENANCE_SITE, factoryId,
                    Map.of("baselineReply", inputBody, "userQuestion", userInput == null ? "" : userInput));
        } catch (Exception e) {
            log.warn("IntelligentReadReplySynthesizer: redaction failed ({}), keeping template",
                    e.getClass().getSimpleName());
            return;
        }
        if (redacted.refused()) {
            log.info("IntelligentReadReplySynthesizer: redaction refused ({}), keeping template",
                    redacted.refusal());
            return;
        }

        String language = RequestLocaleContext.currentLanguage();
        String systemPrompt = AiOutputLanguage.prompt(
                buildSystemPrompt() + (llmCostScope == null ? "" : llmCostScope.harnessFor(factoryId)),
                language);
        String userPrompt = "请基于以下已核实的查询结果，直接自然地回答用户的问题。\n"
                + "数据载荷（已脱敏）：\n" + redacted.payload();

        String rawReply;
        try {
            rawReply = dashScopeClient.chatFast(systemPrompt, userPrompt);
        } catch (Exception e) {
            log.warn("IntelligentReadReplySynthesizer: LLM call failed ({}), keeping template",
                    e.getMessage());
            return;
        }
        if (rawReply == null || rawReply.isBlank()) {
            return;
        }
        String candidate = redacted.restore(rawReply.trim());
        if (AiOutputLanguage.foreign(language)
                && !AiOutputLanguage.valid(redacted.withoutRestoredNames(candidate), language)) {
            return;
        }
        if (candidate.length() > maxChars) {
            if (AiOutputLanguage.foreign(language)) {
                return;
            }
            candidate = candidate.substring(0, maxChars).strip() + "…";
        }

        var checked = numberProvenance.enforceWithUnits(
                PROVENANCE_SITE, candidate, language, () -> baselineBody, resultData, baselineBody);
        if (checked.decision() == FactoryNumberProvenance.Decision.FALLBACK_TEMPLATE
                || checked.text() == null || checked.text().isBlank()) {
            log.info("IntelligentReadReplySynthesizer: provenance fallback to deterministic template");
            return;
        }

        String finalReply = prefix + checked.text().strip();
        String oldMessage = response.getMessage();
        response.setFormattedText(finalReply);
        if (oldMessage == null || oldMessage.isBlank() || oldMessage.strip().equals(formatted.strip())
                || IntentTurnSharedSteps.GENERIC_SHORT_REPLIES.contains(oldMessage.trim())) {
            response.setMessage(finalReply);
        }
    }

    private static boolean isBlacklakeFailed(Object resultData) {
        Object inner = TimeRangeFilter.toolResultOf(resultData);
        return inner instanceof Map<?, ?> map && Boolean.TRUE.equals(map.get(BlacklakeSourceAnswer.FAILED));
    }

    private String buildSystemPrompt() {
        return "你是食品加工厂经营分析助手。请把系统查到的结构化结果整理为清晰、客观、便于快速浏览的中文答复：\n"
                + "1. 语气中性专业、克制平实：既不口语化/夸张渲染，也不堆砌晦涩术语，像一份简明的内部经营简报。\n"
                + "2. 结构易读（使用简洁 Markdown）：\n"
                + "   - 开头用 1-2 句直接给出核心结论，关键数字和状态用 **加粗** 突出；\n"
                + "   - 并列指标、异常项或建议达到 3 条及以上时，用 `- ` 列表逐条列出，每条一句，避免挤成一大段文字；\n"
                + "   - 不要使用 Markdown 表格、JSON 原文或 emoji。\n"
                + "3. 仅在数据确实存在异常或风险（如负库存、逾期、待开票滞后、缺料、未返回工单、数据缺口）时，给出 1-2 条务实可执行的核查建议；数据正常时不强行加建议。\n"
                + "4. 严禁编造或自行计算任何新数字（包括占比、百分比、差值或合计）：只能原样引用输入中已经出现的数字、金额、比例和单位。\n"
                + "5. 严禁把不同计量单位（如盒、袋、KG）相加。\n"
                + "6. 结尾单独一行保留数据来源及缺口/口径提示（如「数据来源：黑湖……」）。\n"
                + "7. 全文控制在 360 字以内；方括号脱敏占位符（如 [客户A] [保密产品A]）原样保留。";
    }
}
