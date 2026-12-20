package com.cretas.aims.service.hr.impl;

import com.cretas.aims.service.PermissionService;
import com.cretas.aims.entity.hr.AttendanceShift;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.hr.AttendanceShiftRepository;
import com.cretas.aims.service.hr.ShiftTemplateService;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalTime;
import java.util.List;

/** Shift-template write authorization is deliberately narrower than hr:read_write. */
@Service
@RequiredArgsConstructor
public class ShiftTemplateServiceImpl implements ShiftTemplateService {
    private final AttendanceShiftRepository shifts;
    private final UserRepository users;
    private final PermissionService permissions;

    @Override
    @Transactional(readOnly = true)
    public boolean canWrite(String factoryId, Long userId) {
        if (factoryId == null || userId == null) return false;
        return users.findByIdAndFactoryId(userId, factoryId)
                .filter(u -> Boolean.TRUE.equals(u.getIsActive()))
                .filter(u -> u.getDeletedAt() == null)
                .map(u -> permissions.hasPermission(u, PermissionService.SHIFT_TEMPLATE_WRITE_PERMISSION))
                .orElse(false);
    }

    @Override
    @Transactional(readOnly = true)
    public List<AttendanceShift> listTemplates(String factoryId, Long userId) {
        if (!canWrite(factoryId, userId)) {
            throw new BusinessException(403, "没有读取班次模板的权限");
        }
        return shifts.findByFactoryIdAndIsActiveTrue(factoryId);
    }

    @Override
    @Transactional
    public AttendanceShift create(String factoryId, Long userId, String shiftCode, String shiftName,
                                  LocalTime startTime, LocalTime endTime) {
        if (!canWrite(factoryId, userId)) {
            throw new BusinessException(403, "没有新建班次模板的权限");
        }
        if (shifts.findByFactoryIdAndShiftCode(factoryId, shiftCode).isPresent()) {
            throw new BusinessException(409, "班次代码已存在: " + shiftCode)
                    .withHint("请先核对已有班次，如需新建请更换班次编码。").withHintTarget("shiftCode");
        }
        boolean overnight = endTime.isBefore(startTime);
        try {
            return shifts.saveAndFlush(AttendanceShift.builder()
                    .factoryId(factoryId).shiftCode(shiftCode).shiftName(shiftName)
                    .startTime(startTime).endTime(endTime).isOvernight(overnight)
                    .isActive(true).build());
        } catch (DataIntegrityViolationException ex) {
            throw new BusinessException(409, "班次代码已存在: " + shiftCode, ex)
                    .withHint("请刷新班次列表，如需新建请更换班次编码。").withHintTarget("shiftCode");
        }
    }
}
