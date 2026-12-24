package com.cretas.aims.dto.integration;

import java.util.List;

/** Stable page of the latest authorized external sales-order snapshot. */
public record ExternalSalesOrderPageDTO(
        List<ExternalSalesOrderItemDTO> items,
        long total,
        int page,
        int size,
        String collectedAt,
        String snapshotId) {
}
