package com.cretas.aims.controller.hr;

import com.cretas.aims.annotation.RequireModule;
import com.cretas.aims.annotation.RequirePermission;
import com.cretas.aims.entity.hr.AttendanceShift;
import com.cretas.aims.repository.hr.AttendanceShiftRepository;
import com.cretas.aims.service.hr.ShiftTemplateService;
import com.cretas.aims.service.PermissionService;
import com.cretas.aims.exception.BusinessException;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import com.cretas.aims.security.AuthenticatedActor;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;

/**
 * 班次定义。原列表仍由 HR 读取权限保护。
 *
 * <p>模板创建与专用列表由服务端单独校验 hr:shift_template:write，不能借此读取员工资料。
 *
 * @author Cretas Team — #835 follow-up shift calendar UI
 * @since 2026-05-18
 */
@RestController
@RequestMapping("/api/mobile/{factoryId}/hr/attendance-shifts")
@RequiredArgsConstructor
@RequireModule("hr_employee")
public class AttendanceShiftController {

    private final AttendanceShiftRepository repository;
    private final ShiftTemplateService shiftTemplateService;

    /**
     * 列出工厂所有班次. activeOnly=true 仅返回 isActive=true (palette 默认).
     */
    @GetMapping
    @RequirePermission({"hr:read", "hr:read_write"})
    public ResponseEntity<?> list(@PathVariable String factoryId,
                                  @RequestParam(defaultValue = "true") boolean activeOnly) {
        List<AttendanceShift> data = activeOnly
                ? repository.findByFactoryIdAndIsActiveTrue(factoryId)
                : repository.findByFactoryId(factoryId);
        return ResponseEntity.ok(Map.of("success", true, "data", data));
    }

    @RequireModule(value = "hr_employee", alsoAllowRoles = {"production_manager", "workshop_supervisor"})
    @GetMapping("/template-access")
    public ResponseEntity<?> templateAccess(@PathVariable String factoryId,
                                            HttpServletRequest request) {
        return ResponseEntity.ok(Map.of("success", true,
                "data", Map.of("canWrite", shiftTemplateService.canWrite(factoryId, actorId(factoryId, request)))));
    }

    /** Narrow template read used by production_manager without granting generic HR read. */
    @RequireModule(value = "hr_employee", alsoAllowRoles = {"production_manager", "workshop_supervisor"})
    @RequirePermission(PermissionService.SHIFT_TEMPLATE_WRITE_PERMISSION)
    @GetMapping("/templates")
    public ResponseEntity<?> templates(@PathVariable String factoryId,
                                       HttpServletRequest request) {
        return ResponseEntity.ok(Map.of("success", true,
                "data", shiftTemplateService.listTemplates(factoryId, actorId(factoryId, request))));
    }

    @RequireModule(value = "hr_employee", alsoAllowRoles = {"production_manager", "workshop_supervisor"})
    @RequirePermission(PermissionService.SHIFT_TEMPLATE_WRITE_PERMISSION)
    @PostMapping
    public ResponseEntity<?> createTemplate(@PathVariable String factoryId,
                                            HttpServletRequest request,
                                            @RequestBody Map<String, Object> body) {
        String code = reqText(body, "shiftCode", "班次代码", 30);
        String name = reqText(body, "shiftName", "班次名称", 100);
        LocalTime start = parseTime(body, "startTime", "开始时间");
        LocalTime end = parseTime(body, "endTime", "结束时间");
        if (start.equals(end)) {
            throw new BusinessException(400, "开始时间和结束时间不能相同").withHintTarget("endTime");
        }
        AttendanceShift saved = shiftTemplateService.create(factoryId, actorId(factoryId, request), code, name, start, end);
        return ResponseEntity.ok(Map.of("success", true, "data", saved));
    }

    private static Long actorId(String factoryId, HttpServletRequest request) {
        return AuthenticatedActor.current(request)
                .filter(actor -> !actor.isPlatformAdmin() && factoryId.equals(actor.factoryId()))
                .map(AuthenticatedActor::id)
                .orElseThrow(() -> new BusinessException(403, "请使用本厂员工账号维护班次模板"));
    }

    private static LocalTime parseTime(Map<String, Object> body, String key, String label) {
        Object raw = body == null ? null : body.get(key);
        if (!(raw instanceof String value) || value.trim().isEmpty()) {
            throw new BusinessException(400, "请填写" + label).withHintTarget(key);
        }
        value = value.trim();
        if (!value.matches("(?:[01]\\d|2[0-3]):[0-5]\\d")) {
            throw new BusinessException(400, label + "格式应为 HH:mm").withHintTarget(key);
        }
        try {
            return LocalTime.parse(value, DateTimeFormatter.ofPattern("HH:mm"));
        } catch (DateTimeParseException ex) {
            throw new BusinessException(400, label + "格式应为 HH:mm").withHintTarget(key);
        }
    }

    private static String reqText(Map<String, Object> body, String key, String label, int maxLength) {
        Object raw = body == null ? null : body.get(key);
        if (!(raw instanceof String value) || value.trim().isEmpty()) {
            throw new BusinessException(400, "请填写" + label).withHintTarget(key);
        }
        value = value.trim();
        if (value.length() > maxLength) {
            throw new BusinessException(400, label + "不能超过" + maxLength + "个字符").withHintTarget(key);
        }
        return value;
    }
}
