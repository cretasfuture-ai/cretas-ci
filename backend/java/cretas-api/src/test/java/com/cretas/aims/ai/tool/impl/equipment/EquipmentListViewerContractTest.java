package com.cretas.aims.ai.tool.impl.equipment;

import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.dto.common.PageRequest;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.dto.equipment.EquipmentDTO;
import com.cretas.aims.security.ToolResultPriceMask;
import com.cretas.aims.service.EquipmentService;
import com.cretas.aims.service.impl.ResultFormatterServiceImpl;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.cretas.aims.service.impl.PermissionServiceImpl;
import com.cretas.aims.entity.permission.PlatformRolePermission;
import com.cretas.aims.repository.config.FactoryModuleConfigRepository;
import com.cretas.aims.repository.permission.PlatformRolePermissionRepository;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.Map;
import java.util.Optional;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class EquipmentListViewerContractTest {
    @Test
    void invalidPaginationCannotReachTheEquipmentService() {
        var tool = new EquipmentListTool();
        var service = mock(EquipmentService.class);
        ReflectionTestUtils.setField(tool, "equipmentService", service);
        for (var params : java.util.List.of(Map.of("size", 101), Map.of("size", Integer.MAX_VALUE),
                Map.of("size", 0), Map.of("page", 0))) {
            assertThatThrownBy(() -> tool.doExecute("F006", new java.util.HashMap<>(params), Map.of()))
                    .isInstanceOf(IllegalArgumentException.class);
        }
        verifyNoInteractions(service);
    }

    @Test
    void readReplyIncludesTheWholeRequestedPageWithoutEquipmentCosts() throws Exception {
        var tool = new EquipmentListTool();
        var service = mock(EquipmentService.class);
        ReflectionTestUtils.setField(tool, "equipmentService", service);
        var rows = IntStream.rangeClosed(1, 10).mapToObj(i -> EquipmentDTO.builder()
                .name("包装机-" + i).equipmentCode("E-" + i).type("包装").status("RUNNING")
                .purchasePrice(new BigDecimal("84213.99")).build()).toList();
        when(service.getEquipmentList(eq("F006"), argThat((PageRequest p) -> p.getPage() == 2 && p.getSize() == 10)))
                .thenReturn(PageResponse.of(rows, 2, 10, 21L));
        var page = tool.doExecute("F006", Map.of("page", 2, "size", 10), Map.of());
        var mapper = new ObjectMapper().findAndRegisterModules();
        String json = ToolResultPriceMask.writeSuccess(mapper, tool.getToolName(), page, permission -> false);
        assertThat(json).doesNotContain("84213.99");
        var reply = IntentExecuteResponse.builder().intentCode("EQUIPMENT_LIST").intentCategory("EQUIPMENT")
                .status("SUCCESS").resultData(mapper.readValue(json, Map.class).get("data")).build();
        assertThat(new ResultFormatterServiceImpl().format(reply))
                .contains("21 台设备", "第 2/3 页", "包装机-1 (E-1)", "包装机-10 (E-10) | 包装 [运行中]")
                .doesNotContain("84213.99", "还有 5 台");
    }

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
