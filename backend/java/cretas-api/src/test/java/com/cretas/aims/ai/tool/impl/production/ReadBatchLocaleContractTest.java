package com.cretas.aims.ai.tool.impl.production;

import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.security.FactoryModuleAccess;
import com.cretas.aims.security.PriceFieldResponseAdvice;
import com.cretas.aims.service.impl.ResultFormatterServiceImpl;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.Clock;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class ReadBatchLocaleContractTest {
    @ParameterizedTest
    @ValueSource(strings = {"en-US", "it-IT", "zh-CN"})
    void productionAndMaterialKeepNumbersAndNames(String language) {
        try (var ignored = RequestLocaleContext.bind(language)) {
            var repo = mock(ProductionBatchRepository.class);
            when(repo.countVisibleCreatedBatches(eq("F006"), any(), any())).thenReturn(58L);
            when(repo.countVisibleCompletedBatches(eq("F006"), any(), any())).thenReturn(7L);
            var tool = new ProductionBatchCountTool(repo, mock(FactoryModuleAccess.class), Clock.systemUTC());
            String created = count(tool, "created");
            String completed = count(tool, "completed");
            var formatter = new ResultFormatterServiceImpl();
            var prices = mock(PriceFieldResponseAdvice.class);
            ReflectionTestUtils.setField(formatter, "priceView", prices);
            when(prices.maskedViewFor(any(), eq(8L))).thenAnswer(c -> c.getArgument(0));
            when(prices.showsSpec(eq(8L), anyString())).thenReturn(true);
            var response = IntentExecuteResponse.builder().intentCode("MATERIAL_BATCH_QUERY").intentCategory("MATERIAL")
                    .status("SUCCESS").resultData(Map.of("totalElements", 291, "content", List.of(Map.of(
                            "batchNumber", "lot-甲", "materialName", "Rice米", "currentQuantity", 12.5,
                            "unit", "kg", "status", "AVAILABLE", "unitPrice", 2, "totalValue", 25)))).build();
            String rows = formatter.formatAndSet(response, 8L).getFormattedText();
            String inventory = formatter.format(IntentExecuteResponse.builder().intentCode("REPORT_INVENTORY")
                    .intentCategory("REPORT").status("SUCCESS").resultData(Map.of("totalBatches", 123,
                            "expiredBatches", 9, "totalValue", 432.25, "lowStockItems", 17)).build());
            assertThat(rows).contains("lot-甲", "Rice米", "291", "12.5kg", "¥2.00", "¥25.00");
            assertThat(inventory).contains("123", "9", "432.25", "17");
            if ("zh-CN".equals(language)) {
                assertThat(created).isEqualTo("2026-11-01 至 2026-11-30按批次创建时间统计，共 58 个生产批次。不含已取消、内部在制和软删批次。批次页全部列表包含已取消和内部在制批次。");
                assertThat(rows).isEqualTo("查询到 291 条原料记录：\n\n1. lot-甲 | Rice米 | 账面数量 12.5kg | 可用 | 单价 ¥2.00 | 金额 ¥25.00\n");
            } else {
                boolean italian = language.equals("it-IT");
                assertThat(created).contains("2026-11-01", "2026-11-30", italian ? "58 lotti" : "58 production");
                assertThat(completed).contains(italian ? "7 lotti" : "7 completed");
                assertThat(rows).contains(italian ? "Disponibile" : "Available");
                assertThat(created + completed + inventory + rows.replace("甲", "").replace("米", ""))
                        .doesNotContainPattern("\\p{IsHan}");
            }
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {"it-IT", "en-US"})
    void emptyFilteredPageStillShowsCurrentStockAndExcludedStatuses(String language) {
        try (var ignored = RequestLocaleContext.bind(language)) {
            var totals = List.of(Map.of("quantity", 36, "unit", "kg"));
            var response = IntentExecuteResponse.builder().intentCode("MATERIAL_BATCH_QUERY").intentCategory("MATERIAL")
                    .status("SUCCESS").resultData(Map.of("totalElements", 0, "queryConditions",
                            Map.of("materialName", "Rice", "startDate", "2026-12-01"),
                            "currentRemainingTotal", Map.of("complete", true, "usableOnly", true,
                                    "batchCount", 3, "byUnit", totals, "excluded",
                                    List.of(Map.of("label", "已过期", "byUnit", totals))))).build();
            assertThat(new ResultFormatterServiceImpl().format(response))
                    .contains("Rice", "2026-12-01", "36kg", language.equals("it-IT") ? "Scaduto" : "Expired")
                    .doesNotContainPattern("\\p{IsHan}");
        }
    }

    private String count(ProductionBatchCountTool tool, String axis) {
        return (String) tool.doExecute("F006", Map.of("startDate", "2026-11-01", "endDate", "2026-11-30",
                "dateField", axis), Map.of()).get("message");
    }
}
