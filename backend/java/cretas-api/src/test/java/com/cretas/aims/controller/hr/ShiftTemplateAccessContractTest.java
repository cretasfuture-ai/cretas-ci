package com.cretas.aims.controller.hr;

import com.cretas.aims.config.ModuleEnabledInterceptor;
import com.cretas.aims.config.PermissionInterceptor;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.canvas.FactoryThreshold;
import com.cretas.aims.entity.hr.AttendanceShift;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.hr.AttendanceShiftRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.service.UserModuleAccessService;
import com.cretas.aims.service.canvas.ThresholdKeys;
import com.cretas.aims.service.canvas.ThresholdResolverService;
import com.cretas.aims.service.config.FactoryConfigService;
import com.cretas.aims.service.hr.impl.ShiftTemplateServiceImpl;
import com.cretas.aims.service.impl.PermissionServiceImpl;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.util.Optional;

import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

class ShiftTemplateAccessContractTest {
    private static final String PATH = "/api/mobile/QA074/hr/attendance-shifts";
    private final User actor = new User();
    private final UserModuleAccessService access = mock(UserModuleAccessService.class);
    private final FactoryConfigService config = mock(FactoryConfigService.class);
    private final ThresholdResolverService thresholds = mock(ThresholdResolverService.class);
    private final AttendanceShiftRepository shifts = mock(AttendanceShiftRepository.class);
    private MockMvc mvc;

    @BeforeEach
    void setup() {
        var users = mock(UserRepository.class);
        actor.setId(7L);
        actor.setIsActive(true);
        actor.setFactoryId("QA074");
        actor.setRoleCode("production_manager");
        when(users.findById(7L)).thenReturn(Optional.of(actor));
        when(users.findByIdAndFactoryId(7L, "QA074")).thenReturn(Optional.of(actor));
        when(config.isModuleEnabled(anyString(), eq("hr_employee"))).thenReturn(true);
        when(shifts.saveAndFlush(any(AttendanceShift.class))).thenAnswer(inv -> inv.getArgument(0));
        var permissions = new PermissionServiceImpl();
        ReflectionTestUtils.setField(permissions, "thresholdResolver", thresholds);
        var service = new ShiftTemplateServiceImpl(shifts, users, permissions);
        var json = new ObjectMapper().findAndRegisterModules();
        mvc = MockMvcBuilders.standaloneSetup(new AttendanceShiftController(shifts, service))
                .addInterceptors(new ModuleEnabledInterceptor(config, access, users, json),
                        new PermissionInterceptor(permissions, users, json)).build();
    }

    // Attributes normally provided by JwtAuthInterceptor. No claim of testing token issuance.
    private MockHttpServletRequestBuilder asActor(MockHttpServletRequestBuilder builder) {
        return builder.requestAttr("userId", 7L).requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE,
                new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 7L, "QA074", actor.getRoleCode()));
    }

    private MockHttpServletRequestBuilder create() {
        return asActor(post(PATH)).contentType("application/json").content("""
                {"shiftCode":"DAY","shiftName":"Day","startTime":"08:00","endTime":"17:00"}
                """);
    }

    @Test void managerGetsOnlyTemplateOperations() throws Exception {
        mvc.perform(asActor(get(PATH + "/template-access"))).andExpect(status().isOk())
                .andExpect(jsonPath("$.data.canWrite").value(true));
        mvc.perform(asActor(get(PATH + "/templates"))).andExpect(status().isOk());
        mvc.perform(create()).andExpect(status().isOk()).andExpect(jsonPath("$.data.shiftCode").value("DAY"));
        mvc.perform(asActor(get(PATH))).andExpect(status().isForbidden());
        verify(shifts).saveAndFlush(any());
    }

    @Test void disabledModuleAndExplicitDenyRemainEffective() throws Exception {
        when(access.isExplicitlyDenied(actor, "hr_employee")).thenReturn(true);
        mvc.perform(create()).andExpect(status().isForbidden());
        when(config.isModuleEnabled("QA074", "hr_employee")).thenReturn(false);
        mvc.perform(create()).andExpect(status().isBadRequest());
        verifyNoInteractions(shifts);
    }

    @Test void noIdentityOrWrongFactoryCannotWrite() throws Exception {
        mvc.perform(post(PATH)).andExpect(status().isUnauthorized());
        mvc.perform(asActor(post(PATH.replace("QA074", "OTHER")))).andExpect(status().isForbidden());
        verifyNoInteractions(shifts);
    }

    @Test void hrAdminCanCreateButHrModuleAloneDoesNotGrantWrite() throws Exception {
        when(access.canAccessModule(actor, "hr_employee")).thenReturn(true);
        actor.setRoleCode("hr_admin");
        mvc.perform(create()).andExpect(status().isOk());
        actor.setRoleCode("warehouse_worker");
        mvc.perform(create()).andExpect(status().isForbidden());
        verify(shifts).saveAndFlush(any());
    }

    @Test void supervisorNeedsExplicitFactoryGrantAndLosesAccessOnRevocation() throws Exception {
        actor.setRoleCode("workshop_supervisor");
        mvc.perform(create()).andExpect(status().isForbidden());
        var row = new FactoryThreshold();
        row.setFactoryId("QA074");
        row.setThresholdValue("hr_admin,production_manager,workshop_supervisor");
        when(thresholds.resolve("QA074", ThresholdKeys.HR_PERMISSION_SHIFT_TEMPLATE_WRITE))
                .thenReturn(Optional.of(row));
        mvc.perform(create()).andExpect(status().isOk());
        row.setThresholdValue("hr_admin,production_manager");
        mvc.perform(create()).andExpect(status().isForbidden());
        verify(shifts).saveAndFlush(any());
    }
}
