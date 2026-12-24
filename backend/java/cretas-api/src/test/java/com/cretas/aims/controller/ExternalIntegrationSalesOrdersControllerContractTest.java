package com.cretas.aims.controller;

import com.cretas.aims.annotation.RequirePermission;
import com.cretas.aims.config.JwtAuthInterceptor;
import com.cretas.aims.config.PermissionInterceptor;
import com.cretas.aims.entity.integration.ExternalSourceSnapshot;
import com.cretas.aims.entity.integration.FactoryExternalIntegration;
import com.cretas.aims.entity.User;
import com.cretas.aims.exception.GlobalExceptionHandler;
import com.cretas.aims.repository.FactoryRepository;
import com.cretas.aims.repository.ProductionReportRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.WorkProcessRepository;
import com.cretas.aims.repository.integration.ExternalSourceSnapshotRepository;
import com.cretas.aims.repository.integration.FactoryExternalIntegrationRepository;
import com.cretas.aims.repository.workprocess.WorkProcessTaskRepository;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import com.cretas.aims.service.unit.UnitContractService;
import com.cretas.aims.security.BusinessRowScope;
import com.cretas.aims.service.PermissionService;
import com.cretas.aims.service.TokenBlacklistService;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.cretas.aims.utils.JwtUtil;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.converter.json.Jackson2ObjectMapperBuilder;
import org.springframework.http.converter.json.MappingJackson2HttpMessageConverter;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.test.util.ReflectionTestUtils;

import java.time.LocalDateTime;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Contract for the read-only, non-financial external sales-order projection. */
class ExternalIntegrationSalesOrdersControllerContractTest {

    private static final String URL = "/api/mobile/{f}/external-integrations/blacklake/sales-orders";
    private final FactoryExternalIntegrationRepository integrations = mock(FactoryExternalIntegrationRepository.class);
    private final ExternalSourceSnapshotRepository snapshots = mock(ExternalSourceSnapshotRepository.class);
    private MockMvc mvc;
    private ExternalIntegrationController controller;
    private BusinessRowScope rowScope;

    @BeforeEach
    void setUp() {
        ObjectMapper mapper = Jackson2ObjectMapperBuilder.json().build();
        var service = new ExternalIntegrationService(integrations, snapshots, mock(ProductionReportRepository.class),
                mock(WorkProcessTaskRepository.class), mock(WorkProcessRepository.class), mapper,
                mock(UnitContractService.class));
        controller = new ExternalIntegrationController(service);
        rowScope = mock(BusinessRowScope.class);
        when(rowScope.recordCreatorIds(any())).thenReturn(null);
        ReflectionTestUtils.setField(controller, "businessRowScope", rowScope);
        mvc = MockMvcBuilders.standaloneSetup(controller)
                .setControllerAdvice(new GlobalExceptionHandler())
                .setMessageConverters(new MappingJackson2HttpMessageConverter(mapper)).build();
        when(integrations.findByFactoryIdAndSystem(any(), any())).thenReturn(Optional.empty());
        when(integrations.findByFactoryIdAndSystem("F1", "blacklake")).thenReturn(Optional.of(
                FactoryExternalIntegration.builder().factoryId("F1").system("blacklake").status("ACTIVE").build()));
    }

    private void snapshot(String factoryId, String payload, LocalDateTime collectedAt) {
        when(snapshots.findFirstByFactoryIdAndSystemAndDatasetOrderByCollectedAtDesc(
                eq(factoryId), eq("blacklake"), eq("sales_order")))
                .thenReturn(Optional.of(ExternalSourceSnapshot.builder().id(27L).factoryId(factoryId)
                        .system("blacklake").dataset("sales_order").collectedAt(collectedAt)
                        .receivedAt(collectedAt).rowCount(3).payload(payload).payloadSha256("x").build()));
    }

