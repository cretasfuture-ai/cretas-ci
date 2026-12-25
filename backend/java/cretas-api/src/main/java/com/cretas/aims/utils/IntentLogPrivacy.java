package com.cretas.aims.utils;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

public final class IntentLogPrivacy {
    private static final Set<String> RAW_INPUT_KEYS = Set.of(
            "userInput", "originalUserInput", "rawQuery", "query", "input");

    private IntentLogPrivacy() {}

    /** Never pass the raw question to the appender, even as a truncated prefix. */
    public static String intentInputSummary(String input) {
        if (input == null) {
            return "inputHash=null, inputLength=0";
        }
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(input.getBytes(StandardCharsets.UTF_8));
            return "inputHash=" + HexFormat.of().formatHex(hash) + ", inputLength=" + input.length();
        } catch (NoSuchAlgorithmException unavailable) {
            return "inputHash=unavailable, inputLength=" + input.length();
        }
    }

    /** Redacts raw user-query values inside tool parameter maps before logging (B847). */
    public static Map<String, Object> safeParamsSummary(Map<String, ?> params) {
        if (params == null || params.isEmpty()) {
            return Map.of();
        }
        Map<String, Object> safe = new LinkedHashMap<>();
        params.forEach((key, value) -> {
            if (key != null && RAW_INPUT_KEYS.contains(key)) {
                safe.put(key, intentInputSummary(value == null ? null : String.valueOf(value)));
            } else {
                safe.put(key, value);
            }
        });
        return safe;
    }
}
