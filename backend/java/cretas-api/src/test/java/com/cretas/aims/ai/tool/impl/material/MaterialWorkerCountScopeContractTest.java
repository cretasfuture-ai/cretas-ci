package com.cretas.aims.ai.tool.impl.material;

import com.cretas.aims.entity.EmployeeWorkSession;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.WorkerAssignment;
import com.cretas.aims.repository.EmployeeWorkSessionRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.WorkerAssignmentRepository;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.ai.tool.gateway.readperm.ToolRolePolicy;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class MaterialWorkerCountScopeContractTest {
    @Test
    void workshopSupervisorOnlySeesActivePeopleInOwnDepartment() throws Exception {
        EmployeeWorkSession in = session(1L), out = session(2L);
        User actor = user(9L, "加工一车间"), visible = user(1L, "加工一车间"), hidden = user(2L, "包装车间");
        EmployeeWorkSessionRepository sessions = mock(EmployeeWorkSessionRepository.class);
        when(sessions.findByFactoryIdAndStatusOrderByStartTimeDesc(eq("F006"), eq("active"), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of(in, out)));
        WorkerAssignmentRepository assignments = mock(WorkerAssignmentRepository.class);
        when(assignments.findByFactoryIdAndStatus("F006", WorkerAssignment.AssignmentStatus.checked_in))
                .thenReturn(List.of());
        UserRepository users = mock(UserRepository.class);
        when(users.findByIdAndFactoryId(9L, "F006")).thenReturn(Optional.of(actor));
        when(users.findByFactoryIdAndIdIn("F006", Set.of(1L, 2L))).thenReturn(List.of(visible, hidden));

        Testable tool = tool(sessions, assignments, users);
        Map<String, Object> result = tool.run("F006", Map.of(), Map.of("roleCode", "workshop_supervisor", "userId", 9L));
        assertThat(result).containsEntry("activeWorkers", 1).containsEntry("workshop", "加工一车间");
        verify(sessions).findByFactoryIdAndStatusOrderByStartTimeDesc(eq("F006"), eq("active"), any(Pageable.class));
    }

    @Test
    void missingWorkshopIdentityAndOrdinaryOperatorFailClosed() {
        Testable tool = tool(mock(EmployeeWorkSessionRepository.class), mock(WorkerAssignmentRepository.class), mock(UserRepository.class));
        assertThatThrownBy(() -> tool.run("F006", Map.of(), Map.of("roleCode", "workshop_supervisor", "userId", 9L)))
                .isInstanceOf(SecurityException.class);
        assertThatThrownBy(() -> tool.run("F006", Map.of(), Map.of("roleCode", "operator", "userId", 9L)))
                .isInstanceOf(SecurityException.class);
    }

    @Test
    void forgedContextRoleCannotExpandRealRoleOrFactoryPolicy() {
        UserRepository users = mock(UserRepository.class);
        when(users.findByIdAndFactoryId(9L, "F006")).thenReturn(Optional.of(user(9L, "加工一车间")));
        Testable tool = tool(mock(EmployeeWorkSessionRepository.class), mock(WorkerAssignmentRepository.class), users);
        ToolRbacGuard guard = mock(ToolRbacGuard.class);
        when(guard.roleOf(anyMap())).thenReturn("operator");
        ReflectionTestUtils.setField(tool, "rbacGuard", guard);
        assertThatThrownBy(() -> tool.run("F006", Map.of(), Map.of("roleCode", "workshop_supervisor", "userId", 9L)))
                .isInstanceOf(SecurityException.class);
    }

    private static Testable tool(EmployeeWorkSessionRepository sessions, WorkerAssignmentRepository assignments,
                                 UserRepository users) {
        Testable tool = new Testable();
        ReflectionTestUtils.setField(tool, "workSessionRepository", sessions);
        ReflectionTestUtils.setField(tool, "workerAssignmentRepository", assignments);
        ReflectionTestUtils.setField(tool, "userRepository", users);
        ToolRbacGuard guard = mock(ToolRbacGuard.class);
        when(guard.roleOf(anyMap())).thenReturn("workshop_supervisor");
        ReflectionTestUtils.setField(tool, "rbacGuard", guard);
        ToolRolePolicy policy = mock(ToolRolePolicy.class);
        when(policy.roles(anyString(), eq("material_worker_count")))
                .thenReturn(Set.of("factory_super_admin", "production_manager", "workshop_supervisor", "hr_admin"));
        ReflectionTestUtils.setField(tool, "rolePolicy", policy);
        return tool;
    }

    private static EmployeeWorkSession session(Long userId) {
        EmployeeWorkSession s = new EmployeeWorkSession();
        s.setUserId(userId);
        return s;
    }

    private static User user(Long id, String department) {
        User user = new User();
        user.setId(id);
        user.setFactoryId("F006");
        user.setDepartment(department);
        user.setIsActive(true);
        return user;
    }

    private static class Testable extends MaterialWorkerCountTool {
        Map<String, Object> run(String factoryId, Map<String, Object> params, Map<String, Object> context) throws Exception {
            return doExecute(factoryId, params, context);
        }
    }
}
