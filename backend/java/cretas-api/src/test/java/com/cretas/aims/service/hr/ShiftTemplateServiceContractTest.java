package com.cretas.aims.service.hr;

import com.cretas.aims.entity.User;
import com.cretas.aims.entity.canvas.FactoryThreshold;
import com.cretas.aims.service.canvas.ThresholdKeys;
import com.cretas.aims.entity.enums.FactoryUserRole;
import com.cretas.aims.entity.hr.AttendanceShift;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.hr.AttendanceShiftRepository;
import com.cretas.aims.service.canvas.ThresholdResolverService;
import com.cretas.aims.service.hr.impl.ShiftTemplateServiceImpl;
import com.cretas.aims.service.impl.PermissionServiceImpl;
import org.springframework.test.util.ReflectionTestUtils;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalTime;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class ShiftTemplateServiceContractTest {
    @Mock AttendanceShiftRepository shifts;
    @Mock UserRepository users;
    @Mock ThresholdResolverService thresholds;
    private ShiftTemplateServiceImpl service;

    @BeforeEach void setUp() {
        var permissions = new PermissionServiceImpl();
        ReflectionTestUtils.setField(permissions, "thresholdResolver", thresholds);
        service = new ShiftTemplateServiceImpl(shifts, users, permissions);
    }

    private User user(String factory, FactoryUserRole role, boolean active) {
        User u = new User(); u.setId(7L); u.setFactoryId(factory); u.setRoleCode(role.name()); u.setIsActive(active); return u;
    }

    @Test void defaultHrAdminAndProductionManagerCanWrite() {
        for (FactoryUserRole role : new FactoryUserRole[]{FactoryUserRole.hr_admin, FactoryUserRole.production_manager}) {
            when(users.findByIdAndFactoryId(7L, "F006")).thenReturn(Optional.of(user("F006", role, true)));
            assertTrue(service.canWrite("F006", 7L));
        }
    }

    @Test void workshopSupervisorIsDeniedUntilFactoryExplicitlyEnables() {
        when(users.findByIdAndFactoryId(7L, "F006")).thenReturn(Optional.of(user("F006", FactoryUserRole.workshop_supervisor, true)));
        assertFalse(service.canWrite("F006", 7L));
        var grant = new FactoryThreshold();
        grant.setFactoryId(FactoryThreshold.GLOBAL_FALLBACK_FACTORY_ID);
        grant.setThresholdValue("workshop_supervisor");
        when(thresholds.resolve("F006", ThresholdKeys.HR_PERMISSION_SHIFT_TEMPLATE_WRITE))
                .thenReturn(Optional.of(grant));
        assertFalse(service.canWrite("F006", 7L));
        grant.setFactoryId("F006");
        assertTrue(service.canWrite("F006", 7L));
    }

    @Test void unrelatedRolesAndDisabledUsersCannotInheritTemplateRights() {
        for (var role : new FactoryUserRole[]{FactoryUserRole.factory_super_admin,
                FactoryUserRole.platform_admin, FactoryUserRole.warehouse_worker, FactoryUserRole.hr_admin}) {
            when(users.findByIdAndFactoryId(7L, "F006"))
                    .thenReturn(Optional.of(user("F006", role, role != FactoryUserRole.hr_admin)));
            assertFalse(service.canWrite("F006", 7L));
            assertThrows(BusinessException.class, () -> service.listTemplates("F006", 7L));
        }
        verifyNoInteractions(shifts, thresholds);
    }

    @Test void registrationUsesGatingCacheAndRoleValidation() {
        assertTrue(ThresholdKeys.GATING_KEYS.contains(ThresholdKeys.HR_PERMISSION_SHIFT_TEMPLATE_WRITE));
        assertTrue(ThresholdKeys.ROLE_LIST_KEYS.contains(ThresholdKeys.HR_PERMISSION_SHIFT_TEMPLATE_WRITE));
    }

    @Test void crossFactoryUserCannotWrite() {
        when(users.findByIdAndFactoryId(7L, "F006")).thenReturn(Optional.empty());
        assertFalse(service.canWrite("F006", 7L));
        verifyNoInteractions(shifts);
    }

    @Test void createPersistsFactoryScopeAndOvernightFlag() {
        User u = user("F006", FactoryUserRole.hr_admin, true);
        when(users.findByIdAndFactoryId(7L, "F006")).thenReturn(Optional.of(u));
        when(shifts.findByFactoryIdAndShiftCode("F006", "NIGHT")).thenReturn(Optional.empty());
        when(shifts.saveAndFlush(any())).thenAnswer(i -> i.getArgument(0));
        AttendanceShift saved = service.create("F006", 7L, "NIGHT", "夜班", LocalTime.of(22, 0), LocalTime.of(6, 0));
        assertEquals("F006", saved.getFactoryId());
        assertTrue(saved.getIsOvernight());
    }

    @Test void duplicateCodeIsConflictAndDoesNotSave() {
        User u = user("F006", FactoryUserRole.hr_admin, true);
        when(users.findByIdAndFactoryId(7L, "F006")).thenReturn(Optional.of(u));
        when(shifts.findByFactoryIdAndShiftCode("F006", "DAY")).thenReturn(Optional.of(new AttendanceShift()));
        BusinessException error = assertThrows(BusinessException.class,
                () -> service.create("F006", 7L, "DAY", "日班", LocalTime.of(8, 0), LocalTime.of(17, 0)));
        assertEquals(409, error.getCode());
        assertEquals("shiftCode", error.getHintTarget());
        assertTrue(error.getActionHint().contains("更换班次编码"));
        verify(shifts, never()).saveAndFlush(any());
    }

    @Test void concurrentDuplicateGivesRecoveryHint() {
        when(users.findByIdAndFactoryId(7L, "F006"))
                .thenReturn(Optional.of(user("F006", FactoryUserRole.hr_admin, true)));
        when(shifts.saveAndFlush(any())).thenThrow(new org.springframework.dao.DataIntegrityViolationException("unique"));
        var error = assertThrows(BusinessException.class,
                () -> service.create("F006", 7L, "DAY", "日班", LocalTime.of(8, 0), LocalTime.of(17, 0)));
        assertEquals(409, error.getCode());
        assertEquals("shiftCode", error.getHintTarget());
        assertTrue(error.getActionHint().contains("更换班次编码"));
    }
}
