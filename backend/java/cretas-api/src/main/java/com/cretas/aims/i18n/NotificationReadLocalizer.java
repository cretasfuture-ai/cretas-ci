package com.cretas.aims.i18n;

import com.cretas.aims.entity.Notification;
import org.springframework.beans.BeanUtils;

import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * B078: Read-time localization for {@code GET /api/mobile/{factoryId}/notifications} (and single/recent reads).
 *
 * <p>Historical rows and broadcasts written in the default {@code zh-CN} locale remain stored in Chinese.
 * When a caller requests {@code en-US} or {@code it-IT} via {@code Accept-Language} (bound by
 * {@link RequestLocaleInterceptor}), this helper translates known {@code notification_zh-CN.properties}
 * system templates into the requested locale without mutating the JPA entity or bypassing
 * {@code NotificationAmountMask} (which always runs before this helper).
 *
 * <p>Under {@code zh-CN} (the default), the input list is returned completely unchanged.
 */
public final class NotificationReadLocalizer {

    private static final String BUNDLE = NotificationText.BUNDLE;
    private static final String ZH = SupportedLocale.DEFAULT;
    private static final String HIDDEN_ZH = "按权限不显示";
    private static final Pattern PLACEHOLDER = Pattern.compile("\\{(\\d+)}");

    private static final CompiledPattern ROLE_FALLBACK = compile(template("common.roleFallback"), false);
    private static final CompiledPattern AR_POSTING_AMOUNT = compile(template("arPosting.failed.amount"), false);
    private static final CompiledPattern COST_UNKNOWN_ITEMS = compile(template("costDeviation.unknownItems"), false);
    private static final CompiledPattern RETURN_DIFF_LINE = compile(template("return.priceDiff.line"), false);
    private static final Pattern NAMED_PLACEHOLDER = Pattern.compile("\\{([a-zA-Z0-9_]+)}");
    private static final List<WordEntry> WORKFLOW_BOM_MESSAGES = buildWorkflowBomMessages();
    private static final List<NamedPatternEntry> WORKFLOW_BOM_PATTERNS = buildWorkflowBomPatterns();
    private static final List<AlertBodyEntry> ALERT_BODY_PATTERNS = buildAlertBodyPatterns();
    private static final List<WordEntry> SCHEDULE_CREATED_LINES = List.of(
            new WordEntry("schedule.created.planName", template("schedule.created.planName")),
            new WordEntry("schedule.created.productName", template("schedule.created.productName")),
            new WordEntry("schedule.created.quantity", template("schedule.created.quantity")),
            new WordEntry("schedule.created.deadline", template("schedule.created.deadline")),
            new WordEntry("schedule.created.probability", template("schedule.created.probability"))
    );

    private static final Map<String, String> WORD_ZH_TO_KEY = buildWordMap();
    private static final Map<String, String> UNIT_ZH_TO_KEY = buildUnitMap();
    private static final List<PairEntry> PAIRS = buildPairs();
    private NotificationReadLocalizer() {
    }

    public static List<Notification> localize(List<Notification> rows) {
        if (rows == null || rows.isEmpty()) {
            return rows;
        }
        String language = SupportedLocale.factoryDefault(RequestLocaleContext.currentLanguage());
        if (ZH.equals(language)) {
            return rows;
        }
        return rows.stream().map(row -> localizeOne(row, language)).toList();
    }

    private static Notification localizeOne(Notification row, String language) {
        if (row == null) {
            return null;
        }
        String originalTitle = row.getTitle();
        String originalContent = row.getContent();
        String[] translated = translatePair(originalTitle, originalContent, language);
        String newTitle = replaceHiddenSentinel(translated[0], language);
        String newContent = translateEmbeddedBomErrors(replaceHiddenSentinel(translated[1], language), language);
        if (Objects.equals(originalTitle, newTitle) && Objects.equals(originalContent, newContent)) {
            return row;
        }
        Notification copy = new Notification();
        BeanUtils.copyProperties(row, copy, "user", "factory");
        copy.setTitle(newTitle);
        copy.setContent(newContent);
        return copy;
    }

