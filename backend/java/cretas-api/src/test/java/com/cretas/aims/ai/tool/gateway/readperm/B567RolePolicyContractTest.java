package com.cretas.aims.ai.tool.gateway.readperm;

import com.cretas.aims.entity.FactoryFeatureConfig;
import com.cretas.aims.repository.FactoryFeatureConfigRepository;
import org.junit.jupiter.api.Test;

import java.util.Map;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class B567RolePolicyContractTest {
    @Test
    void defaultsMatchApprovedRolesAndRejectOrdinaryOperators() {
        assertThat(ToolReadPermissionRegistry.ROLE_DECLARATIONS.get("bom_expansion_calculate"))
                .containsExactlyInAnyOrder("factory_super_admin", "production_manager", "workshop_supervisor",
                        "dispatcher", "warehouse_manager");
        assertThat(ToolReadPermissionRegistry.ROLE_DECLARATIONS.get("scale_protocol_detect"))
                .containsExactlyInAnyOrder("factory_super_admin", "equipment_admin");
        for (Set<String> roles : ToolReadPermissionRegistry.ROLE_DECLARATIONS.values()) {
            assertThat(roles).doesNotContain("operator", "warehouse_worker", "viewer");
        }
    }

    @Test
    void factoryOverrideReplacesDefaultsAndEmptyOverrideFailsClosed() {
        FactoryFeatureConfigRepository repository = mock(FactoryFeatureConfigRepository.class);
        FactoryFeatureConfig row = FactoryFeatureConfig.builder().factoryId("F006")
                .moduleId(ToolRolePolicy.MODULE_ID).moduleName("AI tool read roles")
                .config(Map.of("toolRoles", Map.of("business_link_query", Set.of("sales_manager")))).build();
        when(repository.findByFactoryIdAndModuleIdAndDeletedAtIsNull("F006", ToolRolePolicy.MODULE_ID))
                .thenReturn(Optional.of(row));
        ToolRolePolicy policy = new ToolRolePolicy(repository);
        assertThat(policy.roles("F006", "business_link_query")).containsExactly("sales_manager");

        row.setEnabled(false);
        assertThat(policy.roles("F006", "business_link_query")).isEmpty();
        assertThat(policy.roles(null, "business_link_query")).isEmpty();
    }
}
