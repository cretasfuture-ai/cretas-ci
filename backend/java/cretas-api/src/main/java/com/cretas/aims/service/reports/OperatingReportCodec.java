package com.cretas.aims.service.reports;

import com.cretas.aims.i18n.RequestLocaleContext;
import static com.cretas.aims.service.reports.OperatingReportOutputText.message;
import static com.cretas.aims.service.reports.OperatingReportOutputText.known;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Component;
import java.util.List;
import java.util.Optional;
import java.util.ArrayList;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

/** All report surfaces use this projection; stored JSON is never an API report body. */
@lombok.extern.slf4j.Slf4j
@Component
public class OperatingReportCodec {
    private final ObjectMapper mapper;
    public OperatingReportCodec(ObjectMapper mapper) { this.mapper = mapper; }

    public String encode(OperatingReportSnapshot snapshot) {
        try { return mapper.writeValueAsString(snapshot); }
        catch (Exception exception) { throw new IllegalStateException("Operating report encoding failed"); }
    }

    OperatingReportModelInput modelInput(OperatingReportSnapshot snapshot) {
        return OperatingReportModelInput.of(snapshot, mapper);
    }

    OperatingReportModelInput modelInputV2(OperatingReportSnapshot snapshot) {
        return OperatingReportModelInput.ofV2(snapshot, mapper);
    }

    public Optional<OperatingReportSnapshot> decode(String stored) {
        if (stored == null || !stored.stripLeading().startsWith("{")) return Optional.empty();
        try {
            OperatingReportSnapshot snapshot = mapper.readValue(stored, OperatingReportSnapshot.class);
            if (!OperatingReportSnapshot.SCHEMA.equals(snapshot.schema()) || snapshot.status() == null
                    || snapshot.sections() == null || snapshot.sources() == null) throw new IllegalArgumentException();
            return Optional.of(snapshot);
        } catch (Exception exception) {
            return Optional.of(new OperatingReportSnapshot(OperatingReportSnapshot.SCHEMA,
                    OperatingReportSnapshot.Status.FAILED, null, null, null, null, List.of(), List.of(),
                    null, OperatingReportSnapshot.Failure.INVALID_SNAPSHOT));
        }
    }

    /** The model selects only validated enums and metric references; no free text or model numbers are rendered. */
    public List<OperatingReportSnapshot.Insight> parseInsights(String raw, OperatingReportSnapshot snapshot) {
        try {
            if (raw == null || raw.length() > 65536) throw new IllegalArgumentException();
            String json = raw.trim();
            json = extractJson(json);
            var root = mapper.readTree(json);
            if (!root.isObject() || root.size() != 1 || !root.path("insights").isArray() || root.path("insights").size() > 20) throw new IllegalArgumentException();
            Map<String, OperatingReportSnapshot.Metric> metrics = snapshot.sections().stream().flatMap(s -> s.metrics().stream())
                    .collect(Collectors.toMap(OperatingReportSnapshot.Metric::id, Function.identity(), (a,b) -> a));
            List<OperatingReportSnapshot.Insight> insights = new ArrayList<>();
            for (var item : root.path("insights")) {
                if (!item.isObject() || item.size() != 3 || !item.path("kind").isTextual() || !item.path("metricId").isTextual() || !item.path("action").isTextual()) throw new IllegalArgumentException();
                var kind = OperatingReportSnapshot.InsightKind.valueOf(item.path("kind").asText());
                var action = OperatingReportSnapshot.Action.valueOf(item.path("action").asText());
                String metricId = item.path("metricId").asText();
                var metric = metrics.get(metricId);
                if (metric == null) throw new IllegalArgumentException();
                if (kind == OperatingReportSnapshot.InsightKind.MISSING_VALUE && metric.value() != null) throw new IllegalArgumentException();
                if (kind == OperatingReportSnapshot.InsightKind.INCOMPLETE_COVERAGE && (metric.coverage() == null || metric.coverage().compareTo(java.math.BigDecimal.ONE) >= 0)) throw new IllegalArgumentException();
                if (kind == OperatingReportSnapshot.InsightKind.REVIEW_RECORDED_VALUE && metric.value() == null) throw new IllegalArgumentException();
                insights.add(new OperatingReportSnapshot.Insight(kind, metricId, action));
            }
            return List.copyOf(insights);
        } catch (Exception exception) { throw new InvalidOutput("insight-shape-or-reference"); }
    }


    private static final java.util.regex.Pattern PLACEHOLDER = java.util.regex.Pattern.compile("\\{\\{([^{}]+)\\}\\}");
    /** 开发口径: 指标 id / 字段名 / 接口名 (形如 sales.mom、indicator_code、gross-margin) 不许出现在给老板看的正文里。 */
    private static final java.util.regex.Pattern DEV_TOKEN = java.util.regex.Pattern.compile("[A-Za-z]+(?:[._][A-Za-z0-9]+)+");
    private static final java.util.regex.Pattern DIGITS = java.util.regex.Pattern.compile("\\p{N}+");
    private static final java.util.regex.Pattern CN_QUANTITY = java.util.regex.Pattern.compile("[一二两三四五六七八九十百千万亿]+(?:[成倍元万%％]|个点)|百分之");

