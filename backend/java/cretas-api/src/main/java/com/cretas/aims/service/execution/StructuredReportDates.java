package com.cretas.aims.service.execution;

import com.cretas.aims.ai.tool.TimeRangeFilter;
import com.cretas.aims.util.DateRangeUtils;

import java.time.DateTimeException;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Resolve dates after report selection. Generated calendar bounds are never evidence. */
final class StructuredReportDates {
    private StructuredReportDates() {}

    static final Set<String> KEYS = Set.of("period", "startDate", "endDate");
    static final String PROMPT = """
            提取报表的时间范围，必须调用 extract_parameters。先在原句找时间原文，逐字复制到 periodText，保留修饰语，不要改写、换算或推算年月日。再标注 relativePeriod。
            last_month 表示前一个自然月，this_month 表示当前自然月，last_week 表示前一周，this_week 表示本周。
            other 表示明确日期、指定区间或其它时间条件。明确要求全历史、不限起止也属于 other，必须摘录时间原文。
            只有完全没提到时间，才返回 periodText="" 和 relativePeriod="none"。
            示例：“统计上一整个自然月的毛利” → {"periodText":"上一整个自然月","relativePeriod":"last_month"}。
            “查询历年以来的毛利” → {"periodText":"历年以来","relativePeriod":"other"}。“销售毛利多少” → {"periodText":"","relativePeriod":"none"}。
            """;
    static final Map<String, Object> SCHEMA = Map.of(
            "type", "object", "additionalProperties", false,
            "properties", Map.of(
                    "periodText", Map.of("type", "string", "description", "时间原文，未指定时为空字符串"),
                    "relativePeriod", Map.of("type", "string",
                            "description", "前一自然月 last_month，当月 this_month，上周 last_week，本周 this_week，其他时间或全部历史 other，未提时间 none",
                            "enum", List.of("none", "last_month", "this_month", "last_week", "this_week", "other"))),
            "required", List.of("periodText", "relativePeriod"));

    static DateRangeUtils.DateRange resolve(String text, LocalDate today, Map<String, Object> extracted) {
        var range = TimeRangeFilter.reportCalendarRange(text, today);
        if (range == null) range = TimeRangeFilter.orderRangeFromSentence(text, today);
        if (range != null) {
            if (range.getStartDate().isAfter(range.getEndDate())) throw new DateTimeException("Reversed period");
            return range;
        }
        // Less common wordings may only select a predefined period backed by a literal time span.
        if (!(extracted.get("periodText") instanceof String span) || span.isBlank()
                || text == null || !text.contains(span)) return null;
        String period = String.valueOf(extracted.get("relativePeriod"));
        if ("none".equals(period)) return null;
        if (!TimeRangeFilter.mentionsTime(span)) throw new DateTimeException("Unresolved period");
        LocalDate monday = today.with(java.time.DayOfWeek.MONDAY);
        LocalDate first = today.withDayOfMonth(1);
        return switch (period) {
            case "last_month" -> DateRangeUtils.range(first.minusMonths(1), first.minusDays(1));
            case "this_month" -> DateRangeUtils.range(first, today);
            case "last_week" -> DateRangeUtils.range(monday.minusWeeks(1), monday.minusDays(1));
            case "this_week" -> DateRangeUtils.range(monday, today);
            default -> throw new DateTimeException("Unresolved period");
        };
    }
}