    static String[] translatePair(String title, String content, String language) {
        if (title == null) {
            return new String[]{null, content};
        }
        String body = content == null ? "" : content;
        String fallbackSuffix = "";
        int newline = body.lastIndexOf('\n');
        if (newline >= 0 && ROLE_FALLBACK != null) {
            String tail = body.substring(newline + 1);
            Object[] fbArgs = ROLE_FALLBACK.match(tail);
            if (fbArgs != null) {
                fallbackSuffix = "\n" + OutputMessages.render(BUNDLE, language, "common.roleFallback", fbArgs);
                body = body.substring(0, newline);
            }
        }
        for (PairEntry pair : PAIRS) {
            Object[] titleArgs = pair.titlePattern.match(title);
            if (titleArgs == null) {
                continue;
            }
            Object[] bodyArgs = pair.bodyPattern.match(body);
            if (bodyArgs == null) {
                continue;
            }
            if (pair.isGenericAlert && !looksLikeKnownAlert(titleArgs)) {
                continue;
            }
            Object[] merged = mergeArgs(pair.key, titleArgs, bodyArgs, language);
            String renderedTitle = OutputMessages.render(BUNDLE, language, pair.key + ".title", merged);
            String renderedBody = OutputMessages.render(BUNDLE, language, pair.key + ".body", merged);
            return new String[]{renderedTitle, renderedBody + fallbackSuffix};
        }
        if (!fallbackSuffix.isEmpty()) {
            return new String[]{title, body + fallbackSuffix};
        }
        return new String[]{title, content};
    }

    private static boolean looksLikeKnownAlert(Object[] titleArgs) {
        if (titleArgs.length < 2) {
            return false;
        }
        String first = String.valueOf(titleArgs[0]);
        String second = String.valueOf(titleArgs[1]);
        return WORD_ZH_TO_KEY.containsKey(first) || WORD_ZH_TO_KEY.containsKey(second);
    }

    private static Object[] mergeArgs(String key, Object[] titleArgs, Object[] bodyArgs, String language) {
        int len = Math.max(titleArgs.length, bodyArgs.length);
        Object[] out = new Object[len];
        for (int i = 0; i < len; i++) {
            Object raw = i < bodyArgs.length && bodyArgs[i] != null
                    ? bodyArgs[i]
                    : (i < titleArgs.length ? titleArgs[i] : null);
            out[i] = translateArg(key, i, raw, language);
        }
        return out;
    }

    private static Object translateArg(String key, int index, Object raw, String language) {
        if (!(raw instanceof String s)) {
            return raw;
        }
        if ("arPosting.failed".equals(key) && index == 1 && !s.isEmpty() && AR_POSTING_AMOUNT != null) {
            Object[] args = AR_POSTING_AMOUNT.match(s);
            if (args != null) {
                return OutputMessages.render(BUNDLE, language, "arPosting.failed.amount", args);
            }
        }
        if (("costDeviation.variance".equals(key) || "costDeviation.loss".equals(key))
                && index == 4 && !s.isEmpty() && COST_UNKNOWN_ITEMS != null) {
            Object[] args = COST_UNKNOWN_ITEMS.match(s);
            if (args != null) {
                return OutputMessages.render(BUNDLE, language, "costDeviation.unknownItems", args);
            }
        }
        if ("schedule.created".equals(key) && index == 0) {
            return translateScheduleCreatedDetails(s, language);
        }
        if ("return.priceDiff".equals(key) && index == 1 && RETURN_DIFF_LINE != null) {
            return translateReturnDiffLines(s, language);
        }
        if (("alert.event".equals(key) || "alert.production".equals(key)) && index == 2 && !s.isEmpty()) {
            return translateAlertBody(s, language);
        }
        if ("shortage.failure".equals(key) && index == 1 && !s.isEmpty()) {
            return translateEmbeddedBomErrors(s, language);
        }
        if (("purchase.variance.over".equals(key) || "purchase.variance.under".equals(key)
                || "purchase.exception".equals(key)) && index == 4 && !s.isEmpty()) {
            return localizeUnit(s, language);
        }
        String wordKey = WORD_ZH_TO_KEY.get(s);
        if (wordKey != null) {
            return OutputMessages.render(BUNDLE, language, wordKey);
        }
        return s;
    }

