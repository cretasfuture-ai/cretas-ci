package com.cretas.aims.dto.inventory;

import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.math.BigDecimal;
import java.util.List;

/**
 * B039: Request payload for weight-based purchase order cost allocation.
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class AllocatePurchaseOrderCostRequest {

    @DecimalMin(value = "0", message = "运费不能为负数")
    private BigDecimal freightCost;

    @DecimalMin(value = "0", message = "杂费不能为负数")
    private BigDecimal miscCost;

    /** Optimistic lock version for concurrent edit protection. */
    private Long version;

    @Valid
    private List<ItemWeight> itemWeights;

    @Data
    @NoArgsConstructor
    @AllArgsConstructor
    public static class ItemWeight {
        @NotNull(message = "明细行ID不能为空")
        private Long itemId;

        @DecimalMin(value = "0", message = "分摊重量不能为负数")
        private BigDecimal weightKg;
    }
}