    /** 整份里不合格的单条不采用; 剩下合格的达到这个条数 (提示词要求的下限) 就用, 否则整份作废重问。 */
    private static final int MIN_KEPT_CONCLUSIONS = 3;

    /**
     * 自由业务结论: 模型输出 {"conclusions":[{"text":"...","refs":["指标id"]}]}。
     * 数字只能写成 {{指标id}} 占位 (读取时按真实指标值替换); 正文里带裸数字 / 中文数量词的那一条不采用, 记一行日志, 并在报告里写明省略了几条。
     * 产品名等词语来自指标标签, 里面带的数字 (如「3号」) 允许原样出现。
     */
    record Conclusions(List<OperatingReportSnapshot.Insight> insights, int omitted) { }

    private Conclusions parseConclusions(com.fasterxml.jackson.databind.JsonNode root,
            OperatingReportSnapshot snapshot, Map<String, OperatingReportSnapshot.Metric> metrics) {
        if (root.size() != 1 || !root.path("conclusions").isArray()) throw new InvalidOutput("conclusion-root");
        if (root.path("conclusions").size() > 8) throw new InvalidOutput("conclusion-count");
        var names = businessNames(metrics.values());
        var storedMetrics = metricsById(snapshot);
        var sourceTokens = snapshot.sources().stream().map(OperatingReportSnapshot.SourceReceipt::endpoint)
                .filter(java.util.Objects::nonNull)
                .flatMap(path -> java.util.Arrays.stream(path.split("[^A-Za-z0-9_-]+")))
                .filter(token -> token.contains("-")).collect(Collectors.toSet());
        List<OperatingReportSnapshot.Insight> result = new ArrayList<>();
        List<InvalidOutput> rejected = new ArrayList<>();
        for (var item : root.path("conclusions")) {
            try {
                var insight = conclusion(item, metrics, names, sourceTokens);
                if (!supported(insight, snapshot, storedMetrics)) throw new InvalidOutput("unsupported-claim");
                result.add(insight);
            } catch (InvalidOutput rejection) {
                rejected.add(rejection);
            }
        }
        if (!rejected.isEmpty()) {
            if (result.size() < MIN_KEPT_CONCLUSIONS) throw rejected.getFirst();
            // Only fixed rejection codes may be logged, never model text.
            log.warn("Operating report conclusions left out: kept={}, checks={}", result.size(),
                    rejected.stream().map(Throwable::getMessage).toList());
        }
        return new Conclusions(List.copyOf(result), rejected.size());
    }

    private static OperatingReportSnapshot.Insight conclusion(com.fasterxml.jackson.databind.JsonNode item,
            Map<String, OperatingReportSnapshot.Metric> metrics, List<String> names, java.util.Set<String> sourceTokens) {
        if (!item.isObject() || item.size() != 2 || !item.path("text").isTextual() || !item.path("refs").isArray())
            throw new InvalidOutput("conclusion-fields");
        String text = item.path("text").asText().strip();
        if (text.isEmpty() || text.length() > 400) throw new InvalidOutput("conclusion-length");
        var refs = new java.util.LinkedHashSet<String>();
        for (var ref : item.path("refs")) {
            var metric = ref.isTextual() ? metrics.get(ref.asText()) : null;
            if (metric == null) throw new InvalidOutput("unknown-ref");
            refs.add(metric.id());
        }
        var placeholders = PLACEHOLDER.matcher(text);
        StringBuilder stored = new StringBuilder();
        while (placeholders.find()) {
            var metric = metrics.get(placeholders.group(1).trim());
            if (metric == null || metric.value() == null) throw new InvalidOutput("metric-reference");
            // refs decide which conclusions are hidden from a restricted reader, so they always cover the text.
            refs.add(metric.id());
            placeholders.appendReplacement(stored, java.util.regex.Matcher.quoteReplacement("{{" + metric.id() + "}}"));
        }
        placeholders.appendTail(stored);
        String bare = PLACEHOLDER.matcher(text).replaceAll(" ");
        if (bare.indexOf('{') >= 0 || bare.indexOf('}') >= 0) throw new InvalidOutput("placeholder");
        bare = withoutNames(bare, names);
        if (DIGITS.matcher(bare).find() || CN_QUANTITY.matcher(bare).find() || spelledQuantity(bare))
            throw new InvalidOutput("literal-number");
        if (DEV_TOKEN.matcher(bare).find() || sourceTokens.stream().anyMatch(bare::contains))
            throw new InvalidOutput("developer-token");
        return new OperatingReportSnapshot.Insight(OperatingReportSnapshot.InsightKind.NARRATIVE, null, null,
                stored.toString(), List.copyOf(refs));
    }

    /** 新合同 conclusions 与旧合同 insights 都认 (旧合同仅为兼容既有调用与测试)。 */
    public List<OperatingReportSnapshot.Insight> parseModelOutput(String raw, OperatingReportSnapshot snapshot) {
        return parseModelOutput(raw, snapshot, metricsById(snapshot)).insights();
    }

