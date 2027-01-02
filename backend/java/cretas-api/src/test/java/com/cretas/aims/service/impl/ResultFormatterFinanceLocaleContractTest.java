package com.cretas.aims.service.impl;

import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.i18n.RequestLocaleContext;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class ResultFormatterFinanceLocaleContractTest {

    @Test
    void formatFinanceReportPreservesZhAndLocalizesEnAndItWithoutCjk() {
        var formatter = new ResultFormatterServiceImpl();
        Map<String, Object> payload = Map.of(
                "reportType", "FINANCE",
                "period", "month",
                "data", Map.of(
                        "totalRevenue", new BigDecimal("12345.67"),
                        "totalProfit", new BigDecimal("2345.67"),
                        "profitMargin", 19.0,
                        "materialCost", new BigDecimal("5000.00"),
                        "laborCost", new BigDecimal("3000.00"),
                        "equipmentCost", new BigDecimal("1500.00"),
                        "otherCost", new BigDecimal("500.00")
                )
        );
        var response = IntentExecuteResponse.builder()
                .intentCode("REPORT_FINANCE")
                .intentCategory("REPORT")
                .resultData(payload)
                .build();

        try (var ignored = RequestLocaleContext.bind("zh-CN")) {
            String zh = formatter.format(response);
            assertThat(zh).contains(
                    "财务报告",
                    "总收入: ¥12,345.67",
                    "净利润: ¥2,345.67",
                    "利润率: 19.00%",
                    "成本构成:",
                    "材料¥5,000.00",
                    "人工¥3,000.00",
                    "设备¥1,500.00",
                    "其他¥500.00"
            );
        }

        try (var ignored = RequestLocaleContext.bind("en-US")) {
            String en = formatter.format(response);
            assertThat(en).contains(
                    "Financial report",
                    "Total revenue: ¥12,345.67",
                    "Net profit: ¥2,345.67",
                    "Profit margin: 19.00%",
                    "Cost breakdown:",
                    "Materials ¥5,000.00",
                    "Labor ¥3,000.00",
                    "Equipment ¥1,500.00",
                    "Other ¥500.00"
            ).doesNotContainPattern("\\p{IsHan}");
        }

        try (var ignored = RequestLocaleContext.bind("it-IT")) {
            String it = formatter.format(response);
            assertThat(it).contains(
                    "Report finanziario",
                    "Ricavi totali: ¥12,345.67",
                    "Utile netto: ¥2,345.67",
                    "Margine di profitto: 19.00%",
                    "Composizione dei costi:",
                    "Materiali ¥5,000.00",
                    "Manodopera ¥3,000.00",
                    "Attrezzature ¥1,500.00",
                    "Altro ¥500.00"
            ).doesNotContainPattern("\\p{IsHan}");
        }
    }
}
