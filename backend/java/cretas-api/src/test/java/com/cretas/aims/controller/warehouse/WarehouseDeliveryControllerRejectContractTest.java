package com.cretas.aims.controller.warehouse;

import com.cretas.aims.annotation.RequirePermission;
import com.cretas.aims.dto.common.ApiResponse;
import com.cretas.aims.dto.user.UserDTO;
import com.cretas.aims.entity.enums.SalesDeliveryStatus;
import com.cretas.aims.entity.inventory.SalesDeliveryRecord;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.service.MobileService;
import com.cretas.aims.service.inventory.SalesService;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.web.bind.annotation.PostMapping;

import java.lang.reflect.Method;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class WarehouseDeliveryControllerRejectContractTest {

    @Mock
    private SalesService salesService;
    @Mock
    private MobileService mobileService;

    @Test
    void rejectEndpointRequiresWarehouseWritePermission() throws Exception {
        Method method = WarehouseDeliveryController.class.getDeclaredMethod(
                "rejectDelivery", String.class, String.class, String.class, Map.class);

        assertThat(method.getAnnotation(PostMapping.class).value()).containsExactly("/{deliveryId}/reject");
        assertThat(method.getAnnotation(RequirePermission.class).value())
                .containsExactly("warehouse:read_write");
    }

    @Test
    void rejectDeliveryRequiresReasonAndDelegatesToService() {
        WarehouseDeliveryController controller = new WarehouseDeliveryController(salesService, mobileService);
        UserDTO actor = new UserDTO();
        actor.setId(42L);
        when(mobileService.getUserFromToken("tok")).thenReturn(actor);

        SalesDeliveryRecord rejected = new SalesDeliveryRecord();
        rejected.setId("DLV-1");
        rejected.setStatus(SalesDeliveryStatus.RETURNED);
        rejected.setRemark("仓库拒绝原因：库存不足");
        when(salesService.warehouseRejectDelivery("F006", "DLV-1", "库存不足", 42L)).thenReturn(rejected);

        ApiResponse<SalesDeliveryRecord> response = controller.rejectDelivery(
                "F006", "DLV-1", "Bearer tok", Map.of("reason", "  库存不足  "));

        assertThat(response.getSuccess()).isTrue();
        assertThat(response.getData().getStatus()).isEqualTo(SalesDeliveryStatus.RETURNED);
        verify(salesService).warehouseRejectDelivery("F006", "DLV-1", "库存不足", 42L);
    }

    @Test
    void rejectDeliveryRejectsBlankReasonWith400() {
        WarehouseDeliveryController controller = new WarehouseDeliveryController(salesService, mobileService);
        UserDTO actor = new UserDTO();
        actor.setId(42L);
        when(mobileService.getUserFromToken("tok")).thenReturn(actor);

        assertThatThrownBy(() -> controller.rejectDelivery("F006", "DLV-1", "Bearer tok", Map.of("reason", "   ")))
                .isInstanceOf(BusinessException.class)
                .hasMessageContaining("拒绝原因");
    }
}