    /** The model answered with the short ids of {@code input}; the result carries the stored ids. */
    Conclusions parseModelOutput(String raw, OperatingReportModelInput input) {
        var stored = metricsById(input.snapshot());
        return parseModelOutput(raw, input.snapshot(), input.ids().entrySet().stream()
                .collect(Collectors.toMap(Map.Entry::getKey, entry -> stored.get(entry.getValue()))));
    }

    private Conclusions parseModelOutput(String raw, OperatingReportSnapshot snapshot,
            Map<String, OperatingReportSnapshot.Metric> metrics) {
        if (raw != null && raw.length() > 65536) throw new InvalidOutput("output-length");
        try {
            var list = conclusionList(raw);
            if (list != null) return parseConclusions(mapper.createObjectNode().set("conclusions", list), snapshot, metrics);
            var root = mapper.readTree(extractJson(raw));
            if (root == null || root.isMissingNode()) throw new InvalidOutput("empty-output");
            if (root.has("conclusions")) return parseConclusions(root, snapshot, metrics);
        } catch (com.fasterxml.jackson.core.JsonProcessingException invalid) {
            throw new InvalidOutput("invalid-json");
        }
        return new Conclusions(parseInsights(raw, snapshot), 0);
    }

    /** The model sometimes returns the conclusions array without its {"conclusions": ...} wrapper. Null when it did not. */
    private com.fasterxml.jackson.databind.JsonNode conclusionList(String raw) {
        int start = raw == null ? -1 : raw.indexOf('['), object = raw == null ? -1 : raw.indexOf('{');
        int end = raw == null ? -1 : raw.lastIndexOf(']');
        if (start < 0 || object < start || end < object) return null;
        try {
            var list = mapper.readTree(raw.substring(start, end + 1));
            return list.isArray() && list.path(0).has("text") ? list : null;
        } catch (com.fasterxml.jackson.core.JsonProcessingException notAList) {
            return null;
        }
    }

    static final class InvalidOutput extends IllegalArgumentException {
        InvalidOutput(String code) { super(code); }
    }

    static List<String> businessNames(java.util.Collection<OperatingReportSnapshot.Metric> metrics) {
        return metrics.stream().map(OperatingReportOutputText::businessName).filter(java.util.Objects::nonNull)
                .distinct().sorted(java.util.Comparator.comparingInt(String::length).reversed()).toList();
    }

    static String withoutNames(String prose, List<String> names) {
        for (String name : names) {
            prose = prose.replaceAll("(?<![A-Za-z0-9])" + java.util.regex.Pattern.quote(name) + "(?![A-Za-z0-9])", " ");
        }
        return prose;
    }

    private static boolean spelledQuantity(String prose) {
        String language = RequestLocaleContext.currentLanguage();
        String pattern = com.cretas.aims.i18n.OutputMessages.template(OperatingReportOutputText.BUNDLE, language, "quantityPattern");
        return pattern != null && java.util.regex.Pattern.compile(pattern,
                java.util.regex.Pattern.CASE_INSENSITIVE | java.util.regex.Pattern.UNICODE_CASE).matcher(prose).find();
    }

    private static Map<String, OperatingReportSnapshot.Metric> metricsById(OperatingReportSnapshot snapshot) {
        return snapshot.sections().stream().flatMap(s -> s.metrics().stream())
                .collect(Collectors.toMap(OperatingReportSnapshot.Metric::id, Function.identity(), (a,b) -> a));
    }

    static String formatValue(OperatingReportSnapshot.Metric metric) {
        String unit = metric.unit() == null ? "" : metric.unit();
        return display(metric.value(), unit) + OperatingReportOutputText.unit(unit, RequestLocaleContext.currentLanguage());
    }

    /** 数字展示口径 (BP 47/08b): 百分比取整, 其余 (金额等) 两位小数去尾零。结构化段落与叙述占位同走这一处。 */
    static String display(java.math.BigDecimal value, String unit) {
        int scale = "%".equals(unit) ? 0 : 2;
        return value.setScale(scale, java.math.RoundingMode.HALF_UP).stripTrailingZeros().toPlainString();
    }

    private static final java.util.regex.Pattern DUP_PERCENT = java.util.regex.Pattern.compile("([%％])(?:[ \\u00a0]*[%％])+");
    private static final java.util.regex.Pattern DUP_YUAN = java.util.regex.Pattern.compile("元(?:[ \\u00a0]*元)+");

    /** 通用重复单位: 仅当紧跟数字时才去重 (避免误伤「天天」「万万」这类正常词)。 */
    private static final java.util.regex.Pattern DUP_UNIT = java.util.regex.Pattern.compile(
            "(?<=[0-9])(万元|万|元|个|天|次|kg|件|单|批|份)(?:[ \\u00a0]*\\1)+");

    /** 模型常在 {{占位}} 后再写一遍单位 (占位值已带单位) —— 兜底去掉重复的 % 与常见计量单位 (元/万元/万/个/天/次/kg/件/单/批/份)。 */
    static String collapseDuplicateUnits(String text) {
        String t = DUP_YUAN.matcher(DUP_PERCENT.matcher(text).replaceAll("$1")).replaceAll("元");
        return DUP_UNIT.matcher(t).replaceAll("$1");
    }

