package com.cretas.aims.integration;

import com.cretas.aims.controller.hr.AttendanceShiftController;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.hr.AttendanceShift;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.hr.AttendanceShiftRepository;
import com.cretas.aims.service.canvas.ThresholdResolverService;
import com.cretas.aims.service.hr.impl.ShiftTemplateServiceImpl;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import org.springframework.mock.web.MockHttpServletRequest;
import com.cretas.aims.service.impl.PermissionServiceImpl;
import org.springframework.test.util.ReflectionTestUtils;
import org.hibernate.cfg.Configuration;
import org.junit.jupiter.api.Test;
import org.springframework.data.jpa.repository.support.JpaRepositoryFactory;

import java.time.LocalTime;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ShiftTemplatePersistenceContractTest {
    @Test
    void managerCreatesOvernightTemplateAndFreshReadSeesOnlyOneRow() {
        String factory = "QA074";
        var users = mock(UserRepository.class);
        var manager = new User();
        manager.setFactoryId(factory);
        manager.setRoleCode("production_manager");
        manager.setIsActive(true);
        when(users.findByIdAndFactoryId(7L, factory)).thenReturn(Optional.of(manager));
        var config = new PermissionServiceImpl();
        ReflectionTestUtils.setField(config, "thresholdResolver", mock(ThresholdResolverService.class));

        try (var sessions = new Configuration().addAnnotatedClass(AttendanceShift.class)
                .setProperty("hibernate.connection.url", "jdbc:h2:mem:" + UUID.randomUUID() + ";MODE=PostgreSQL")
                .setProperty("hibernate.hbm2ddl.auto", "create-drop").buildSessionFactory();
             var em = sessions.createEntityManager()) {
            var shifts = new JpaRepositoryFactory(em).getRepository(AttendanceShiftRepository.class);
            var service = new ShiftTemplateServiceImpl(shifts, users, config);
            var controller = new AttendanceShiftController(shifts, service);
            Map<String, Object> body = Map.of("shiftCode", "N1", "shiftName", "Night",
                    "startTime", "22:00", "endTime", "06:00");

            var request = new MockHttpServletRequest();
            request.setAttribute(AuthenticatedActor.REQUEST_ATTRIBUTE,
                    new AuthenticatedActor(AuthenticatedActorType.PLATFORM_ADMIN, 7L, factory, "super_admin"));
            em.getTransaction().begin();
            assertEquals(403, assertThrows(BusinessException.class,
                    () -> controller.createTemplate(factory, request, body)).getCode());
            request.setAttribute(AuthenticatedActor.REQUEST_ATTRIBUTE,
                    new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 7L, factory, "production_manager"));
            assertEquals(403, assertThrows(BusinessException.class,
                    () -> controller.createTemplate("OTHER", request, body)).getCode());
            assertEquals(0, shifts.count());
            assertTrue(controller.createTemplate(factory, request, body).getStatusCode().is2xxSuccessful());
            em.getTransaction().commit();
            em.clear();

            em.getTransaction().begin();
            var saved = service.listTemplates(factory, 7L);
            assertEquals(1, saved.size());
            var shift = saved.get(0);
            assertNotNull(shift.getId());
            assertEquals(factory, shift.getFactoryId());
            assertEquals("N1", shift.getShiftCode());
            assertEquals("Night", shift.getShiftName());
            assertEquals(LocalTime.of(22, 0), shift.getStartTime());
            assertEquals(LocalTime.of(6, 0), shift.getEndTime());
            assertTrue(shift.getIsOvernight());
            assertEquals(409, assertThrows(BusinessException.class,
                    () -> controller.createTemplate(factory, request, body)).getCode());
            assertEquals(1, shifts.count());
            em.getTransaction().commit();
        }
    }
}
