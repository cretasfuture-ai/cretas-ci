package com.cretas.aims.ai.tool.impl.report;

import com.cretas.aims.ai.tool.TimeRangeFilter;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.cretas.aims.repository.ProductionReportRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

class EfficiencyComparisonToolNoticeContractTest {
    private final EfficiencyComparisonTool tool = new EfficiencyComparisonTool();
    private final Map<String, Object> params = Map.of(
            "period", "week", TimeRangeFilter.SAID, "2026-12-14~2026-12-20");

    @ParameterizedTest
    @CsvSource({"zh-CN,本期和上期,工人排名仅统计本期", "en-US,current and previous periods,current period only",
            "it-IT,periodo corrente e quello precedente,solo il periodo corrente"})
    void weeklyComparisonExplainsPeriodCoverage(String language, String comparison, String ranking) throws Exception {
        try (var ignored = RequestLocaleContext.bind(language)) {
            ReflectionTestUtils.setField(tool, "reportRepository", mock(ProductionReportRepository.class));
            var result = tool.doExecute("test", params, Map.of());
            assertThat(result).containsEntry("period", "week").containsKeys("periodComparison", "workerRanking");
            var annotated = TimeRangeFilter.annotate(tool.getParametersSchema(), params, result);
            assertThat(annotated).doesNotContainKey(TimeRangeFilter.APPLIED);
            assertThat(TimeRangeFilter.notAppliedNotice(annotated))
                    .contains(comparison, ranking, "2026-12-14", "2026-12-20")
                    .doesNotContain("不限时间", "不能按时间筛选");
        }
    }

    @Test
    void noNoticeWithoutRequestedDates() {
        var result = TimeRangeFilter.annotate(tool.getParametersSchema(), Map.of("period", "week"), Map.of());
        assertThat(TimeRangeFilter.notAppliedNotice(result)).isNull();
    }

    @Test
    void unsupportedToolStillWarnsAboutUnfilteredResults() {
        try (var ignored = RequestLocaleContext.bind("zh-CN")) {
            var result = TimeRangeFilter.annotate(Map.of(), params, Map.of());
            assertThat(TimeRangeFilter.notAppliedNotice(result)).contains("不限时间");
        }
    }
}
