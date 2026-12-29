package com.cretas.aims.ai.tool.impl.equipment;

import com.cretas.aims.service.impl.PermissionServiceImpl;
import com.cretas.aims.entity.permission.PlatformRolePermission;
import com.cretas.aims.repository.config.FactoryModuleConfigRepository;
import com.cretas.aims.repository.permission.PlatformRolePermissionRepository;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class EquipmentListViewerContractTest {
    @Test
    void viewerCanReadTheFullRegisterWithoutWriteAccess() {
        var listing = new EquipmentListTool();
        var permissions = new PermissionServiceImpl();
        var platform = mock(PlatformRolePermissionRepository.class);
        ReflectionTestUtils.setField(permissions, "factoryConfigRepo", mock(FactoryModuleConfigRepository.class));
        ReflectionTestUtils.setField(permissions, "platformRepo", platform);
        assertThat(listing.getRequiredPermissions()).containsExactly("equipment:read");
        assertThat(permissions.roleHasPermission("F006", "viewer", "equipment:read")).isTrue();
        assertThat(permissions.roleHasPermission("F006", "viewer", "equipment:read_write")).isFalse();
        var revoked = mock(PlatformRolePermission.class);
        when(revoked.getPermissionLevel()).thenReturn("-");
        when(platform.findByRoleCodeAndModuleCodeAndDeletedAtIsNull("viewer", "equipment"))
                .thenReturn(Optional.of(revoked));
        permissions.invalidateCache();
        assertThat(permissions.roleHasPermission("F006", "viewer", "equipment:read")).isFalse();
        assertThat(listing.getDescription()).contains("正常运行");
        assertThat(new EquipmentMaintenanceTool().getDescription()).contains("仅排查维护中或故障");
    }
}