    @Test
    void returnsLatestSnapshotWithStablePagesAndPreservesOrderLines() throws Exception {
        snapshot("F1", "["
                + "{\"orderDate\":\"2026-12-23\",\"orderNo\":\"SO-2\",\"productName\":\"鸡翅\",\"quantity\":\"12.3400\",\"amount\":\"999\"},"
                + "{\"orderDate\":\"2026-12-24\",\"orderNo\":\"SO-1\",\"productName\":\"牛肉\",\"quantity\":\"10\"},"
                + "{\"orderDate\":\"2026-12-24\",\"orderNo\":\"SO-1\",\"productName\":\"鸡腿\",\"quantity\":\"2.50\"}]",
                LocalDateTime.of(2026, 12, 24, 1, 2));

        mvc.perform(get(URL, "F1").queryParam("page", "1").queryParam("size", "2"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.total").value(3))
                .andExpect(jsonPath("$.data.page").value(1))
                .andExpect(jsonPath("$.data.size").value(2))
                .andExpect(jsonPath("$.data.collectedAt").value("2026-12-24 09:02"))
                .andExpect(jsonPath("$.data.snapshotId").value("27"))
                .andExpect(jsonPath("$.data.items.length()").value(2))
                .andExpect(jsonPath("$.data.items[0].orderNo").value("SO-1"))
                .andExpect(jsonPath("$.data.items[0].productName").value("牛肉"))
                .andExpect(jsonPath("$.data.items[1].productName").value("鸡腿"))
                .andExpect(jsonPath("$.data.items[1].quantity").value("2.50"))
                .andExpect(jsonPath("$.data.items[0].amount").doesNotExist());

        mvc.perform(get(URL, "F1").queryParam("page", "2").queryParam("size", "2"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.items.length()").value(1))
                .andExpect(jsonPath("$.data.items[0].orderNo").value("SO-2"))
                .andExpect(jsonPath("$.data.items[0].quantity").value("12.3400"));
        org.mockito.Mockito.verify(snapshots, org.mockito.Mockito.times(2))
                .findFirstByFactoryIdAndSystemAndDatasetOrderByCollectedAtDesc("F1", "blacklake", "sales_order");
    }

    @Test
    void authorizedFactoryWithNoSnapshotReturnsExplicitEmptyPage() throws Exception {
        when(snapshots.findFirstByFactoryIdAndSystemAndDatasetOrderByCollectedAtDesc(
                "F1", "blacklake", "sales_order")).thenReturn(Optional.empty());

        mvc.perform(get(URL, "F1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.items").isEmpty())
                .andExpect(jsonPath("$.data.total").value(0))
                .andExpect(jsonPath("$.data.page").value(1))
                .andExpect(jsonPath("$.data.size").value(20))
                .andExpect(jsonPath("$.data.collectedAt").doesNotExist())
                .andExpect(jsonPath("$.data.snapshotId").doesNotExist());
    }

    @Test
    void missingAuthorizationIsRejectedBeforeSnapshotRead() throws Exception {
        mvc.perform(get(URL, "F2")).andExpect(status().isNotFound());
    }

    @Test
    void restrictedCreatorScopeIsRejectedBecauseSnapshotHasNoCreatorColumn() throws Exception {
        BusinessRowScope scope = mock(BusinessRowScope.class);
        when(scope.recordCreatorIds("F1")).thenReturn(java.util.List.of(42L));
        ReflectionTestUtils.setField(controller, "businessRowScope", scope);
        mvc.perform(get(URL, "F1")).andExpect(status().isForbidden());
    }

    @Test
    void endpointRequiresSalesReadPermission() throws NoSuchMethodException {
        RequirePermission permission = ExternalIntegrationController.class
                .getDeclaredMethod("salesOrders", String.class, String.class, int.class, int.class)
                .getAnnotation(RequirePermission.class);
        assertThat(permission.value()).containsExactly("sales:read_write", "sales:read");
    }

    @Test
    void realInterceptorsAllowSameFactoryWithSalesPermissionAndFullScope() throws Exception {
        PermissionService permissions = mock(PermissionService.class);
        when(permissions.hasAnyPermission(any(User.class), any(String[].class))).thenReturn(true);
        snapshot("F1", "[]", LocalDateTime.of(2026, 12, 24, 1, 2));
        guardedMvc(permissions).perform(get(URL, "F1").header("Authorization", "Bearer " + token("F1")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.snapshotId").value("27"))
                .andExpect(jsonPath("$.data.total").value(0));
    }

    @Test
    void realPermissionInterceptorRejectsCallerWithoutSalesRead() throws Exception {
        PermissionService permissions = mock(PermissionService.class);
        when(permissions.hasAnyPermission(any(User.class), any(String[].class))).thenReturn(false);
        MockMvc guarded = guardedMvc(permissions);

        guarded.perform(get(URL, "F1").header("Authorization", "Bearer " + token("F1")))
                .andExpect(status().isForbidden());
        org.mockito.Mockito.verify(permissions).hasAnyPermission(any(User.class),
                eq(new String[]{"sales:read_write", "sales:read"}));
    }

    @Test
    void realJwtInterceptorRejectsCrossFactoryBeforePermissionLookup() throws Exception {
        PermissionService permissions = mock(PermissionService.class);
        MockMvc guarded = guardedMvc(permissions);

        guarded.perform(get(URL, "F2").header("Authorization", "Bearer " + token("F1")))
                .andExpect(status().isForbidden());
        org.mockito.Mockito.verifyNoInteractions(permissions);
    }

    private MockMvc guardedMvc(PermissionService permissions) {
        JwtUtil jwt = new JwtUtil();
        ReflectionTestUtils.setField(jwt, "secret",
                "nonproduction-contract-secret-for-external-sales-orders-20261224");
        ReflectionTestUtils.setField(jwt, "expiration", 3600000L);
        JwtAuthInterceptor auth = new JwtAuthInterceptor();
        UserRepository users = mock(UserRepository.class);
        ReflectionTestUtils.setField(auth, "jwtUtil", jwt);
        ReflectionTestUtils.setField(auth, "userRepository", users);
        ReflectionTestUtils.setField(auth, "factoryRepository", mock(FactoryRepository.class));
        ReflectionTestUtils.setField(auth, "tokenBlacklistService", mock(TokenBlacklistService.class));
        User user = new User();
        user.setId(21924L);
        user.setFactoryId("F1");
        user.setRoleCode("production_manager");
        user.setIsActive(true);
        when(users.findById(21924L)).thenReturn(Optional.of(user));
        when(users.findByIdAndFactoryId(21924L, "F1")).thenReturn(Optional.of(user));
        return MockMvcBuilders.standaloneSetup(controller)
                .setControllerAdvice(new GlobalExceptionHandler())
                .addInterceptors(auth, new PermissionInterceptor(permissions, users, new ObjectMapper()))
                .build();
    }

    private String token(String factoryId) {
        JwtUtil jwt = new JwtUtil();
        ReflectionTestUtils.setField(jwt, "secret",
                "nonproduction-contract-secret-for-external-sales-orders-20261224");
        ReflectionTestUtils.setField(jwt, "expiration", 3600000L);
        return jwt.generateToken(21924L, factoryId, "external-sales-orders", "production_manager");
    }
}
