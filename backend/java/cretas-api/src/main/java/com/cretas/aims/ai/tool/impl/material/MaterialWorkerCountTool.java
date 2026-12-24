package com.cretas.aims.ai.tool.impl.material;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.entity.EmployeeWorkSession;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.WorkerAssignment;
import com.cretas.aims.repository.EmployeeWorkSessionRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.WorkerAssignmentRepository;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.ai.tool.gateway.readperm.ToolRolePolicy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.util.*;

/**
 * 车间实时工人数量查询工具
 *
 * 查询车间实时在岗工人数量和生产概况（活跃批次、今日产出等）。
 *
 * @author Cretas Team
 * @version 1.0.0
 * @since 2026-03-08
 */
@Slf4j
@Component
public class MaterialWorkerCountTool extends AbstractBusinessTool {

    @Autowired
    private EmployeeWorkSessionRepository workSessionRepository;

    @Autowired
    private WorkerAssignmentRepository workerAssignmentRepository;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private ToolRbacGuard rbacGuard;

    @Autowired
    private ToolRolePolicy rolePolicy;

    @Override
    public String getToolName() {
        return "material_worker_count";
    }

    @Override
    public String getDescription() {
        return "查询车间实时在岗工人数量和生产概况。" +
                "返回在岗工人数、进行中批次数、今日产出等实时数据。" +
                "适用场景：了解车间实时人力、查看当前产能、生产调度参考。";
    }

    @Override
    public Map<String, Object> getParametersSchema() {
        Map<String, Object> schema = new HashMap<>();
        schema.put("type", "object");
        schema.put("properties", new HashMap<>());
        schema.put("required", Collections.emptyList());
        return schema;
    }

    @Override
    protected List<String> getRequiredParameters() {
        return Collections.emptyList();
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId, Map<String, Object> params, Map<String, Object> context) throws Exception {
        log.info("查询车间实时在岗人数: factoryId={}", factoryId);
        String role = rbacGuard == null ? null : rbacGuard.roleOf(context);
        if (role == null || rolePolicy == null || !rolePolicy.roles(factoryId, getToolName()).contains(role)) {
            throw new SecurityException("当前角色无权查询在岗人数");
        }
        Object userIdValue = context == null ? null : context.get("userId");
        Long userId = userIdValue instanceof Number n ? n.longValue() : parseLong(userIdValue);
        if (userId == null) throw new SecurityException("无法确认当前登录身份，未执行查询");
        User actor = userRepository.findByIdAndFactoryId(userId, factoryId).orElse(null);
        if (actor == null || !Boolean.TRUE.equals(actor.getIsActive())) {
            throw new SecurityException("无法确认当前登录身份，未执行查询");
        }

        List<EmployeeWorkSession> sessions = workSessionRepository
                .findByFactoryIdAndStatusOrderByStartTimeDesc(factoryId, "active", org.springframework.data.domain.Pageable.unpaged())
                .getContent();
        List<WorkerAssignment> assignments = workerAssignmentRepository.findByFactoryIdAndStatus(
                factoryId, WorkerAssignment.AssignmentStatus.checked_in);
        Set<Long> sessionUsers = new LinkedHashSet<>();
        for (EmployeeWorkSession session : sessions) sessionUsers.add(session.getUserId());
        Set<Long> checkedInUsers = new LinkedHashSet<>();
        for (WorkerAssignment assignment : assignments) {
            if (assignment.getActualEndTime() == null) checkedInUsers.add(assignment.getUserId());
        }

        String workshop = null;
        if ("workshop_supervisor".equals(role)) {
            workshop = actor == null ? null : actor.getDepartment();
            if (workshop == null || workshop.isBlank()) {
                throw new SecurityException("无法确认当前车间归属，未执行查询");
            }
            final String visibleWorkshop = workshop;
            Set<Long> visibleUsers = userRepository.findByFactoryIdAndIdIn(factoryId, sessionUsers)
                    .stream().filter(u -> Boolean.TRUE.equals(u.getIsActive()))
                    .filter(u -> visibleWorkshop.equals(u.getDepartment()))
                    .map(User::getId).collect(java.util.stream.Collectors.toSet());
            sessionUsers.retainAll(visibleUsers);
            visibleUsers = userRepository.findByFactoryIdAndIdIn(factoryId, checkedInUsers)
                    .stream().filter(u -> Boolean.TRUE.equals(u.getIsActive()))
                    .filter(u -> visibleWorkshop.equals(u.getDepartment()))
                    .map(User::getId).collect(java.util.stream.Collectors.toSet());
            checkedInUsers.retainAll(visibleUsers);
        }

        Map<String, Object> result = new HashMap<>();
        result.put("factoryId", factoryId);
        if (workshop != null) result.put("workshop", workshop);
        result.put("activeWorkers", sessionUsers.size());
        result.put("checkedInWorkers", checkedInUsers.size());
        result.put("message", String.format("实时在岗人数：活跃工作会话 %d 人，已签到排程 %d 人",
                sessionUsers.size(), checkedInUsers.size()));

        return result;
    }

    /** spec §8.2 只读查询, 无副作用 */
    @Override
    public AccessMode getAccessMode() {
        return AccessMode.READ;
    }

    @Override
    public boolean requiresPermission() {
        return true;
    }

    @Override
    public Set<String> getRequiredRoles() {
        return com.cretas.aims.ai.tool.gateway.readperm.ToolReadPermissionRegistry.ROLE_DECLARATIONS.get(getToolName());
    }

    @Override
    public boolean hasPermission(String role) {
        return role != null && getRequiredRoles().contains(role);
    }

    private static Long parseLong(Object value) {
        if (value == null) return null;
        try { return Long.valueOf(value.toString()); } catch (NumberFormatException ignored) { return null; }
    }
}
