package com.cretas.aims.service.material;

import com.cretas.aims.dto.material.MaterialBatchDTO;
import com.cretas.aims.entity.Attachment.EntityType;
import com.cretas.aims.entity.Customer;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.inventory.CustomerMaterialArrivalNotice;
import com.cretas.aims.entity.inventory.SalesOrderSuppliedMaterialRequirement;
import com.cretas.aims.repository.AttachmentRepository;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.inventory.CustomerMaterialArrivalNoticeRepository;
import com.cretas.aims.repository.inventory.SalesOrderSuppliedMaterialRequirementRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Batch-enriches {@link MaterialBatchDTO} read models with ownership, upstream source document
 * numbers, arrival-notice review sign-off metadata, and receipt attachment counts without N+1 queries.
 *
 * <p>Attachment counts stay {@code null} when the count query is skipped (e.g., repository not wired);
 * {@code 0} is written only when the query actually ran for that entity key and found zero rows.</p>
 */
@Component
@RequiredArgsConstructor
public class MaterialBatchReceiptEnricher {

    public static final String SOURCE_SALES_ORDER_CUSTOMER_SUPPLIED = "SALES_ORDER_CUSTOMER_SUPPLIED";
    public static final String SOURCE_CUSTOMER_MATERIAL_ARRIVAL = "CUSTOMER_MATERIAL_ARRIVAL";
    public static final String SOURCE_PURCHASE_RECEIVE = "PURCHASE_RECEIVE";

    private final CustomerRepository customerRepository;
    private final SalesOrderSuppliedMaterialRequirementRepository suppliedRequirementRepository;
    private final CustomerMaterialArrivalNoticeRepository arrivalNoticeRepository;
    private final UserRepository userRepository;
    private final AttachmentRepository attachmentRepository;

    public void enrichOne(String factoryId, MaterialBatchDTO dto) {
        if (dto == null) {
            return;
        }
        enrich(factoryId, List.of(dto));
    }

    public void enrich(String factoryId, List<MaterialBatchDTO> dtos) {
        if (factoryId == null || factoryId.isBlank() || dtos == null || dtos.isEmpty()) {
            return;
        }

        Set<String> customerIds = new LinkedHashSet<>();
        Set<String> suppliedRequirementIds = new LinkedHashSet<>();
        Set<String> arrivalNoticeIds = new LinkedHashSet<>();
        Map<EntityType, Set<String>> attachmentKeysByType = new EnumMap<>(EntityType.class);

        for (MaterialBatchDTO dto : dtos) {
            if (dto == null) {
                continue;
            }
            if (hasText(dto.getOwnerCustomerId())) {
                customerIds.add(dto.getOwnerCustomerId());
            }
            String sourceDocType = dto.getSourceDocType();
            String sourceDocId = dto.getSourceDocId();
            if (SOURCE_SALES_ORDER_CUSTOMER_SUPPLIED.equals(sourceDocType) && hasText(sourceDocId)) {
                suppliedRequirementIds.add(sourceDocId);
            } else if (SOURCE_CUSTOMER_MATERIAL_ARRIVAL.equals(sourceDocType) && hasText(sourceDocId)) {
                arrivalNoticeIds.add(sourceDocId);
            }
            AttachmentTarget target = resolveAttachmentTarget(dto);
            if (target != null) {
                attachmentKeysByType
                        .computeIfAbsent(target.entityType(), ignored -> new LinkedHashSet<>())
                        .add(target.entityId());
            }
        }

        Map<String, String> customerNames = loadCustomerNames(factoryId, customerIds);
        Map<String, String> suppliedOrderNumbers = loadSuppliedOrderNumbers(factoryId, suppliedRequirementIds);
        Map<String, CustomerMaterialArrivalNotice> notices = loadArrivalNotices(factoryId, arrivalNoticeIds);
        Set<Long> reviewerIds = new LinkedHashSet<>();
        for (CustomerMaterialArrivalNotice notice : notices.values()) {
            if (notice.getReviewedBy() != null) {
                reviewerIds.add(notice.getReviewedBy());
            }
        }
        Map<Long, String> reviewerNames = loadReviewerNames(factoryId, reviewerIds);
        Map<EntityType, Map<String, Integer>> attachmentCounts =
                loadAttachmentCounts(factoryId, attachmentKeysByType);

        for (MaterialBatchDTO dto : dtos) {
            if (dto == null) {
                continue;
            }
            if (hasText(dto.getOwnerCustomerId())) {
                String ownerName = customerNames.get(dto.getOwnerCustomerId());
                if (hasText(ownerName)) {
                    dto.setOwnerCustomerName(ownerName);
                }
            }
            String sourceDocType = dto.getSourceDocType();
            String sourceDocId = dto.getSourceDocId();
            if (SOURCE_SALES_ORDER_CUSTOMER_SUPPLIED.equals(sourceDocType) && hasText(sourceDocId)) {
                String orderNumber = suppliedOrderNumbers.get(sourceDocId);
                if (hasText(orderNumber)) {
                    dto.setSourceDocNumber(orderNumber);
                }
            } else if (SOURCE_CUSTOMER_MATERIAL_ARRIVAL.equals(sourceDocType) && hasText(sourceDocId)) {
                CustomerMaterialArrivalNotice notice = notices.get(sourceDocId);
                if (notice != null) {
                    if (hasText(notice.getNoticeNumber())) {
                        dto.setSourceDocNumber(notice.getNoticeNumber());
                    }
                    dto.setReviewedAt(notice.getReviewedAt());
                    dto.setReviewRemark(notice.getReviewRemark());
                    if (notice.getReviewedBy() != null) {
                        dto.setReviewedByName(reviewerNames.get(notice.getReviewedBy()));
                    }
                }
            }
            AttachmentTarget target = resolveAttachmentTarget(dto);
            if (target != null && attachmentCounts.containsKey(target.entityType())) {
                Map<String, Integer> counts = attachmentCounts.get(target.entityType());
                dto.setReceiptAttachmentCount(counts.getOrDefault(target.entityId(), 0));
            }
        }
    }

