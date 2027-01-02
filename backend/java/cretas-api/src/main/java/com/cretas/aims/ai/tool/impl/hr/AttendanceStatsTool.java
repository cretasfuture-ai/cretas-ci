package com.cretas.aims.ai.tool.impl.hr;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.service.TimeClockService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.util.*;

/**
 * 考勤统计工具
 *
 * 获取考勤统计数据，包括出勤率、平均工作时长、迟到率等指标。
 * 作为查询类Tool，无必需参数。
 *
 * Intent Code: ATTENDANCE_STATS
 *
 * @author Cretas Team
 * @version 1.0.0
 * @since 2026-01-07
 */
@Slf4j
@Component
public class AttendanceStatsTool extends AbstractBusinessTool {

    @Autowired
    private TimeClockService timeClockService;

    @Override
    public String getToolName() {
        return "attendance_stats";
    }

    @Override
    public String getDescription() {
        return "获取考勤统计数据。查看出勤率、迟到率、平均工作时长等关键指标，支持按用户、部门、时间段统计。" +
                "适用场景：查看整体考勤情况、生成考勤报表、分析出勤趋势。";
    }

    @Override
    public Map<String, Object> getParametersSchema() {
        Map<String, Object> schema = new HashMap<>();
        schema.put("type", "object");

        Map<String, Object> properties = new HashMap<>();

        // userId: 用户ID（可选）
        Map<String, Object> userId = new HashMap<>();
        userId.put("type", "string");
        userId.put("description", "用户ID，不传则统计全体员工");
        properties.put("userId", userId);

        // departmentId: 部门ID（可选）
        Map<String, Object> departmentId = new HashMap<>();
        departmentId.put("type", "string");
        departmentId.put("description", "部门ID，不传则统计全部部门");
        properties.put("departmentId", departmentId);

        // period: 统计周期（可选）
        Map<String, Object> period = new HashMap<>();
        period.put("type", "string");
        period.put("description", "统计周期");
        period.put("enum", Arrays.asList(
                "TODAY",      // 今日
                "WEEK",       // 本周
                "MONTH",      // 本月
                "QUARTER",    // 本季度
                "YEAR",       // 本年
                "CUSTOM"      // 自定义（需指定startDate和endDate）
        ));
        period.put("default", "MONTH");
        properties.put("period", period);

        // startDate: 开始日期（可选，period为CUSTOM时使用）
        Map<String, Object> startDate = new HashMap<>();
        startDate.put("type", "string");
        startDate.put("description", "开始日期，格式：YYYY-MM-DD");
        startDate.put("format", "date");
        properties.put("startDate", startDate);

        // endDate: 结束日期（可选，period为CUSTOM时使用）
        Map<String, Object> endDate = new HashMap<>();
        endDate.put("type", "string");
        endDate.put("description", "结束日期，格式：YYYY-MM-DD");
        endDate.put("format", "date");
        properties.put("endDate", endDate);

        schema.put("properties", properties);
        schema.put("required", Collections.emptyList());

        return schema;
    }