    private static final java.util.regex.Pattern RAW = java.util.regex.Pattern.compile(
            "原材?料|raw material", java.util.regex.Pattern.CASE_INSENSITIVE);
    private static final java.util.regex.Pattern PACK = java.util.regex.Pattern.compile(
            "包材|包装|packaging", java.util.regex.Pattern.CASE_INSENSITIVE);
    private static final String PRICE = "(?:(?:采购)?(?:单价|价格)|采购价)";
    private static final String MISSING_PRICE = "(?:缺少?|缺失|缺乏)(?:部分)?" + PRICE + "|缺价";
    private static final java.util.regex.Pattern PRICE_GAP = java.util.regex.Pattern.compile(
            "(?<negation>(?:不存在|没有)\\s*|不\\s*(?=缺))?(?:" + MISSING_PRICE + "|(?:没有|未(?:填写?|录入|补录|补齐|登记|提供|维护|设置)|无)" + PRICE + "|"
                    + "(?:单价|价格|采购价)(?:也|均|都|全部|部分)?(?:(?:[尚仍](?:然)?|)(?:存在|有)?(?:缺失|缺漏)|不全|[尚仍并]?未(?:填写?|录入|补录|补齐|登记|提供|维护|设置)|为空)|价格覆盖率不足)");

    // Only split after a completed price claim with an explicit new stock subject.
    private static final java.util.regex.Pattern PRICE_CONTRAST = java.util.regex.Pattern.compile(
            "(" + PRICE_GAP.pattern() + ")\\s*(?:但是?|而|却)\\s*(?=(?:" + RAW.pattern() + "|" + PACK.pattern() + "))",
            java.util.regex.Pattern.CASE_INSENSITIVE);

    // A relative day describes the entire reporting window, anchored to the stored fetch date.
    private static boolean matchesDay(OperatingReportSnapshot snapshot, int offset) {
        String fetched = snapshot.fetchedAt();
        if (fetched == null || fetched.length() < 10) return false;
        try {
            String date = java.time.LocalDate.parse(fetched.substring(0, 10)).plusDays(offset).toString();
            return date.equals(snapshot.periodStart()) && date.equals(snapshot.periodEnd());
        } catch (java.time.DateTimeException invalid) {
            return false;
        }
    }

    private static boolean priceGap(OperatingReportSnapshot.Metric metric) {
        return metric.id().startsWith("inventory.") && metric.id().endsWith(".value")
                && metric.value() == null && metric.label() != null && metric.coverage() != null
                && metric.coverage().signum() >= 0 && metric.coverage().compareTo(java.math.BigDecimal.ONE) < 0
                && metric.missingReason() != null && metric.missingReason().contains("缺单价");
    }

    // Resolve canonical refs after short-id expansion. Never borrow evidence from unrelated snapshot rows.
    private static boolean supported(OperatingReportSnapshot.Insight insight, OperatingReportSnapshot snapshot,
            Map<String, OperatingReportSnapshot.Metric> metrics) {
        if (insight.text() == null) return false;
        String text = PLACEHOLDER.matcher(insight.text()).replaceAll(" ");
        if ((text.contains("昨日") || text.contains("昨天")) && !matchesDay(snapshot, -1)) return false;
        if ((text.contains("今日") || text.contains("今天")) && !matchesDay(snapshot, 0)) return false;
        var refs = insight.refs() == null ? List.<String>of() : insight.refs();
        var cited = refs.stream().map(metrics::get).filter(java.util.Objects::nonNull).toList();
        if (!periodValuesMatch(insight.text(), cited)) return false;
        var gaps = cited.stream().filter(OperatingReportCodec::priceGap).toList();
        var fullyPriced = cited.stream().filter(m -> m.id().startsWith("inventory.") && m.id().endsWith(".value")
                && m.label() != null && m.coverage() != null && m.coverage().compareTo(java.math.BigDecimal.ONE) == 0).toList();
        for (String sentence : text.split("[。；;！？]")) {
            String normalized = sentence.replaceAll("(上期|上一期|去年同期)[，,]", "$1");
            for (String clause : normalized.split("[，,]")) {
                if ((clause.contains("上期") || clause.contains("上一期"))
                        && !hasPeriodEvidence(clause, cited, ".previous", ".mom")) return false;
                if (clause.contains("去年同期")
                        && !hasPeriodEvidence(clause, cited, ".lastYear", ".yoy")) return false;
            }

            String stockSubject = "";
            String pendingCategory = "";
            String stockText = PRICE_CONTRAST.matcher(normalized).replaceAll("$1，");
            for (String clause : stockText.split("[，,]")) {
                // Keep quantified list items, but don't carry a completed statement into the next subject.
                if (RAW.matcher(clause).find() || PACK.matcher(clause).find()) {
                    stockSubject = pendingCategory + clause;
                }
                String trimmed = clause.strip().replaceFirst("^(?:部分|少量|少数|个别|一些|全部|所有|大部分|多数)\\s*", "");
                trimmed = trimmed.replaceFirst("\\s*(?:库存|存货)$", "");
                var prices = PRICE_GAP.matcher(clause);
                boolean priceClaim = prices.find();
                if (RAW.matcher(trimmed).matches() || PACK.matcher(trimmed).matches()) {
                    pendingCategory = trimmed + "、";
                } else if (!(trimmed.startsWith("无论") || trimmed.startsWith("不论") || trimmed.startsWith("不管"))
                        || priceClaim) {
                    pendingCategory = "";
                }
                while (priceClaim) {
                    var evidence = prices.group("negation") == null ? gaps : fullyPriced;
                    if ((clause.contains("存货") || clause.contains("库存")) && evidence.isEmpty()) return false;
                    for (var category : List.of(RAW, PACK)) {
                        if (category.matcher(stockSubject).find()
                                && evidence.stream().noneMatch(m -> category.matcher(m.label()).find())) return false;
                    }
                    priceClaim = prices.find();
                }
            }
        }
        return true;
    }

