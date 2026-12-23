package com.cretas.aims.service.hr;

import com.cretas.aims.entity.hr.AttendanceShift;

import java.time.LocalTime;
import java.util.List;

/** Authorization and command boundary for attendance shift templates. */
public interface ShiftTemplateService {
    boolean canWrite(String factoryId, Long userId);
    List<AttendanceShift> listTemplates(String factoryId, Long userId);

    AttendanceShift create(String factoryId, Long userId, String shiftCode, String shiftName,
                           LocalTime startTime, LocalTime endTime);
}