    @Override
    protected List<String> getRequiredParameters() {
        return Collections.emptyList();
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId, Map<String, Object> params, Map<String, Object> context) throws Exception {
        String userIdParam = getString(params, "userId");
        Long userId = (userIdParam != null && !userIdParam.isEmpty())
                ? Long.parseLong(userIdParam) : getLong(context, "userId");

        String period = getString(params, "period", "MONTH");
        String startDateStr = getString(params, "startDate");
        String endDateStr = getString(params, "endDate");

        LocalDate now = LocalDate.now();
        LocalDate startDate;
        LocalDate endDate = now;

        if ("CUSTOM".equals(period) && startDateStr != null && !startDateStr.isEmpty()) {
            startDate = LocalDate.parse(startDateStr);
            if (endDateStr != null && !endDateStr.isEmpty()) {
                endDate = LocalDate.parse(endDateStr);
            }
        } else {
            DateRange range = calculateDateRange(period, now);
            startDate = range.start;
            endDate = range.end;
        }

        try {
            Map<String, Object> stats;
            if (userIdParam != null && !userIdParam.isEmpty()) {
                stats = timeClockService.getAttendanceStatistics(factoryId, userId, startDate, endDate);
            } else {
                stats = timeClockService.getAllEmployeesAttendanceStatistics(factoryId, startDate, endDate);
            }
            log.info("查询考勤统计: factoryId={}, period={}, userId={}", factoryId, period, userId);
            // 2026-07-24 修: "查询成功"是通用占位, 前端只见四个字无内容 (工厂 AI
            // 验收标定发现)。汇总关键数字进 message, 数据仍完整挂 data。
            return buildSimpleResult(buildAttendanceSummary(stats, startDate, endDate), stats);
        } catch (Exception e) {
            log.error("查询考勤统计失败: factoryId={}, period={}", factoryId, period, e);
            throw e;
        }
    }

    /**
     * 根据统计周期计算日期范围
     */
    private DateRange calculateDateRange(String period, LocalDate now) {
        LocalDate start;
        LocalDate end = now;

        switch (period) {
            case "TODAY":
                start = now;
                break;
            case "WEEK":
                start = now.minusDays(now.getDayOfWeek().getValue() - 1);
                break;
            case "MONTH":
                start = now.withDayOfMonth(1);
                break;
            case "QUARTER":
                int currentQuarter = (now.getMonthValue() - 1) / 3;
                start = now.withMonth(currentQuarter * 3 + 1).withDayOfMonth(1);
                break;
            case "YEAR":
                start = now.withDayOfYear(1);
                break;
            default:
                start = now.withDayOfMonth(1);
        }

        return new DateRange(start, end);
    }