    private static final java.util.regex.Pattern PERIOD_MEASURE = java.util.regex.Pattern.compile(
            "订单金额|订单|销售额|销售金额|利润率|毛利率|毛利润|利润|毛利|成本|收入|销量|销售量|存货价值");

    // Check the value actually displayed, before placeholders are stripped for prose checks.
    private static final java.util.regex.Pattern PERIOD_TOKEN = java.util.regex.Pattern.compile(
            PLACEHOLDER.pattern() + "|上一期|上期|去年同期|本期|当期|今日|今天|昨日|昨天|[。；;！？，,]|" + PERIOD_MEASURE.pattern());
    private static final java.util.regex.Pattern VALUE_LINK = java.util.regex.Pattern.compile(
            "\\s*(?:[（(]\\s*含税\\s*[）)]\\s*)?(?:数|总额)?\\s*(?:(?:实际(?:值)?|最终)\\s*)?(?:(?:共计?|合计|累计|总计|总共)\\s*)?"
                    + "(?:(?:仅仅?|只)\\s*)?"
                    + "(?:(?:暂?为|是|有|录得|已?(?:实现|完成)了?|已?超过|高达|[约已]?达(?:到了?)?|约为?)\\s*[:：]?|[:：=])?\\s*"
                    + "(?:[（(]\\s*)?(?:约\\s*)?(?:人民币\\s*)?(?:[（(]\\s*)?");

    private static final java.util.regex.Pattern LINKED_AMOUNT = java.util.regex.Pattern.compile(
            VALUE_LINK.pattern() + PLACEHOLDER.pattern());

    private static boolean periodValuesMatch(String text, List<OperatingReportSnapshot.Metric> cited) {
        var tokens = PERIOD_TOKEN.matcher(text);
        String period = null, measure = null;
        int end = 0, measureEnd = -1;
        while (tokens.find()) {
            String token = tokens.group();
            if (tokens.group(1) != null) {
                if (period != null) {
                    String link = text.substring(end, tokens.start()).strip();
                    boolean comparingGrowth = link.equals("增长");
                    if (!comparingGrowth && !VALUE_LINK.matcher(link).matches()) return false;
                    String id = tokens.group(1).trim();
                    var metric = cited.stream().filter(m -> id.equals(m.id())).findFirst().orElse(null);
                    if (metric == null) return false;
                    String growth = switch (period) {
                        case ".previous" -> ".mom";
                        case ".lastYear" -> ".yoy";
                        default -> null;
                    };
                    if (comparingGrowth) {
                        if (growth == null || !id.endsWith(growth)) return false;
                    } else if (period.equals("current")) {
                        if (id.endsWith(".previous") || id.endsWith(".lastYear")
                                || id.endsWith(".mom") || id.endsWith(".yoy")) return false;
                    } else if (!id.endsWith(period)) return false;
                    if (measure != null && !matchesMeasure(metric, measure, growth)) return false;
                }
            } else if (PERIOD_MEASURE.matcher(token).matches()) {
                measure = token;
                measureEnd = tokens.end();
            } else {
                if ((token.equals("，") || token.equals(",")) && period != null
                        && text.substring(end, tokens.start()).isBlank()
                        && (measure == null || (end == measureEnd
                            && LINKED_AMOUNT.matcher(text).region(tokens.end(), text.length()).lookingAt()))) {
                    end = tokens.end();
                    continue;
                }
                period = switch (token) {
                    case "今日", "今天", "昨日", "昨天", "本期", "当期" -> "current";
                    case "上期", "上一期" -> ".previous";
                    case "去年同期" -> ".lastYear";
                    default -> null;
                };
                if (measure == null || !text.substring(measureEnd, tokens.start()).strip().equals("较")) {
                    measure = null;
                }
            }
            end = tokens.end();
        }
        return true;
    }

    private static boolean hasPeriodEvidence(String clause, List<OperatingReportSnapshot.Metric> cited,
            String prior, String growth) {
        var period = cited.stream().filter(m -> m.id().endsWith(prior) || m.id().endsWith(growth)).toList();
        if (period.isEmpty()) return false;
        var measures = PERIOD_MEASURE.matcher(clause);
        while (measures.find()) {
            String measure = measures.group();
            if (period.stream().noneMatch(m -> matchesMeasure(m, measure, growth))) return false;
        }
        return true;
    }

