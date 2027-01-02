package com.cretas.aims.ai.tool.impl.hr;

import com.cretas.aims.service.TimeClockService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDate;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;

/**
 * Contract tests for {@link AttendanceStatsTool} summary formatting across both
 * {@link TimeClockService#getAllEmployeesAttendanceStatistics} and
 * {@link TimeClockService#getAttendanceStatistics} shapes (B193 fix).
 */
@ExtendWith(MockitoExtension.class)
@DisplayName("AttendanceStatsTool: 全员/单人/空记录考勤汇总格式")
class AttendanceStatsToolContractTest {

    private static final String FACTORY_ID = "F006";
    private static final LocalDate SUNDAY_DATE = LocalDate.of(2027, 1, 3);
    private static final Map<String, Object> CONTEXT = Map.of("userId", 1L);

    @InjectMocks
    private AttendanceStatsTool tool;

    @Mock
    private TimeClockService timeClockService;

    private Map<String, Object> baseParams;

    @BeforeEach
    void setUp() {
        baseParams = new HashMap<>();
        baseParams.put("period", "CUSTOM");
        baseParams.put("startDate", SUNDAY_DATE.toString());
        baseParams.put("endDate", SUNDAY_DATE.toString());
    }

    @Test
    @DisplayName("全员零记录日 (2027-01-03): 输出干净完整, 不含 ': , ' 或尾随空格")
    void allEmployeesZeroRecordDay() throws Exception {
        Map<String, Object> stats = new HashMap<>();
        stats.put("totalEmployees", 10L);
        stats.put("totalRecords", 0);
        stats.put("normalCount", 0);
        stats.put("lateCount", 0);
        stats.put("earlyLeaveCount", 0);
        stats.put("absentCount", 0);
        stats.put("workDays", 0L);
        stats.put("attendanceRate", 0.0);
        stats.put("departmentBreakdown", List.of());

        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), eq(SUNDAY_DATE), eq(SUNDAY_DATE)))
                .thenReturn(stats);

        Map<String, Object> result = tool.doExecute(FACTORY_ID, baseParams, CONTEXT);
        String message = String.valueOf(result.get("message"));

        assertThat(message)
                .isEqualTo("考勤统计 (2027-01-03 至 2027-01-03): 在册 10 人, 打卡 0 次 (正常 0, 迟到 0, 早退 0, 缺勤 0), 出勤率 0.0%")
                .doesNotContain(": , ")
                .doesNotContain(", , ")
                .isEqualTo(message.trim());
    }

    @Test
    @DisplayName("全员常规工作日: 展示在册/打卡明细与出勤率")
    void allEmployeesNormalWorkday() throws Exception {
        LocalDate start = LocalDate.of(2027, 1, 4);
        baseParams.put("startDate", start.toString());
        baseParams.put("endDate", start.toString());

        Map<String, Object> stats = new HashMap<>();
        stats.put("totalEmployees", 12L);
        stats.put("totalRecords", 10);
        stats.put("normalCount", 8);
        stats.put("lateCount", 1);
        stats.put("earlyLeaveCount", 1);
        stats.put("absentCount", 2);
        stats.put("attendanceRate", 83.333);

        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), eq(start), eq(start)))
                .thenReturn(stats);

        Map<String, Object> result = tool.doExecute(FACTORY_ID, baseParams, CONTEXT);
        String message = String.valueOf(result.get("message"));

        assertThat(message)
                .isEqualTo("考勤统计 (2027-01-04 至 2027-01-04): 在册 12 人, 打卡 10 次 (正常 8, 迟到 1, 早退 1, 缺勤 2), 出勤率 83.3%")
                .doesNotContain(": , ");
    }

    @Test
    @DisplayName("单人统计形状 (*Days + totalWorkHours): 正确读取单人键, 不再退化为 ': , 出勤率'")
    void singleUserStatsShape() throws Exception {
        baseParams.put("userId", "42");
        LocalDate start = LocalDate.of(2027, 1, 4);
        LocalDate end = LocalDate.of(2027, 1, 8);
        baseParams.put("startDate", start.toString());
        baseParams.put("endDate", end.toString());

        Map<String, Object> stats = new HashMap<>();
        stats.put("totalDays", 4);
        stats.put("expectedDays", 5L);
        stats.put("normalDays", 3);
        stats.put("lateDays", 1);
        stats.put("earlyLeaveDays", 0);
        stats.put("absentDays", 1);
        stats.put("totalWorkMinutes", 1920);
        stats.put("totalWorkHours", 32.0);
        stats.put("totalOvertimeMinutes", 60);
        stats.put("totalOvertimeHours", 1.0);
        stats.put("attendanceRate", 80.0);

        when(timeClockService.getAttendanceStatistics(eq(FACTORY_ID), eq(42L), eq(start), eq(end)))
                .thenReturn(stats);

        Map<String, Object> result = tool.doExecute(FACTORY_ID, baseParams, CONTEXT);
        String message = String.valueOf(result.get("message"));

        assertThat(message)
                .isEqualTo("考勤统计 (2027-01-04 至 2027-01-08): 出勤 4/5 天 (正常 3, 迟到 1, 早退 0, 缺勤 1), 工时 32.0 小时, 出勤率 80.0%")
                .doesNotContain(": , ")
                .isEqualTo(message.trim());
    }

    @Test
    @DisplayName("稀疏 stats (仅有 attendanceRate): 不再输出 ': , ' 或尾随空格")
    void sparseRateOnlyStats() throws Exception {
        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), any(), any()))
                .thenReturn(Map.of("attendanceRate", 0.0));

        Map<String, Object> result = tool.doExecute(FACTORY_ID, baseParams, CONTEXT);
        String message = String.valueOf(result.get("message"));

        assertThat(message)
                .isEqualTo("考勤统计 (2027-01-03 至 2027-01-03): 出勤率 0.0%")
                .doesNotContain(": , ")
                .isEqualTo(message.trim());
    }

    @Test
    @DisplayName("部分字段 stats (totalEmployees + attendanceRate 无 totalRecords): 不出现双逗号")
    void partialStatsNoDoubleComma() throws Exception {
        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), any(), any()))
                .thenReturn(Map.of("totalEmployees", 10L, "attendanceRate", 0.0));

        Map<String, Object> result = tool.doExecute(FACTORY_ID, baseParams, CONTEXT);
        String message = String.valueOf(result.get("message"));

        assertThat(message)
                .isEqualTo("考勤统计 (2027-01-03 至 2027-01-03): 在册 10 人, 出勤率 0.0%")
                .doesNotContain(", , ");
    }

    @Test
    @DisplayName("空 Map 或 null stats 返回无考勤记录提示")
    void emptyAndNullStats() throws Exception {
        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), any(), any()))
                .thenReturn(Map.of());
        assertThat(tool.doExecute(FACTORY_ID, baseParams, CONTEXT).get("message"))
                .isEqualTo("该时段没有考勤记录。");

        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), any(), any()))
                .thenReturn(null);
        assertThat(tool.doExecute(FACTORY_ID, baseParams, CONTEXT).get("message"))
                .isEqualTo("该时段没有考勤记录。");
    }

    @Test
    @DisplayName("非空但无已识别字段时不输出尾随冒号或空格")
    void unrecognizedKeysNoTrailingColon() throws Exception {
        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), any(), any()))
                .thenReturn(Map.of("groupingBasis", "department"));

        Map<String, Object> result = tool.doExecute(FACTORY_ID, baseParams, CONTEXT);
        assertThat(String.valueOf(result.get("message")))
                .isEqualTo("考勤统计 (2027-01-03 至 2027-01-03)");
    }

    @Test
    @DisplayName("B193: context 为空 (缺少 userId) 时不触发拆箱 NullPointerException")
    void emptyContextDoesNotThrowUnboxingNpe() throws Exception {
        when(timeClockService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), eq(SUNDAY_DATE), eq(SUNDAY_DATE)))
                .thenReturn(Map.of("totalEmployees", 10L, "attendanceRate", 0.0));

        Map<String, Object> result = tool.doExecute(FACTORY_ID, baseParams, Collections.emptyMap());
        assertThat(String.valueOf(result.get("message")))
                .isEqualTo("考勤统计 (2027-01-03 至 2027-01-03): 在册 10 人, 出勤率 0.0%");
    }
}
