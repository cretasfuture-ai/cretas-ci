package com.cretas.aims.i18n;

import com.cretas.aims.dto.smartbi.MetricResult;

/** Fixed wording for read-only chat controls and result notices. */
public final class ChatReadMessages {
    private ChatReadMessages() {
    }

    public static String text(String key, Object... args) {
        return OutputMessages.render("chat-read", RequestLocaleContext.currentLanguage(), key, args);
    }

    /** Unit suffixes include their locale-specific spacing. Preserve custom units verbatim. */
    public static String unitSuffix(String unit) {
        if (unit == null) return "";
        String language = RequestLocaleContext.currentLanguage();
        String key = "unit." + unit;
        return !SupportedLocale.DEFAULT.equals(language) && OutputMessages.has("operating-report", language, key)
                ? OutputMessages.render("operating-report", language, key) : unit;
    }

    public static String profitCoverageNotice(MetricResult grossProfit) {
        var costOnlyPeriods = grossProfit.getCostOnlyPeriods();
        if (costOnlyPeriods == null || costOnlyPeriods.isEmpty()) {
            return grossProfit.getValue() == null ? text("finance.profitUnavailable") : null;
        }
        String months = String.join(", ", costOnlyPeriods);
        return grossProfit.getValue() == null
                ? text("finance.profitUnavailable") + " " + text("finance.costOnlyPeriods", months)
                : text("finance.partialGrossProfit", grossProfit.getValue().toPlainString())
                        + " " + text("finance.costOnlyPeriods", months);
    }
}