    private static boolean matchesMeasure(OperatingReportSnapshot.Metric metric, String measure, String growth) {
        String label = metric.label();
        if (label == null) return false;
        return switch (measure) {
            case "订单" -> "单".equals(metric.unit()) && label.contains("订单");
            // The assembler labels sales growth rows simply 环比 or 同比.
            case "销售额", "销售金额", "订单金额" -> label.endsWith("销售额") || label.endsWith("销售金额")
                    || label.endsWith("订单金额") || (growth != null && metric.id().endsWith(growth)
                    && (metric.id().equals("sales" + growth) || metric.id().startsWith("salesperson.")
                    || metric.id().startsWith("province.")));
            case "销量", "销售量" -> label.endsWith("销量") || label.endsWith("销售量");
            case "毛利润", "毛利" -> label.endsWith("毛利润") || label.endsWith("毛利");
            default -> label.endsWith(measure);
        };
    }

    /** 占位符换成真实指标值; 引用的指标已被遮 / 无值 → 返回 empty (整条不显示)。 */
    static Optional<String> fillNarrative(String text, Map<String, OperatingReportSnapshot.Metric> metrics) {
        var m = PLACEHOLDER.matcher(text);
        StringBuilder out = new StringBuilder();
        while (m.find()) {
            var metric = metrics.get(m.group(1).trim());
            if (metric == null || metric.value() == null) return Optional.empty();
            m.appendReplacement(out, java.util.regex.Matcher.quoteReplacement(formatValue(metric)));
        }
        m.appendTail(out);
        return Optional.of(collapseDuplicateUnits(out.toString()));
    }

    /** 工艺保密遮挡标记 (与其他页面「已保密」一致): 值为 null 且缺失原因是它, 正文显示「已保密」而不是「数据缺失」。 */
    public static final String PROCESS_SECRET_MASK = "已保密";
    static final String COST_HIDDEN = "成本及毛利已按权限隐藏";
    /** 与保密产品同计划联产的普通产品: 成本与保密产品分摊, 单独给会泄露 —— 中性措辞, 不打「保密」标签。 */
    public static final String CO_PRODUCT_MASK = "不可单独计算";

    public String render(OperatingReportSnapshot snapshot, boolean canViewPrices) {
        String language = RequestLocaleContext.currentLanguage();
        if (snapshot.status() == OperatingReportSnapshot.Status.FAILED) {
            return message(language, "failed", failureReason(snapshot, language));
        }
        StringBuilder text = new StringBuilder("# ").append(message(language, "title")).append("\n\n")
                .append(message(language, "period", snapshot.periodStart(), snapshot.periodEnd()))
                .append('\n').append(message(language, "fetched", snapshot.fetchedAt())).append("\n\n");
        if (noOrders(snapshot)) text.append("> ").append(message(language, "zeroNotice"))
                .append("\n\n");
        for (OperatingReportSnapshot.Section section : snapshot.sections()) {
            if (section.priceSensitive() && !canViewPrices) continue;
            text.append("## ").append(label(known(language, section.title()))).append("\n")
                    .append(label(OperatingReportOutputText.sectionBasis(section, language))).append("\n\n");
            for (OperatingReportSnapshot.Metric metric : section.metrics()) {
                text.append("- ").append(label(OperatingReportOutputText.metricLabel(metric, language))).append(message(language, "colon"));
                if (metric.value() == null && COST_HIDDEN.equals(metric.missingReason())) text.append(known(language, COST_HIDDEN));
                else if (metric.value() == null && PROCESS_SECRET_MASK.equals(metric.missingReason())) text.append(known(language, PROCESS_SECRET_MASK));
                else if (metric.value() == null && CO_PRODUCT_MASK.equals(metric.missingReason())) text.append(known(language, CO_PRODUCT_MASK));
                else if (metric.value() == null) text.append(message(language, "missing", label(known(language, metric.missingReason()))));
                else text.append(label(formatValue(metric)));
                if (metric.coverage() != null) text.append(message(language, "separator")).append(message(language, "coverage",
                        metric.coverage().movePointRight(2).setScale(1, java.math.RoundingMode.HALF_UP).stripTrailingZeros().toPlainString()));
                else if (metric.missingReason() != null && metric.value() != null)
                    text.append(message(language, "separator")).append(label(known(language, metric.missingReason())));
                text.append('\n');
            }
            if (section.metrics().isEmpty() && !COST_HIDDEN.equals(section.basis()))
                text.append("- ").append(message(language, "emptySection")).append('\n');
            text.append('\n');
        }
        text.append("## ").append(message(language, "sources")).append('\n');
        for (OperatingReportSnapshot.SourceReceipt source : snapshot.sources()) {
            text.append("- ").append(message(language, "sourceLine",
                    label(known(language, sourceName(source.endpoint()))),
                    label(OperatingReportOutputText.sourceBasis(source.basis(), language)), label(source.fetchedAt()))).append('\n');
        }
        text.append('\n');
        if (canViewPrices) {
            text.append(message(language, "findings"));
            Map<String, OperatingReportSnapshot.Metric> metrics = metricsById(snapshot);
            boolean any = false;
            if (snapshot.insights() != null) for (var insight : snapshot.insights()) {
                if (insight.kind() == OperatingReportSnapshot.InsightKind.NARRATIVE) {
                    if (!supported(insight, snapshot, metrics)) continue;
                    var filled = fillNarrative(insight.text(), metrics);
                    if (filled.isPresent()) { text.append("- ").append(label(filled.get())).append('\n'); any = true; }
                    continue;
                }
                var metric = metrics.get(insight.metricId());
                if (metric == null) continue;
                any = true;
                text.append("- ").append(label(OperatingReportOutputText.metricLabel(metric, language)))
                        .append(message(language, "colon"));
                text.append(OperatingReportOutputText.reason(insight.kind(), language));
                if (!com.cretas.aims.i18n.SupportedLocale.DEFAULT.equals(language)) text.append(' ');
                text.append(OperatingReportOutputText.action(insight.action(), language)).append('\n');
            }
            var orders = metrics.get("sales.orders");
            if (orders != null && orders.value() != null && orders.value().signum() == 0) {
                String notice = message(language, "zeroPeriod");
                text.append(notice.formatted(snapshot.periodStart(), snapshot.periodEnd()));
                any = true;
            }
            if (!any) text.append(message(language, "noFindings"));
            if (snapshot.omittedConclusions() != null)
                text.append('\n').append(message(language, "omittedConclusions", snapshot.omittedConclusions()));
            appendFollowUp(text, snapshot, metrics);
        } else text.append(message(language, "priceMask"));
        return text.toString();
    }