    private static String translateScheduleCreatedDetails(String details, String language) {
        StringBuilder out = new StringBuilder();
        String[] lines = details.split("\n", -1);
        for (int i = 0; i < lines.length; i++) {
            String line = lines[i];
            if (line.isEmpty() && i == lines.length - 1) {
                break;
            }
            String candidate = line + "\n";
            String translated = null;
            for (WordEntry entry : SCHEDULE_CREATED_LINES) {
                CompiledPattern cp = compile(entry.template, false);
                if (cp == null) continue;
                Object[] args = cp.match(candidate);
                if (args != null) {
                    translated = OutputMessages.render(BUNDLE, language, entry.key, args);
                    break;
                }
            }
            out.append(translated != null ? translated : candidate);
        }
        return out.toString();
    }

    private static String translateReturnDiffLines(String joined, String language) {
        String[] parts = joined.split("[；;]\\s*");
        List<String> out = new ArrayList<>(parts.length);
        for (String part : parts) {
            Object[] args = RETURN_DIFF_LINE.match(part);
            if (args != null) {
                out.add(OutputMessages.render(BUNDLE, language, "return.priceDiff.line", args));
            } else {
                out.add(part);
            }
        }
        return String.join("; ", out);
    }

    private static String replaceHiddenSentinel(String text, String language) {
        if (text == null || !text.contains(HIDDEN_ZH)) {
            return text;
        }
        String replacement = switch (language) {
            case "en-US" -> "Hidden by permissions";
            case "it-IT" -> "Nascosto per autorizzazioni";
            default -> HIDDEN_ZH;
        };
        return text.replace(HIDDEN_ZH, replacement);
    }

    private static String translateAlertBody(String text, String language) {
        for (AlertBodyEntry entry : ALERT_BODY_PATTERNS) {
            Object[] args = entry.pattern.match(text);
            if (args == null) {
                continue;
            }
            if (entry.translateFirstArgAsWord && args.length > 0 && args[0] instanceof String first) {
                String wordKey = WORD_ZH_TO_KEY.get(first);
                if (wordKey != null) {
                    args[0] = OutputMessages.render(BUNDLE, language, wordKey);
                }
            }
            return OutputMessages.render(BUNDLE, language, entry.key, args);
        }
        return translateEmbeddedBomErrors(text, language);
    }

    private static List<AlertBodyEntry> buildAlertBodyPatterns() {
        List<AlertBodyEntry> list = new ArrayList<>();
        addAlertBody(list, "alert.body.qualityFail", false);
        addAlertBody(list, "alert.body.deviationBelow", true);
        addAlertBody(list, "alert.body.deviationAbove", true);
        addAlertBody(list, "alert.body.thresholdBelow", true);
        addAlertBody(list, "alert.body.thresholdAbove", true);
        addAlertBody(list, "alert.body.metricAnomaly", true);
        return List.copyOf(list);
    }

    private static void addAlertBody(List<AlertBodyEntry> list, String key, boolean translateFirstArgAsWord) {
        CompiledPattern pattern = compile(template(key), false);
        if (pattern != null) {
            list.add(new AlertBodyEntry(key, pattern, translateFirstArgAsWord));
        }
    }

    private static String translateEmbeddedBomErrors(String text, String language) {
        if (text == null || text.isEmpty() || ZH.equals(language)) {
            return text;
        }
        String out = text;
        for (NamedPatternEntry entry : WORKFLOW_BOM_PATTERNS) {
            String replacementTemplate = ErrorMessages.template(language, entry.key);
            if (replacementTemplate == null || replacementTemplate.isBlank()) {
                continue;
            }
            Matcher matcher = entry.pattern.matcher(out);
            if (!matcher.find()) {
                continue;
            }
            StringBuffer sb = new StringBuffer();
            do {
                String rendered = replacementTemplate;
                for (int i = 0; i < entry.names.size(); i++) {
                    String val = matcher.group(i + 1);
                    rendered = rendered.replace("{" + entry.names.get(i) + "}", val);
                }
                matcher.appendReplacement(sb, Matcher.quoteReplacement(rendered));
            } while (matcher.find());
            matcher.appendTail(sb);
            out = sb.toString();
        }
        for (WordEntry entry : WORKFLOW_BOM_MESSAGES) {
            if (!out.contains(entry.template)) {
                continue;
            }
            String replacement = ErrorMessages.template(language, entry.key);
            if (replacement != null && !replacement.isBlank()) {
                out = out.replace(entry.template, replacement);
            }
        }
        return out;
    }