    /**
     * 汇总考勤关键数字为可读 message (占位符"查询成功"修复, 2026-07-24)。
     * 字段缺失时逐项跳过 — 单人/全员两种 stats 形状都兼容。
     */
    private String buildAttendanceSummary(Map<String, Object> stats,
                                          java.time.LocalDate startDate,
                                          java.time.LocalDate endDate) {
        if (stats == null || stats.isEmpty()) {
            return "该时段没有考勤记录。";
        }
        List<String> clauses = new ArrayList<>();

        // 全员统计形状 (TimeClockServiceImpl.getAllEmployeesAttendanceStatistics)
        Object totalEmployees = stats.get("totalEmployees");
        if (totalEmployees != null) {
            clauses.add("在册 " + totalEmployees + " 人");
        }
        Object totalRecords = stats.get("totalRecords");
        Object normalCount = stats.get("normalCount");
        Object lateCount = stats.get("lateCount");
        Object earlyLeaveCount = stats.get("earlyLeaveCount");
        Object absentCount = stats.get("absentCount");
        boolean hasCountBreakdown = normalCount != null || lateCount != null
                || earlyLeaveCount != null || absentCount != null;
        if (totalRecords != null) {
            StringBuilder recordClause = new StringBuilder("打卡 ").append(totalRecords).append(" 次");
            if (hasCountBreakdown) {
                recordClause.append(" (正常 ").append(normalCount != null ? normalCount : 0)
                        .append(", 迟到 ").append(lateCount != null ? lateCount : 0)
                        .append(", 早退 ").append(earlyLeaveCount != null ? earlyLeaveCount : 0)
                        .append(", 缺勤 ").append(absentCount != null ? absentCount : 0)
                        .append(")");
            }
            clauses.add(recordClause.toString());
        } else if (hasCountBreakdown) {
            clauses.add("正常 " + (normalCount != null ? normalCount : 0)
                    + ", 迟到 " + (lateCount != null ? lateCount : 0)
                    + ", 早退 " + (earlyLeaveCount != null ? earlyLeaveCount : 0)
                    + ", 缺勤 " + (absentCount != null ? absentCount : 0));
        }

        // 单人统计形状 (TimeClockServiceImpl.getAttendanceStatistics)
        Object totalDays = stats.get("totalDays");
        Object expectedDays = stats.get("expectedDays");
        Object normalDays = stats.get("normalDays");
        Object lateDays = stats.get("lateDays");
        Object earlyLeaveDays = stats.get("earlyLeaveDays");
        Object absentDays = stats.get("absentDays");
        boolean hasDaysBreakdown = normalDays != null || lateDays != null
                || earlyLeaveDays != null || absentDays != null;
        if (totalDays != null) {
            StringBuilder dayClause = new StringBuilder("出勤 ").append(totalDays);
            if (expectedDays != null) {
                dayClause.append("/").append(expectedDays);
            }
            dayClause.append(" 天");
            if (hasDaysBreakdown) {
                dayClause.append(" (正常 ").append(normalDays != null ? normalDays : 0)
                        .append(", 迟到 ").append(lateDays != null ? lateDays : 0)
                        .append(", 早退 ").append(earlyLeaveDays != null ? earlyLeaveDays : 0)
                        .append(", 缺勤 ").append(absentDays != null ? absentDays : 0)
                        .append(")");
            }
            clauses.add(dayClause.toString());
        } else if (hasDaysBreakdown) {
            clauses.add("正常 " + (normalDays != null ? normalDays : 0)
                    + ", 迟到 " + (lateDays != null ? lateDays : 0)
                    + ", 早退 " + (earlyLeaveDays != null ? earlyLeaveDays : 0)
                    + ", 缺勤 " + (absentDays != null ? absentDays : 0));
        }
        Object totalWorkHours = stats.get("totalWorkHours");
        if (totalWorkHours instanceof Number) {
            clauses.add(String.format("工时 %.1f 小时", ((Number) totalWorkHours).doubleValue()));
        }

        // 两种形状共有的出勤率
        Object rate = stats.get("attendanceRate");
        if (rate instanceof Number) {
            clauses.add(String.format("出勤率 %.1f%%", ((Number) rate).doubleValue()));
        }

        String header = "考勤统计 (" + startDate + " 至 " + endDate + ")";
        return clauses.isEmpty() ? header : header + ": " + String.join(", ", clauses);
    }

    private static class DateRange {
        final LocalDate start;
        final LocalDate end;

        DateRange(LocalDate start, LocalDate end) {
            this.start = start;
            this.end = end;
        }
    }

    @Override
    protected String getParameterQuestion(String paramName) {
        Map<String, String> questions = Map.of(
            "userId", "请问您要查看哪位员工的考勤统计？",
            "departmentId", "请问查看哪个部门的考勤统计？",
            "period", "请问查看哪个时间段的统计？（今日/本周/本月/本季度/本年）",
            "startDate", "请问从哪一天开始统计？",
            "endDate", "请问统计到哪一天为止？"
        );
        return questions.getOrDefault(paramName, super.getParameterQuestion(paramName));
    }

    @Override
    protected String getParameterDisplayName(String paramName) {
        Map<String, String> displayNames = Map.of(
            "userId", "用户ID",
            "departmentId", "部门ID",
            "period", "统计周期",
            "startDate", "开始日期",
            "endDate", "结束日期"
        );
        return displayNames.getOrDefault(paramName, super.getParameterDisplayName(paramName));
    }

    /** spec §8.2 只读查询, 无副作用 */
    @Override
    public AccessMode getAccessMode() {
        return AccessMode.READ;
    }

    /**
     * S6 gated-data rule (2026-10-29): the AI / Skill path admits exactly who the direct API admits
     * for the same data; pinned by GatedDataToolAiPathPermissionTest.
     */
    @Override
    public java.util.Set<String> getRequiredPermissions() {
        return java.util.Set.of("hr:read", "hr:read_write");
    }
}