    /** 模型常把 JSON 包在 ``` 围栏 (带不带 json 标记都有) 或前后加一句说明: 取第一个 { 到最后一个 } 之间; 内容仍须通过全部结构与指标校验。 */
    static String extractJson(String raw) {
        String s = raw == null ? "" : raw.trim();
        int a = s.indexOf('{'), b = s.lastIndexOf('}');
        return a >= 0 && b > a ? s.substring(a, b + 1) : s;
    }

    static final String NO_DATA_NOTICE = "所选期间内没有销售订单，下面各项销售数字为 0 属于业务本身为零，并非数据丢失。建议换一个有订单的日期或月份重新生成。";

    static boolean noOrders(OperatingReportSnapshot snapshot) {
        var orders = metricsById(snapshot).get("sales.orders");
        return orders != null && orders.value() != null && orders.value().signum() == 0;
    }

    /** 列表预览用的一句话摘要: 全 0 期间给明确提示, 否则取首条可显示的业务结论; 没有返回 null 由调用方回退。 */
    public String previewLine(OperatingReportSnapshot snapshot) {
        return previewLine(snapshot, RequestLocaleContext.currentLanguage());
    }

    String previewLine(OperatingReportSnapshot snapshot, String previewLanguage) {
        if (snapshot.status() != OperatingReportSnapshot.Status.SUCCESS || snapshot.sections() == null) return null;
        if (noOrders(snapshot)) return message(previewLanguage, "zeroPreview");
        var metrics = metricsById(snapshot);
        if (snapshot.insights() != null) for (var insight : snapshot.insights())
            if (insight.kind() == OperatingReportSnapshot.InsightKind.NARRATIVE) {
                if (!supported(insight, snapshot, metrics)) continue;
                var filled = fillNarrative(insight.text(), metrics);
                if (filled.isPresent()) return filled.get();
            }
        return null;
    }

    /** 跟进分析: 由已校验的解读动作汇总, 每条说清跟进什么; 没有可跟进项就如实写明。 */
    private void appendFollowUp(StringBuilder text, OperatingReportSnapshot snapshot, Map<String, OperatingReportSnapshot.Metric> metrics) {
        String language = RequestLocaleContext.currentLanguage();
        java.util.LinkedHashSet<String> items = new java.util.LinkedHashSet<>();
        if (snapshot.insights() != null) for (var insight : snapshot.insights()) {
            if (insight.kind() == OperatingReportSnapshot.InsightKind.NARRATIVE || insight.action() == null) continue;
            var metric = metrics.get(insight.metricId());
            items.add((metric == null ? "" : label(OperatingReportOutputText.metricLabel(metric, language))
                    + message(language, "colon")) + actionText(insight.action()));
        }
        items.addAll(signalGaps(metrics));
        text.append(message(language, "followUp"));
        if (items.isEmpty()) text.append(message(language, "noFollowUp"));
        else for (String item : items) text.append("- ").append(item).append('\n');
    }

    private static java.math.BigDecimal val(Map<String, OperatingReportSnapshot.Metric> metrics, String id) {
        var m = metrics.get(id);
        return m == null ? null : m.value();
    }

    private static java.math.BigDecimal positive(Map<String, OperatingReportSnapshot.Metric> metrics, String id) {
        var v = val(metrics, id);
        return v != null && v.signum() > 0 ? v : null;
    }

