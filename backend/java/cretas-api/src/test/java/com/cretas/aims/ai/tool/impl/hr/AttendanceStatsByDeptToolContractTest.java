package com.cretas.aims.ai.tool.impl.hr;

import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.entity.TimeClockRecord;
import com.cretas.aims.entity.User;
import com.cretas.aims.repository.TimeClockRecordRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.service.TimeClockService;
import com.cretas.aims.service.impl.TimeClockServiceImpl;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class AttendanceStatsByDeptToolContractTest {

    private static final String FACTORY_ID = "F006";
    private static final String EXPECTED_GROUPING_NOTE =
            "按部门维度汇总出勤人数（系统当前考勤主数据以部门归集，未另设独立班组字段）";

    private TimeClockRecordRepository timeClockRecordRepository;
    private UserRepository userRepository;
    private TimeClockServiceImpl timeClockService;
    private AttendanceStatsByDeptTool tool;
    private ObjectMapper objectMapper;

    @BeforeEach
    void setUp() {
        timeClockRecordRepository = mock(TimeClockRecordRepository.class);
        userRepository = mock(UserRepository.class);
        timeClockService = new TimeClockServiceImpl(timeClockRecordRepository, userRepository);
        tool = new AttendanceStatsByDeptTool();
        objectMapper = new ObjectMapper();
        ReflectionTestUtils.setField(tool, "timeClockService", timeClockService);
        ReflectionTestUtils.setField(tool, "objectMapper", objectMapper);
    }

    private User activeUser(long id, String department) {
        User u = new User();
        u.setId(id);
        u.setFactoryId(FACTORY_ID);
        u.setDepartment(department);
        u.setIsActive(true);
        return u;
    }

    private TimeClockRecord record(long userId, LocalDateTime clockIn, String attendanceStatus) {
        return TimeClockRecord.builder()
                .factoryId(FACTORY_ID)
                .userId(userId)
                .clockDate(clockIn != null ? clockIn.toLocalDate() : LocalDate.of(2027, 1, 2))
                .clockInTime(clockIn)
                .attendanceStatus(attendanceStatus)
                .build();
    }

    @Test
    @SuppressWarnings("unchecked")
    void groupsAttendanceByDepartmentWithDistinctClockedInAndUnassignedFallback() {
        LocalDate target = LocalDate.of(2027, 1, 2);
        List<User> users = List.of(
                activeUser(1L, "生产一部"),
                activeUser(2L, "生产一部"),
                activeUser(3L, "包装部"),
                activeUser(4L, "  "),
                activeUser(5L, null)
        );
        // user 1 clocked in twice -> must count as 1 distinct clockedInEmployee
        // user 2 has record with null clockInTime -> must NOT count as clocked in
        // user 4 (blank dept) clocked in late -> falls back to "未分配部门"
        List<TimeClockRecord> records = List.of(
                record(1L, target.atTime(8, 50), "NORMAL"),
                record(1L, target.atTime(13, 0), "EARLY_LEAVE"),
                record(2L, null, "ABSENT"),
                record(4L, target.atTime(9, 15), "LATE")
        );

        when(userRepository.findByFactoryIdAndIsActive(FACTORY_ID, true)).thenReturn(users);
        when(timeClockRecordRepository.findByFactoryIdAndClockDateBetween(
                eq(FACTORY_ID), eq(target.atStartOfDay()), eq(target.plusDays(1).atStartOfDay())))
                .thenReturn(records);

        Map<String, Object> stats = timeClockService.getAllEmployeesAttendanceStatistics(FACTORY_ID, target, target);

        // Preserve existing keys
        assertThat(stats).containsKeys(
                "totalRecords", "normalCount", "lateCount", "earlyLeaveCount",
                "absentCount", "totalEmployees", "workDays", "attendanceRate",
                "groupingBasis", "groupingNote", "departmentBreakdown"
        );
        assertThat(stats.get("totalRecords")).isEqualTo(4);
        assertThat(stats.get("normalCount")).isEqualTo(1);
        assertThat(stats.get("lateCount")).isEqualTo(1);
        assertThat(stats.get("earlyLeaveCount")).isEqualTo(1);
        assertThat(stats.get("totalEmployees")).isEqualTo(5L);
        assertThat(stats.get("groupingBasis")).isEqualTo("department");
        assertThat(stats.get("groupingNote")).isEqualTo(EXPECTED_GROUPING_NOTE);

        List<Map<String, Object>> breakdown = (List<Map<String, Object>>) stats.get("departmentBreakdown");
        assertThat(breakdown).extracting(row -> row.get("department"))
                .containsExactly("包装部", "未分配部门", "生产一部");

        assertThat(breakdown.get(0))
                .containsEntry("department", "包装部")
                .containsEntry("totalEmployees", 1)
                .containsEntry("clockedInEmployees", 0)
                .containsEntry("normalCount", 0)
                .containsEntry("lateCount", 0)
                .containsEntry("earlyLeaveCount", 0)
                .containsEntry("absentEmployees", 1);

        assertThat(breakdown.get(1))
                .containsEntry("department", "未分配部门")
                .containsEntry("totalEmployees", 2)
                .containsEntry("clockedInEmployees", 1)
                .containsEntry("normalCount", 0)
                .containsEntry("lateCount", 1)
                .containsEntry("earlyLeaveCount", 0)
                .containsEntry("absentEmployees", 1);

        assertThat(breakdown.get(2))
                .containsEntry("department", "生产一部")
                .containsEntry("totalEmployees", 2)
                .containsEntry("clockedInEmployees", 1)
                .containsEntry("normalCount", 1)
                .containsEntry("lateCount", 0)
                .containsEntry("earlyLeaveCount", 1)
                .containsEntry("absentEmployees", 1);
    }

    @Test
    void singleDayDateParamSetsStartAndEndDateAndFormatsDepartmentSummary() throws Exception {
        TimeClockService mockedService = mock(TimeClockService.class);
        ReflectionTestUtils.setField(tool, "timeClockService", mockedService);

        LocalDate target = LocalDate.of(2027, 1, 2);
        Map<String, Object> serviceResult = Map.of(
                "totalRecords", 3,
                "groupingBasis", "department",
                "groupingNote", EXPECTED_GROUPING_NOTE,
                "departmentBreakdown", List.of(
                        Map.of("department", "包装部", "totalEmployees", 2, "clockedInEmployees", 2),
                        Map.of("department", "生产一部", "totalEmployees", 4, "clockedInEmployees", 3)
                )
        );
        when(mockedService.getAllEmployeesAttendanceStatistics(FACTORY_ID, target, target))
                .thenReturn(serviceResult);

        Map<String, Object> props = (Map<String, Object>) tool.getParametersSchema().get("properties");
        assertThat(props).containsKey("date");

        ToolCall call = ToolCall.builder()
                .id("tc-1")
                .type("function")
                .function(ToolCall.FunctionCall.builder()
                        .name("attendance_stats_by_dept")
                        .arguments("{\"date\":\"2027-01-02\"}")
                        .build())
                .build();

        String raw = tool.execute(call, Map.of("factoryId", FACTORY_ID, "userId", 10L));
        JsonNode root = objectMapper.readTree(raw);
        assertThat(root.path("success").asBoolean()).isTrue();
        String message = root.path("data").path("message").asText();
        assertThat(message)
                .contains("2027-01-02")
                .doesNotContain("~")
                .contains("包装部 2/2人")
                .contains("生产一部 3/4人")
                .contains(EXPECTED_GROUPING_NOTE);

        verify(mockedService).getAllEmployeesAttendanceStatistics(FACTORY_ID, target, target);
    }

    @Test
    void emptyWindowReportsNoAttendanceRecordsHonestly() throws Exception {
        TimeClockService mockedService = mock(TimeClockService.class);
        ReflectionTestUtils.setField(tool, "timeClockService", mockedService);

        LocalDate target = LocalDate.of(2027, 1, 2);
        when(mockedService.getAllEmployeesAttendanceStatistics(eq(FACTORY_ID), any(LocalDate.class), any(LocalDate.class)))
                .thenReturn(Map.of(
                        "totalRecords", 0,
                        "groupingBasis", "department",
                        "groupingNote", EXPECTED_GROUPING_NOTE,
                        "departmentBreakdown", List.of()
                ));

        ToolCall call = ToolCall.builder()
                .id("tc-2")
                .type("function")
                .function(ToolCall.FunctionCall.builder()
                        .name("attendance_stats_by_dept")
                        .arguments("{\"date\":\"" + target + "\"}")
                        .build())
                .build();

        String raw = tool.execute(call, Map.of("factoryId", FACTORY_ID, "userId", 10L));
        JsonNode root = objectMapper.readTree(raw);
        assertThat(root.path("success").asBoolean()).isTrue();
        String message = root.path("data").path("message").asText();
        assertThat(message)
                .contains("2027-01-02")
                .contains("暂无考勤记录");
    }

    @Test
    void keepsReadAccessModeAndHrPermissions() {
        assertThat(tool.getAccessMode()).isEqualTo(ToolExecutor.AccessMode.READ);
        assertThat(tool.getRequiredPermissions()).isEqualTo(Set.of("hr:read", "hr:read_write"));
    }
}
