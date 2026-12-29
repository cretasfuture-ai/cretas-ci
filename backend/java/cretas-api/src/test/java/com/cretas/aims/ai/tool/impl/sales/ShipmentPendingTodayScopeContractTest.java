package com.cretas.aims.ai.tool.impl.sales;

import com.cretas.aims.entity.enums.DataScope;
import com.cretas.aims.repository.inventory.SalesOrderRepository;
import com.cretas.aims.security.*;
import com.cretas.aims.service.inventory.impl.SalesServiceImpl;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class ShipmentPendingTodayScopeContractTest {
    @ParameterizedTest
    @ValueSource(strings = {"finance_manager", "procurement_manager", "purchase_manager"})
    void trustedStreamWorkerScopesOrdersBeforePagingWithoutRequestThreadLocal(String role) throws Exception {
        var repository = mock(SalesOrderRepository.class);
        var resolver = mock(DataScopeResolver.class);
        var scope = new BusinessRowScope(resolver, mock(JdbcTemplate.class));
        var service = new SalesServiceImpl(repository, null, null, null, null, null, null, null);
        ReflectionTestUtils.setField(service, "businessRowScope", scope);
        var shipments = new ShipmentConfirmCreateTool();
        ReflectionTestUtils.setField(shipments, "businessRowScope", scope);
        ReflectionTestUtils.setField(shipments, "salesService", service);
        var tool = new ShipmentPendingTodayTool();
        ReflectionTestUtils.setField(tool, "shipments", shipments);
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 42L, "F006", role);
        when(resolver.resolve(42L)).thenReturn(DataScopeContext.builder().factoryId("F006").userId(42L)
                .roleCode(role).scope(DataScope.SELF).build());
        when(resolver.resolveCreatedByChain(any())).thenReturn(List.of(42L));
        when(repository.searchFiltered(eq("F006"), eq(List.of(42L)), isNull(), isNull(), isNull(), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of()));
        try (var worker = Executors.newSingleThreadExecutor()) {
            worker.submit(() -> {
                assertThat(DataScopeContext.current()).isNull();
                try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
                    tool.doExecute("F006", Map.of(), Map.of("factoryId", "F006", "userId", 42L, "userRole", role));
                }
                return null;
            }).get();
        }
        verify(repository).searchFiltered(eq("F006"), eq(List.of(42L)), isNull(), isNull(), isNull(), any(Pageable.class));
        verifyNoMoreInteractions(repository);
    }
}
