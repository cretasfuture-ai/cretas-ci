package com.cretas.aims.i18n;

import java.util.List;
import org.springframework.context.i18n.LocaleContextHolder;

/**
 * Resolves localized Excel sheet names and column headers from {@code i18n/export_*.properties}
 * using the current request language ({@link RequestLocaleContext#currentLanguage()}).
 *
 * <p>Under {@code zh-CN}, values match the legacy {@code @ExcelProperty} annotations verbatim so
 * Chinese exports and Excel imports remain untouched.
 */
public final class ExportHeaderLocalizer {
    public static final String BUNDLE = "export";

    private ExportHeaderLocalizer() {
    }

    private static String language() {
        return RequestLocaleContext.isBound() ? RequestLocaleContext.currentLanguage()
                : SupportedLocale.fromHeader(LocaleContextHolder.getLocale().toLanguageTag());
    }

    public static String sheetName(String prefix) {
        return sheetName(prefix, language());
    }

    public static String sheetName(String prefix, String language) {
        return OutputMessages.render(BUNDLE, language, prefix + ".sheet");
    }

    public static List<List<String>> heads(String prefix, List<String> fieldKeys) {
        return heads(prefix, fieldKeys, language());
    }

    public static List<List<String>> heads(String prefix, List<String> fieldKeys, String language) {
        return fieldKeys.stream()
                .map(key -> List.of(OutputMessages.render(BUNDLE, language, prefix + "." + key)))
                .toList();
    }
}
