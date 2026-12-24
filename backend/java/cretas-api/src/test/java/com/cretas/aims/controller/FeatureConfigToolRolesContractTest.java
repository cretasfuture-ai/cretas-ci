package com.cretas.aims.controller;

import com.cretas.aims.ai.tool.ToolRbacEnforcer;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.ai.tool.gateway.readperm.ToolRolePolicy;
import com.cretas.aims.ai.tool.impl.scale.ScaleProtocolDetectTool;
import com.cretas.aims.entity.FactoryFeatureConfig;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.FactoryFeatureConfigRepository;
import com.cretas.aims.service.platform.FactoryFeatureMenuWriteLock;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class FeatureConfigToolRolesContractTest {
    private final FactoryFeatureConfigRepository repository = mock(FactoryFeatureConfigRepository.class);
    private final FactoryFeatureMenuWriteLock lock = mock(FactoryFeatureMenuWriteLock.class);
    private final FeatureConfigController controller = new FeatureConfigController(repository, lock, null, null, null);
    private static final String DETECT = "scale_protocol_detect";
    private static final String MODULE = ToolRolePolicy.MODULE_ID;

    @Test
    void overridesAreTenantLocalAndRevocationsSurviveAnUnrelatedUpdate() {
        var row = new AtomicReference<FactoryFeatureConfig>();
        when(repository.findByFactoryIdAndModuleIdAndDeletedAtIsNull("A", MODULE))
                .thenAnswer(i -> Optional.ofNullable(row.get()));
        when(repository.save(any(FactoryFeatureConfig.class))).thenAnswer(i -> {
            row.set(i.getArgument(0));
            return row.get();
        });
        var policy = new ToolRolePolicy(repository);
        var guard = mock(ToolRbacGuard.class);
        var enforcer = new ToolRbacEnforcer();
        ReflectionTestUtils.setField(enforcer, "rbacGuard", guard);
        ReflectionTestUtils.setField(enforcer, "toolRolePolicy", policy);
        var tool = new ScaleProtocolDetectTool();
        Map<String,Object> ctx = Map.of("factoryId", "A", "userRole", "equipment_admin", "userId", 9L);
        when(guard.roleOf(ctx)).thenReturn("operator");
        assertThat(enforcer.check(tool, ctx).isAllowed()).isFalse();
        controller.update("A", MODULE, Map.of("toolRoles", Map.of(DETECT, List.of("operator"))));
        verify(lock).lock("A");
        assertThat(row.get().getFactoryId()).isEqualTo("A");
        assertThat(enforcer.check(tool, ctx).isAllowed()).isTrue();
        assertThat(policy.roles("B", DETECT)).doesNotContain("operator");
        controller.update("A", MODULE, Map.of("toolRoles", Map.of(DETECT, List.of())));
        controller.update("A", MODULE, Map.of("toolRoles", Map.of("print_document", List.of("sales_manager"))));
        assertThat(enforcer.check(tool, ctx).isAllowed()).isFalse();
        assertThat(policy.roles("A", DETECT)).isEmpty();
        row.get().setConfig(Map.of("toolRoles", Map.of(DETECT, "operator")));
        assertThat(policy.roles("A", DETECT)).isEmpty();
    }

    @Test
    void rejectUnknownOrPrivilegedRolesAndOtherModules() {
        for (String bad : List.of("platform_admin", "unactivated", "unknown", " ")) {
            assertThatThrownBy(() -> controller.update("A", MODULE, Map.of("toolRoles", Map.of(DETECT, List.of(bad)))))
                    .isInstanceOf(BusinessException.class);
        }
        assertThatThrownBy(() -> controller.update("A", MODULE, Map.of("toolRoles", Map.of("unknown", List.of()))))
                .isInstanceOf(BusinessException.class);
        assertThatThrownBy(() -> controller.update("A", "other", Map.of())).isInstanceOf(BusinessException.class);
        verify(repository, never()).save(any());
    }
}