    private static List<NamedPatternEntry> buildWorkflowBomPatterns() {
        List<NamedPatternEntry> list = new ArrayList<>();
        for (String key : ErrorMessages.keys(ZH)) {
            if (!key.startsWith("bom.")) {
                continue;
            }
            String value = ErrorMessages.template(ZH, key);
            if (value == null || value.isBlank() || value.indexOf('{') < 0) {
                continue;
            }
            Matcher m = NAMED_PLACEHOLDER.matcher(value);
            StringBuilder regex = new StringBuilder();
            List<String> names = new ArrayList<>();
            int lastEnd = 0;
            while (m.find()) {
                regex.append(Pattern.quote(value.substring(lastEnd, m.start())));
                names.add(m.group(1));
                regex.append("([^\\r\\n]+?)");
                lastEnd = m.end();
            }
            if (names.isEmpty()) {
                continue;
            }
            regex.append(Pattern.quote(value.substring(lastEnd)));
            int literalWeight = NAMED_PLACEHOLDER.matcher(value).replaceAll("").length();
            list.add(new NamedPatternEntry(key, Pattern.compile(regex.toString()), List.copyOf(names), literalWeight));
        }
        list.sort(Comparator.comparingInt(NamedPatternEntry::literalWeight).reversed()
                .thenComparing(NamedPatternEntry::key));
        return List.copyOf(list);
    }

    private static List<WordEntry> buildWorkflowBomMessages() {
        List<WordEntry> list = new ArrayList<>();
        for (String key : ErrorMessages.keys(ZH)) {
            if (!key.startsWith("bom.")) {
                continue;
            }
            String value = ErrorMessages.template(ZH, key);
            if (value == null || value.isBlank() || value.indexOf('{') >= 0) {
                continue;
            }
            list.add(new WordEntry(key, value));
        }
        list.sort(Comparator.comparingInt((WordEntry e) -> e.template.length()).reversed()
                .thenComparing(e -> e.key));
        return List.copyOf(list);
    }

    /**
     * Localize common Chinese packaging/measurement unit words (e.g. {@code 箱} -> {@code cases}/{@code casse}).
     * Unknown values and {@code zh-CN} are returned unchanged.
     */
    public static String localizeUnit(String unit, String language) {
        if (unit == null || unit.isEmpty() || ZH.equals(SupportedLocale.factoryDefault(language))) {
            return unit;
        }
        String trimmed = unit.trim();
        String key = UNIT_ZH_TO_KEY.get(trimmed);
        if (key == null) {
            return unit;
        }
        String translated = OutputMessages.render(BUNDLE, language, key);
        if (unit.equals(trimmed)) {
            return translated;
        }
        int start = unit.indexOf(trimmed);
        return unit.substring(0, start) + translated + unit.substring(start + trimmed.length());
    }

    /** Lazy unit argument for {@link NotificationText#of(String, Object...)}. */
    public static java.util.function.Function<String, String> localizeUnitArg(String unit) {
        return lang -> localizeUnit(unit, lang);
    }

    private static Map<String, String> buildUnitMap() {
        Map<String, String> map = new HashMap<>();
        for (String key : OutputMessages.keys(BUNDLE, ZH)) {
            if (!key.startsWith("unit.")) {
                continue;
            }
            String value = OutputMessages.template(BUNDLE, ZH, key);
            if (value != null && !value.isBlank()) {
                map.putIfAbsent(value, key);
            }
        }
        return Map.copyOf(map);
    }

    private static Map<String, String> buildWordMap() {
        Map<String, String> map = new HashMap<>();
        for (String key : OutputMessages.keys(BUNDLE, ZH)) {
            if (!key.startsWith("word.")) {
                continue;
            }
            String value = OutputMessages.template(BUNDLE, ZH, key);
            if (value != null && !value.isBlank()) {
                map.putIfAbsent(value, key);
            }
        }
        return Map.copyOf(map);
    }

