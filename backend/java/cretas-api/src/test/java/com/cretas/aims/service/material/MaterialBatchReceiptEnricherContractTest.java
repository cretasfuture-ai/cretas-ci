package com.cretas.aims.service.material;

import com.cretas.aims.dto.material.MaterialBatchDTO;
import com.cretas.aims.entity.Attachment.EntityType;
import com.cretas.aims.entity.Customer;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.enums.InventoryOwnership;
import com.cretas.aims.entity.inventory.CustomerMaterialArrivalNotice;
import com.cretas.aims.entity.inventory.SalesOrder;
import com.cretas.aims.entity.inventory.SalesOrderSuppliedMaterialRequirement;
import com.cretas.aims.repository.AttachmentRepository;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.inventory.CustomerMaterialArrivalNoticeRepository;
import com.cretas.aims.repository.inventory.SalesOrderSuppliedMaterialRequirementRepository;
import org.junit.jupiter.api.Test;

import java.time.LocalDateTime;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anySet;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class MaterialBatchReceiptEnricherContractTest {

    private static final String FACTORY = "F006";

    @Test
    void batchEnrichesCustomerNameSourceDocNumbersSignOffAndAttachmentCountsWithoutNPlusOne() {
        CustomerRepository customers = mock(CustomerRepository.class);
        SalesOrderSuppliedMaterialRequirementRepository requirements =
                mock(SalesOrderSuppliedMaterialRequirementRepository.class);
        CustomerMaterialArrivalNoticeRepository notices =
                mock(CustomerMaterialArrivalNoticeRepository.class);
        UserRepository users = mock(UserRepository.class);
        AttachmentRepository attachments = mock(AttachmentRepository.class);

        Customer customer = new Customer();
        customer.setId("C-1");
        customer.setFactoryId(FACTORY);
        customer.setName("Acme Foods");
        Customer foreignCustomer = new Customer();
        foreignCustomer.setId("C-FOREIGN");
        foreignCustomer.setFactoryId("OTHER");
        foreignCustomer.setName("Should Not Leak");
        when(customers.findByFactoryIdAndIdIn(eq(FACTORY), anySet()))
                .thenReturn(List.of(customer, foreignCustomer));

        SalesOrder so = new SalesOrder();
        so.setFactoryId(FACTORY);
        so.setOrderNumber("SO-2026-0099");
        SalesOrderSuppliedMaterialRequirement req = new SalesOrderSuppliedMaterialRequirement();
        req.setId("REQ-1");
        req.setFactoryId(FACTORY);
        req.setSalesOrder(so);
        when(requirements.findWithSalesOrderByFactoryIdAndIdIn(eq(FACTORY), anySet()))
                .thenReturn(List.of(req));

        LocalDateTime reviewedAt = LocalDateTime.of(2026, 12, 20, 14, 30);
        CustomerMaterialArrivalNotice notice = new CustomerMaterialArrivalNotice();
        notice.setId("NOTICE-1");
        notice.setFactoryId(FACTORY);
        notice.setNoticeNumber("CMA-2026-0012");
        notice.setReviewedBy(99L);
        notice.setReviewedAt(reviewedAt);
        notice.setReviewRemark("Visual check passed");
        when(notices.findByFactoryIdAndIdIn(eq(FACTORY), anySet()))
                .thenReturn(List.of(notice));

        User reviewer = new User();
        reviewer.setId(99L);
        reviewer.setFactoryId(FACTORY);
        reviewer.setFullName("Lin Reviewer");
        when(users.findByFactoryIdAndIdIn(eq(FACTORY), anySet()))
                .thenReturn(List.of(reviewer));

        when(attachments.countByEntities(eq(FACTORY), eq(EntityType.CUSTOMER_SUPPLIED_RECEIPT), anyList()))
                .thenReturn(List.<Object[]>of(new Object[]{"REQ-1", 2L}));
        when(attachments.countByEntities(eq(FACTORY), eq(EntityType.PURCHASE_RECEIPT), anyList()))
                .thenReturn(List.<Object[]>of(new Object[]{"PR-1", 3L}));
        when(attachments.countByEntities(eq(FACTORY), eq(EntityType.INVENTORY), anyList()))
                .thenReturn(List.of());

        LocalDateTime createdAt = LocalDateTime.of(2026, 12, 20, 10, 0);
        MaterialBatchDTO customerSupplied = MaterialBatchDTO.builder()
                .id("B-1")
                .factoryId(FACTORY)
                .ownership(InventoryOwnership.CUSTOMER_OWNED)
                .ownerCustomerId("C-1")
                .sourceDocType("SALES_ORDER_CUSTOMER_SUPPLIED")
                .sourceDocId("REQ-1")
                .createdByName("Receiver One")
                .createdAt(createdAt)
                .build();
        MaterialBatchDTO arrival = MaterialBatchDTO.builder()
                .id("B-2")
                .factoryId(FACTORY)
                .ownership(InventoryOwnership.CUSTOMER_OWNED)
                .ownerCustomerId("C-FOREIGN")
                .sourceDocType("CUSTOMER_MATERIAL_ARRIVAL")
                .sourceDocId("NOTICE-1")
                .createdByName("Receiver Two")
                .createdAt(createdAt)
                .build();
        MaterialBatchDTO purchase = MaterialBatchDTO.builder()
                .id("B-3")
                .factoryId(FACTORY)
                .ownership(InventoryOwnership.COMPANY_OWNED)
                .sourceDocType("PURCHASE_RECEIVE")
                .sourceDocId("PR-1")
                .sourceDocNumber("RCV-2026-0001")
                .build();

        MaterialBatchReceiptEnricher enricher = new MaterialBatchReceiptEnricher(
                customers, requirements, notices, users, attachments);
        enricher.enrich(FACTORY, List.of(customerSupplied, arrival, purchase));

        assertThat(customerSupplied.getOwnerCustomerName()).isEqualTo("Acme Foods");
        assertThat(customerSupplied.getSourceDocNumber()).isEqualTo("SO-2026-0099");
        assertThat(customerSupplied.getReceiptAttachmentCount()).isEqualTo(2);
        assertThat(customerSupplied.getCreatedByName()).isEqualTo("Receiver One");
        assertThat(customerSupplied.getCreatedAt()).isEqualTo(createdAt);

        assertThat(arrival.getOwnerCustomerName()).isNull();
        assertThat(arrival.getSourceDocNumber()).isEqualTo("CMA-2026-0012");
        assertThat(arrival.getReviewedByName()).isEqualTo("Lin Reviewer");
        assertThat(arrival.getReviewedAt()).isEqualTo(reviewedAt);
        assertThat(arrival.getReviewRemark()).isEqualTo("Visual check passed");
        assertThat(arrival.getReceiptAttachmentCount()).isZero();

        assertThat(purchase.getSourceDocNumber()).isEqualTo("RCV-2026-0001");
        assertThat(purchase.getReceiptAttachmentCount()).isEqualTo(3);

        // One query per distinct lookup — never per row.
        verify(customers, times(1)).findByFactoryIdAndIdIn(eq(FACTORY), anySet());
        verify(requirements, times(1)).findWithSalesOrderByFactoryIdAndIdIn(eq(FACTORY), anySet());
        verify(notices, times(1)).findByFactoryIdAndIdIn(eq(FACTORY), anySet());
        verify(users, times(1)).findByFactoryIdAndIdIn(eq(FACTORY), anySet());
        verify(attachments, times(1)).countByEntities(eq(FACTORY), eq(EntityType.CUSTOMER_SUPPLIED_RECEIPT), anyList());
        verify(attachments, times(1)).countByEntities(eq(FACTORY), eq(EntityType.PURCHASE_RECEIPT), anyList());
        verify(attachments, times(1)).countByEntities(eq(FACTORY), eq(EntityType.INVENTORY), anyList());
    }

    @Test
    void leavesReceiptAttachmentCountNullWhenQueryIsSkipped() {
        MaterialBatchDTO dto = MaterialBatchDTO.builder()
                .id("B-SKIP")
                .factoryId(FACTORY)
                .sourceDocType("SALES_ORDER_CUSTOMER_SUPPLIED")
                .sourceDocId("REQ-SKIP")
                .build();

        MaterialBatchReceiptEnricher enricher = new MaterialBatchReceiptEnricher(
                null, null, null, null, null);
        enricher.enrich(FACTORY, List.of(dto));

        assertThat(dto.getReceiptAttachmentCount()).isNull();
    }
}