    /** 跟进分析的缺口信号: 只读报告已算出的指标 (逾期应收 / 成本缺失 / 业务员与地址缺口 / 负毛利产品), 不新造数字; 没有信号返回空。 */
    static java.util.List<String> signalGaps(Map<String, OperatingReportSnapshot.Metric> metrics) {
        String language = RequestLocaleContext.currentLanguage();
        java.util.List<String> out = new java.util.ArrayList<>();
        java.math.BigDecimal overdue = null;
        for (String b : new String[]{"days1_30", "days31_60", "days61_90", "days91_120", "days120plus"}) {
            var v = val(metrics, "aging." + b);
            if (v != null) overdue = overdue == null ? v : overdue.add(v);
        }
        if (overdue != null && overdue.signum() > 0) {
            var over90 = positive(metrics, "aging.over90");
            String total = message(language, "overdue").formatted(display(overdue, "元"));
            String older = over90 == null ? "" : message(language, "olderOverdue").formatted(display(over90, "元"));
            out.add(total + older + message(language, "clauseEnd") + actionText(OperatingReportSnapshot.Action.FOLLOW_UP_COLLECTION));
        }
        var cost = metrics.get("margin.cost");
        if (cost != null && cost.value() == null && !COST_HIDDEN.equals(cost.missingReason())
                && !PROCESS_SECRET_MASK.equals(cost.missingReason()) && !CO_PRODUCT_MASK.equals(cost.missingReason())) {
            out.add(message(language, "costMissing")
                    + actionText(OperatingReportSnapshot.Action.VERIFY_COST));
        } else if (cost != null && cost.coverage() != null && cost.coverage().compareTo(java.math.BigDecimal.ONE) < 0) {
            String coverage = cost.coverage().movePointRight(2).setScale(1, java.math.RoundingMode.HALF_UP)
                    .stripTrailingZeros().toPlainString();
            out.add(message(language, "costPartial")
                    .formatted(coverage) + actionText(OperatingReportSnapshot.Action.VERIFY_COST));
        }
        var unassigned = positive(metrics, "salesperson.unassigned");
        var unassignedOrders = positive(metrics, "sales.unassigned");
        if (unassigned != null || unassignedOrders != null) {
            String orders = unassignedOrders == null ? "" : message(language, "unassignedOrders")
                    .formatted(display(unassignedOrders, "单"));
            String sales = unassigned == null ? "" : (orders.isEmpty() ? "" : message(language, "comma"))
                    + message(language, "unassignedSales")
                    .formatted(display(unassigned, "元"));
            out.add(message(language, "unassignedGap")
                    + orders + sales + message(language, "clauseEnd") + actionText(OperatingReportSnapshot.Action.VERIFY_SALESPERSON));
        }
        var noAddress = positive(metrics, "province.noAddress");
        var unrecognized = positive(metrics, "province.unrecognized");
        if (noAddress != null || unrecognized != null) {
            String missing = noAddress == null ? "" : message(language, "noAddressSales")
                    .formatted(display(noAddress, "元"));
            String unknown = unrecognized == null ? "" : (missing.isEmpty() ? "" : message(language, "comma"))
                    + message(language, "unknownRegion").formatted(display(unrecognized, "元"));
            out.add(message(language, "regionGap")
                    + missing + unknown + message(language, "clauseEnd") + actionText(OperatingReportSnapshot.Action.VERIFY_ADDRESS));
        }
        java.util.LinkedHashSet<String> negative = new java.util.LinkedHashSet<>();
        for (var m : metrics.values()) {
            if (m.id() != null && (m.id().startsWith("marginLow.") || m.id().startsWith("marginHigh.")) && m.id().endsWith(".rate")
                    && m.value() != null && m.value().signum() < 0)
                negative.add(OperatingReportOutputText.metricLabel(m, language) + " " + display(m.value(), "%") + "%");
        }
        if (!negative.isEmpty()) out.add(message(language, "negativeMargin") + String.join(message(language, "listSeparator"), negative)
                + message(language, "clauseEnd") + actionText(OperatingReportSnapshot.Action.REVIEW_PROFIT));
        return out;
    }

    private static String actionText(OperatingReportSnapshot.Action action) {
        return OperatingReportOutputText.action(action, RequestLocaleContext.currentLanguage());
    }

    /** 取数来源的业务名称 (原为接口路径等开发口径)。 */
    static String sourceName(String endpoint) {
        String e = endpoint == null ? "" : endpoint;
        if (e.contains("regional-comparison")) return "地区销售对比";
        if (e.contains("salesperson-performance")) return "业务员销售业绩";
        if (e.contains("gross-margin")) return "产品毛利分析";
        if (e.contains("ar-ap/aging")) return "应收账龄";
        if (e.contains("income-statement")) return "利润表";
        if (e.contains("stock-summary")) return "库存汇总";
        return "经营数据";
    }

    public OperatingReportSnapshot.Failure failure(OperatingReportSnapshot snapshot) {
        return snapshot.failure() == null ? OperatingReportSnapshot.Failure.GENERATION_FAILED : snapshot.failure();
    }

    String failureReason(OperatingReportSnapshot snapshot, String language) {
        return message(language, "failure." + failure(snapshot).name());
    }

    private String label(String text) {
        return text == null ? message(RequestLocaleContext.currentLanguage(), "unknownCoverage") : escape(text);
    }

    private static String escape(String text) {
        return text.replaceAll("[\\r\\n\\t]", " ")
                .replace("<", "&lt;").replace(">", "&gt;").replace("#", "\\#");
    }
}
