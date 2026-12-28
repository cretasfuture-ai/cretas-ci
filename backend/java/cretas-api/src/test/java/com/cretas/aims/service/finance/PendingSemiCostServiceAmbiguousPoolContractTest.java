package com.cretas.aims.service.finance;

import com.cretas.aims.entity.User;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.service.PermissionService;
import com.cretas.aims.service.unit.UnitContractService;
import com.cretas.aims.service.workflow.WorkflowEngineService;
import com.cretas.aims.service.yield.impl.InterimSettleServiceImpl;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/**
 * B848 unit tests (runnable without PostgreSQL):
 * multi-plan attribution rows remain visible in the pending semi-finished cost pool
 * with ambiguous=true, planId=null, and an unmodifiable candidate list, while enter()
 * stays fail-closed with SEMI_COST_STALE.
 */
class PendingSemiCostServiceAmbiguousPoolContractTest {

    private static final String FACTORY = "F006";
    private static final long ACTOR_ID = 7L;

    private JdbcTemplate jdbc;
    private EntityManager em;
    private UserRepository users;
    private PermissionService permissions;
    private PendingSemiCostService service;
    private AuthenticatedActor actor;

    @BeforeEach
    void setUp() {
        jdbc = mock(JdbcTemplate.class);
        em = mock(EntityManager.class);
        Query lockQuery = mock(Query.class);
        when(em.createNativeQuery(contains("pg_advisory_xact_lock"))).thenReturn(lockQuery);
        when(lockQuery.setParameter(eq("key"), any())).thenReturn(lockQuery);
        when(lockQuery.getSingleResult()).thenReturn(null);
        users = mock(UserRepository.class);
        permissions = mock(PermissionService.class);
        service = new PendingSemiCostService(
                mock(UnitContractService.class),
                jdbc,
                em,
                users,
                permissions,
                mock(WorkflowEngineService.class),
                mock(InterimSettleServiceImpl.class),
                mock(ProductionCostConsistency.class)
        );
        User user = new User();
        user.setId(ACTOR_ID);
        user.setFactoryId(FACTORY);
        user.setIsActive(true);
        user.setRoleCode("finance_manager");
        when(users.findByIdAndFactoryId(ACTOR_ID, FACTORY)).thenReturn(Optional.of(user));
        when(permissions.hasPermission(user, "finance:read_write")).thenReturn(true);
        actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, ACTOR_ID, FACTORY, "finance_manager");
    }

    @Test
    @SuppressWarnings("unchecked")
    void listGroupsMultiPlanRowsAsAmbiguousWithImmutablePlanOptionsAndKeepsSinglePlanRows() {
        var first = new PendingSemiCostService.Pool(41L, "PLAN-A", "SFI-41", "P-1",
                new BigDecimal("10.00"), "kg", 2L, 3L, 1L, true,
                List.of(new PendingSemiCostService.PlanOption("PLAN-A", "2026-11")));
        var second = new PendingSemiCostService.Pool(41L, "PLAN-B", "SFI-41", "P-1",
                new BigDecimal("10.00"), "kg", 2L, 3L, 1L, true,
                List.of(new PendingSemiCostService.PlanOption("PLAN-B", "2026-12")));
        var ordinary = new PendingSemiCostService.Pool(42L, "PLAN-C", "SFI-42", "P-2",
                new BigDecimal("5.00"), "kg", 1L, 1L, 0L, false,
                List.of(new PendingSemiCostService.PlanOption("PLAN-C", "2026-12")));
        when(jdbc.query(anyString(), any(RowMapper.class), eq(FACTORY)))
                .thenReturn(List.of(first, second, ordinary));

        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            List<PendingSemiCostService.Pool> pools = service.list(FACTORY);
            assertThat(pools).hasSize(2);

            PendingSemiCostService.Pool shared = pools.get(0);
            assertThat(shared.stockId()).isEqualTo(41L);
            assertThat(shared.ambiguous()).isTrue();
            assertThat(shared.planId()).isNull();
            assertThat(shared.plans()).containsExactly(
                    new PendingSemiCostService.PlanOption("PLAN-A", "2026-11"),
                    new PendingSemiCostService.PlanOption("PLAN-B", "2026-12"));
            assertThatThrownBy(() -> shared.plans().add(new PendingSemiCostService.PlanOption("PLAN-X", "2026-12")))
                    .isInstanceOf(UnsupportedOperationException.class);

            PendingSemiCostService.Pool single = pools.get(1);
            assertThat(single.stockId()).isEqualTo(42L);
            assertThat(single.ambiguous()).isFalse();
            assertThat(single.planId()).isEqualTo("PLAN-C");
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void enterRejectsAmbiguousPoolWithSemiCostStale() {
        var first = new PendingSemiCostService.Pool(41L, "PLAN-A", "SFI-41", "P-1",
                new BigDecimal("10.00"), "kg", 2L, 3L, 1L, true,
                List.of(new PendingSemiCostService.PlanOption("PLAN-A", "2026-11")));
        when(jdbc.queryForObject(anyString(), eq(Boolean.class), eq(FACTORY), eq(41L), eq("key-1")))
                .thenReturn(false);
        when(jdbc.query(anyString(), any(RowMapper.class), eq(FACTORY), eq(41L)))
                .thenReturn(List.of(first));

        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            assertThatThrownBy(() -> service.enter(FACTORY, 41L,
                    new PendingSemiCostService.Entry(BigDecimal.TEN, "DOC-1", null, 2L, "key-1", "kg")))
                    .isInstanceOfSatisfying(BusinessException.class,
                            ex -> assertThat(ex.getErrorCode()).isEqualTo("SEMI_COST_STALE"));
        }
        verify(jdbc, never()).update(contains("INSERT INTO pending_semi_cost_entries"), any(Object[].class));
    }

    @Test
    void listDeniesCrossFactoryActor() {
        var other = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, ACTOR_ID, "F999", "finance_manager");
        try (var ignored = AuthenticatedActor.trustedAsyncScope(other)) {
            assertThatThrownBy(() -> service.list(FACTORY))
                    .isInstanceOfSatisfying(BusinessException.class,
                            ex -> assertThat(ex.getErrorCode()).isEqualTo("SEMI_COST_DENIED"));
        }
        verifyNoInteractions(jdbc);
    }
}
