package com.cretas.aims.dto.integration;

/** Public, non-financial projection of one external sales-order line. */
public record ExternalSalesOrderItemDTO(
        String orderNo,
        String orderDate,
        String productName,
        String quantity) {
}