    private static List<PairEntry> buildPairs() {
        List<PairEntry> list = new ArrayList<>();
        Set<String> keys = OutputMessages.keys(BUNDLE, ZH);
        for (String k : keys) {
            if (!k.endsWith(".title")) {
                continue;
            }
            String base = k.substring(0, k.length() - ".title".length());
            String titleTemplate = template(base + ".title");
            String bodyTemplate = template(base + ".body");
            if (titleTemplate == null || bodyTemplate == null) {
                continue;
            }
            CompiledPattern tp = compile(titleTemplate, false);
            CompiledPattern bp = compile(bodyTemplate, true);
            if (tp == null || bp == null) {
                continue;
            }
            boolean generic = "alert.event".equals(base) || "alert.production".equals(base);
            int literalWeight = literalLength(titleTemplate) + literalLength(bodyTemplate);
            list.add(new PairEntry(base, tp, bp, generic, literalWeight));
            // Older localized receipts can still contain the original Chinese unit.
            if (base.equals("purchase.variance.over") || base.equals("purchase.variance.under")
                    || base.equals("purchase.exception")) {
                for (String lang : SupportedLocale.languages()) {
                    if (ZH.equals(lang)) continue;
                    var title = compile(OutputMessages.template(BUNDLE, lang, base + ".title"), false);
                    var body = compile(OutputMessages.template(BUNDLE, lang, base + ".body"), true);
                    if (title != null && body != null) list.add(new PairEntry(base, title, body, false, literalWeight));
                }
            }
        }
        list.sort(Comparator.comparing((PairEntry p) -> p.isGenericAlert)
                .thenComparing(Comparator.comparingInt((PairEntry p) -> p.literalWeight).reversed())
                .thenComparing(p -> p.key));
        return List.copyOf(list);
    }

    private static int literalLength(String template) {
        return PLACEHOLDER.matcher(template).replaceAll("").length();
    }

    private static String template(String key) {
        return OutputMessages.template(BUNDLE, ZH, key);
    }

    private static CompiledPattern compile(String template, boolean multiline) {
        if (template == null || template.isEmpty()) {
            return null;
        }
        Matcher m = PLACEHOLDER.matcher(template);
        StringBuilder regex = new StringBuilder("^");
        List<Integer> indexes = new ArrayList<>();
        int lastEnd = 0;
        int maxIndex = -1;
        while (m.find()) {
            regex.append(Pattern.quote(template.substring(lastEnd, m.start())));
            int idx = Integer.parseInt(m.group(1));
            indexes.add(idx);
            if (idx > maxIndex) {
                maxIndex = idx;
            }
            // Allow empty optional suffixes like {1} in arPosting.failed or {4} in costDeviation.*
            regex.append(multiline ? "([\\s\\S]*?)" : "(.*?)");
            lastEnd = m.end();
        }
        regex.append(Pattern.quote(template.substring(lastEnd)));
        regex.append('$');
        int flags = multiline ? Pattern.DOTALL : 0;
        return new CompiledPattern(Pattern.compile(regex.toString(), flags), indexes, maxIndex + 1);
    }

    private record WordEntry(String key, String template) {
    }

    private record NamedPatternEntry(String key, Pattern pattern, List<String> names, int literalWeight) {
    }

    private record AlertBodyEntry(String key, CompiledPattern pattern, boolean translateFirstArgAsWord) {
    }

    private record PairEntry(String key, CompiledPattern titlePattern, CompiledPattern bodyPattern,
                             boolean isGenericAlert, int literalWeight) {
    }

    private record CompiledPattern(Pattern pattern, List<Integer> argIndexes, int argCount) {
        Object[] match(String input) {
            if (input == null) {
                return null;
            }
            Matcher matcher = pattern.matcher(input);
            if (!matcher.matches()) {
                return null;
            }
            Object[] args = new Object[argCount];
            for (int i = 0; i < argIndexes.size(); i++) {
                args[argIndexes.get(i)] = matcher.group(i + 1);
            }
            return args;
        }
    }
}
