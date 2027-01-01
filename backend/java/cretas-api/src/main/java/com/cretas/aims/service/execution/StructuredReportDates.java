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
            只识别用户明确指定的报表期间。用 extract_parameters 返回 periodText 和 relativePeriod。
            periodText 逐字照抄原句中的时间片段，不含业务名称。没有时间限制时填空字符串，relativePeriod 填 none。
            相对周期只选对应的枚举。明确日期或其它时间条件选 other。不要推算日期或补充默认期间。
            """;
    static final Map<String, Object> SCHEMA = Map.of(
            "type", "object", "additionalProperties", false,
            "properties", Map.of(
                    "periodText", Map.of("type", "string", "description", "时间原文，未指定时为空字符串"),
                    "relativePeriod", Map.of("type", "string",
                            "enum", List.of("none", "last_month", "this_month", "last_week", "this_week", "other"))),
            "required", List.of("periodText", "relativePeriod"));

    static DateRangeUtils.DateRange resolve(String text, LocalDate today, Map<String, Object> extracted) {
        var range = TimeRangeFilter.salesOrderCalendarRange(text, today);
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