    public static AttachmentTarget resolveAttachmentTarget(MaterialBatchDTO dto) {
        if (dto == null) {
            return null;
        }
        String sourceDocType = dto.getSourceDocType();
        String sourceDocId = dto.getSourceDocId();
        if (SOURCE_SALES_ORDER_CUSTOMER_SUPPLIED.equals(sourceDocType) && hasText(sourceDocId)) {
            return new AttachmentTarget(EntityType.CUSTOMER_SUPPLIED_RECEIPT, sourceDocId);
        }
        if (SOURCE_PURCHASE_RECEIVE.equals(sourceDocType) && hasText(sourceDocId)) {
            return new AttachmentTarget(EntityType.PURCHASE_RECEIPT, sourceDocId);
        }
        if (hasText(dto.getId())) {
            return new AttachmentTarget(EntityType.INVENTORY, dto.getId());
        }
        return null;
    }

    private Map<String, String> loadCustomerNames(String factoryId, Set<String> customerIds) {
        if (customerRepository == null || customerIds.isEmpty()) {
            return Map.of();
        }
        List<Customer> customers = customerRepository.findByFactoryIdAndIdIn(factoryId, customerIds);
        if (customers == null || customers.isEmpty()) {
            return Map.of();
        }
        Map<String, String> result = new HashMap<>();
        for (Customer customer : customers) {
            if (customer != null && factoryId.equals(customer.getFactoryId()) && hasText(customer.getId())) {
                result.put(customer.getId(), customer.getName());
            }
        }
        return result;
    }

    private Map<String, String> loadSuppliedOrderNumbers(String factoryId, Set<String> requirementIds) {
        if (suppliedRequirementRepository == null || requirementIds.isEmpty()) {
            return Map.of();
        }
        List<SalesOrderSuppliedMaterialRequirement> requirements =
                suppliedRequirementRepository.findWithSalesOrderByFactoryIdAndIdIn(factoryId, requirementIds);
        if (requirements == null || requirements.isEmpty()) {
            return Map.of();
        }
        Map<String, String> result = new HashMap<>();
        for (SalesOrderSuppliedMaterialRequirement req : requirements) {
            if (req == null || !factoryId.equals(req.getFactoryId()) || !hasText(req.getId())) {
                continue;
            }
            if (req.getSalesOrder() != null
                    && factoryId.equals(req.getSalesOrder().getFactoryId())
                    && hasText(req.getSalesOrder().getOrderNumber())) {
                result.put(req.getId(), req.getSalesOrder().getOrderNumber());
            }
        }
        return result;
    }

    private Map<String, CustomerMaterialArrivalNotice> loadArrivalNotices(String factoryId, Set<String> noticeIds) {
        if (arrivalNoticeRepository == null || noticeIds.isEmpty()) {
            return Map.of();
        }
        List<CustomerMaterialArrivalNotice> notices =
                arrivalNoticeRepository.findByFactoryIdAndIdIn(factoryId, noticeIds);
        if (notices == null || notices.isEmpty()) {
            return Map.of();
        }
        Map<String, CustomerMaterialArrivalNotice> result = new HashMap<>();
        for (CustomerMaterialArrivalNotice notice : notices) {
            if (notice != null && factoryId.equals(notice.getFactoryId()) && hasText(notice.getId())) {
                result.put(notice.getId(), notice);
            }
        }
        return result;
    }

    private Map<Long, String> loadReviewerNames(String factoryId, Set<Long> reviewerIds) {
        if (userRepository == null || reviewerIds.isEmpty()) {
            return Map.of();
        }
        List<User> users = userRepository.findByFactoryIdAndIdIn(factoryId, reviewerIds);
        if (users == null || users.isEmpty()) {
            return Map.of();
        }
        Map<Long, String> result = new HashMap<>();
        for (User user : users) {
            if (user != null && factoryId.equals(user.getFactoryId()) && user.getId() != null) {
                result.put(user.getId(), user.getFullName());
            }
        }
        return result;
    }

    private Map<EntityType, Map<String, Integer>> loadAttachmentCounts(
            String factoryId,
            Map<EntityType, Set<String>> attachmentKeysByType) {
        if (attachmentRepository == null || attachmentKeysByType.isEmpty()) {
            return Map.of();
        }
        Map<EntityType, Map<String, Integer>> result = new EnumMap<>(EntityType.class);
        for (Map.Entry<EntityType, Set<String>> entry : attachmentKeysByType.entrySet()) {
            if (entry.getValue().isEmpty()) {
                continue;
            }
            List<Object[]> rows = attachmentRepository.countByEntities(
                    factoryId, entry.getKey(), new ArrayList<>(entry.getValue()));
            Map<String, Integer> counts = new HashMap<>();
            if (rows != null) {
                for (Object[] row : rows) {
                    if (row != null && row.length >= 2 && row[0] instanceof String id && row[1] instanceof Number cnt) {
                        counts.put(id, cnt.intValue());
                    }
                }
            }
            result.put(entry.getKey(), counts);
        }
        return result;
    }

    private static boolean hasText(String value) {
        return value != null && !value.isBlank();
    }

    public record AttachmentTarget(EntityType entityType, String entityId) { }
}
