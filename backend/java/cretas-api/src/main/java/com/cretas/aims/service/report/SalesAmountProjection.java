package com.cretas.aims.service.report;

import com.cretas.aims.i18n.OutputMessages;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.security.PriceSensitiveContext;

import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Applies the sales-amount visibility decision to report maps without changing cost fields. */
public final class SalesAmountProjection {
    private SalesAmountProjection() {}

    /** Revenue aliases emitted by report services, including nested period summaries. */
    private static final Set<String> REVENUE_KEYS = Set.of(
            "totalRevenue", "revenue", "avgDailyRevenue", "expectedRevenue",
            "salesAmount", "averageOrderValue");
    public static final String NOTICE = "salesAmountNotice";

    public static Map<String, Object> project(Map<String, Object> source, boolean visible) {
        Map<String, Object> copy = new LinkedHashMap<>(source);
        projectChildren(copy, visible);
        return copy;
    }

    private static void projectChildren(Map<String, Object> map, boolean visible) {
        map.replaceAll((key, value) -> projectValue(value, visible));
        apply(map, visible);
    }

    private static Object projectValue(Object value, boolean visible) {
        if (value instanceof Map<?, ?> nested) {
            Map<String, Object> copy = new LinkedHashMap<>();
            nested.forEach((key, item) -> copy.put(String.valueOf(key), item));
            projectChildren(copy, visible);
            return copy;
        }
        if (value instanceof List<?> list) {
            return list.stream().map(item -> projectValue(item, visible)).toList();
        }
        return value;
    }

    public static void apply(Map<String, Object> map, boolean visible) {
        Set<String> allowed = new HashSet<>();
        boolean hidden = false;
        for (String key : REVENUE_KEYS) {
            if (!map.containsKey(key)) continue;
            if (!visible) {
                // Preserve the existing averageOrderValue shape while never exposing a numeric value.
                if ("averageOrderValue".equals(key)) map.remove(key);
                else map.put(key, null);
                hidden = true;
            } else if (map.get(key) instanceof Number) {
                allowed.add(key);
            }
        }
        if (hidden) map.put(NOTICE, notice());
        if (!allowed.isEmpty()) {
            PriceSensitiveContext.approveKeys(map, allowed);
            PriceSensitiveContext.recordVisibleKeys(allowed);
        }
    }

    public static void appendNotice(Map<String, Object> result, Map<String, Object> report) {
        if (!containsNotice(report)) return;
        Object existing = result.get("message");
        result.put("message", (existing == null ? "" : existing + "\n") + notice());
    }

    private static boolean containsNotice(Object value) {
        if (value instanceof Map<?, ?> map) {
            return map.containsKey(NOTICE) || map.values().stream().anyMatch(SalesAmountProjection::containsNotice);
        }
        return value instanceof List<?> list && list.stream().anyMatch(SalesAmountProjection::containsNotice);
    }

    public static String notice() {
        String language = RequestLocaleContext.currentLanguage();
        return switch (language) {
            case "en-US" -> OutputMessages.render("ai-output", language, "statement.hidden", "", "Sales");
            case "it-IT" -> OutputMessages.render("ai-output", language, "statement.hidden", "", "Vendite");
            default -> "当前权限下不显示销售金额";
        };
    }
}
