package com.cretas.aims.security;

import com.cretas.aims.entity.Attachment;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.inventory.SalesOrder;
import com.cretas.aims.entity.inventory.SalesOrderSuppliedMaterialRequirement;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.CustomerTrackingRecordRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.inventory.SalesOrderSuppliedMaterialRequirementRepository;
import com.cretas.aims.service.CustomerService;
import com.cretas.aims.service.PermissionService;
import com.cretas.aims.service.finance.InvoiceService;
import com.cretas.aims.service.finance.PaymentRecordService;
import com.cretas.aims.service.inventory.PurchaseService;
import com.cretas.aims.service.inventory.SalesService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class AttachmentRecordReadAccessCustomerSuppliedContractTest {

    private static final String FACTORY_A = "F-A";
    private static final String FACTORY_B = "F-B";

    private SalesService salesService;
    private DataScopeResolver dataScopeResolver;
    private SalesOrderSuppliedMaterialRequirementRepository requirements;
    private UserRepository userRepository;
    private PermissionService permissionService;
    private AttachmentRecordReadAccess access;
    private Attachment attachment;
    private SalesOrderSuppliedMaterialRequirement requirement;

    @BeforeEach
    void setup() {
        salesService = mock(SalesService.class);
        dataScopeResolver = mock(DataScopeResolver.class);
        requirements = mock(SalesOrderSuppliedMaterialRequirementRepository.class);
        userRepository = mock(UserRepository.class);
        permissionService = mock(PermissionService.class);

        access = new AttachmentRecordReadAccess(
                mock(CustomerService.class),
                salesService,
                mock(InvoiceService.class),
                mock(PaymentRecordService.class),
                mock(CustomerTrackingRecordRepository.class),
                dataScopeResolver,
                mock(PurchaseService.class),
                requirements);
        ReflectionTestUtils.setField(access, "userRepository", userRepository);
        ReflectionTestUtils.setField(access, "permissionService", permissionService);

        attachment = new Attachment();
        attachment.setFactoryId(FACTORY_A);
        attachment.setEntityType(Attachment.EntityType.CUSTOMER_SUPPLIED_RECEIPT);
        attachment.setEntityId("REQ-1");
        attachment.setUploadedBy(999L);

        requirement = new SalesOrderSuppliedMaterialRequirement();
        requirement.setId("REQ-1");
        requirement.setFactoryId(FACTORY_A);
        requirement.setSalesOrderId("SO-1");
        when(requirements.findById("REQ-1")).thenReturn(Optional.of(requirement));
    }

    @AfterEach
    void tearDown() {
        RequestContextHolder.resetRequestAttributes();
    }

    private void bindActor(AuthenticatedActor actor) {
        MockHttpServletRequest request = new MockHttpServletRequest();
        request.setAttribute(AuthenticatedActor.REQUEST_ATTRIBUTE, actor);
        RequestContextHolder.setRequestAttributes(new ServletRequestAttributes(request));
    }

    @Test
    void allowsSameFactoryWarehouseOrInventoryReader() {
        User reader = new User();
        reader.setId(42L);
        reader.setFactoryId(FACTORY_A);
        when(userRepository.findByIdAndFactoryId(42L, FACTORY_A)).thenReturn(Optional.of(reader));
        when(permissionService.hasAnyPermission(reader,
                "warehouse:read", "warehouse:read_write", "inventory:read", "inventory:read_write"))
                .thenReturn(true);

        bindActor(new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 42L, FACTORY_A, "warehouse_worker"));
        assertThatCode(() -> access.require(FACTORY_A, attachment)).doesNotThrowAnyException();
        verifyNoInteractions(salesService);
    }

    @Test
    void deniesCrossFactoryWarehouseReaderEvenIfRequirementMatchesRequestedFactory() {
        SalesOrder order = new SalesOrder();
        order.setCreatedBy(10L);
        when(salesService.getSalesOrderById(FACTORY_A, "SO-1")).thenReturn(order);
        doThrow(new BusinessException(403, "Forbidden"))
                .when(dataScopeResolver).assertCanAccess(FACTORY_A, 10L);

        bindActor(new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 42L, FACTORY_B, "warehouse_worker"));
        assertThatThrownBy(() -> access.require(FACTORY_A, attachment))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getCode()).isEqualTo(403);
        verifyNoInteractions(userRepository, permissionService);
    }

    @Test
    void rejectsCrossFactoryAttachmentAndCrossFactoryRequirementWith404() {
        bindActor(new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 42L, FACTORY_A, "warehouse_worker"));

        attachment.setFactoryId(FACTORY_B);
        assertThatThrownBy(() -> access.require(FACTORY_A, attachment))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getCode()).isEqualTo(404);

        attachment.setFactoryId(FACTORY_A);
        requirement.setFactoryId(FACTORY_B);
        assertThatThrownBy(() -> access.require(FACTORY_A, attachment))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getCode()).isEqualTo(404);
    }
}
