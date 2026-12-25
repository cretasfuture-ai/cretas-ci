package com.cretas.aims.controller;

import com.cretas.aims.dto.common.ApiResponse;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.dto.traceability.TraceabilityDTO;
import com.cretas.aims.entity.ProductionBatch;
import com.cretas.aims.repository.LabelRepository;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.lineage.LineageEdgeOutboxRepository;
import com.cretas.aims.service.TraceabilityService;
import com.cretas.aims.service.lineage.LineageEdgeOutboxReconciler;
import com.cretas.aims.service.lineage.TraceEvidencePackService;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class TraceabilityControllerNullQuantityContractTest {

    @Test
    void mapsNullActualQuantityToNullInsteadOfZero() {
        ProductionBatchRepository batchRepo = mock(ProductionBatchRepository.class);
        TraceabilityController controller = new TraceabilityController(
                mock(TraceabilityService.class),
                batchRepo,
                mock(LabelRepository.class),
                mock(LineageEdgeOutboxRepository.class),
                mock(LineageEdgeOutboxReconciler.class),
                mock(TraceEvidencePackService.class));

        ProductionBatch missingQty = new ProductionBatch();
        missingQty.setBatchNumber("PB-NULL");
        missingQty.setProductName("Unknown Qty Batch");
        missingQty.setActualQuantity(null);

        ProductionBatch knownQty = new ProductionBatch();
        knownQty.setBatchNumber("PB-KNOWN");
        knownQty.setProductName("Known Qty Batch");
        knownQty.setActualQuantity(new BigDecimal("42.5"));

        when(batchRepo.findByFactoryId(eq("F006"), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of(missingQty, knownQty)));

        ApiResponse<PageResponse<TraceabilityDTO.TraceListItem>> resp =
                controller.getTraceabilityList("F006", 1, 20);

        List<TraceabilityDTO.TraceListItem> content = resp.getData().getContent();
        assertThat(content).hasSize(2);
        assertThat(content.get(0).getBatchNumber()).isEqualTo("PB-NULL");
        assertThat(content.get(0).getCompletedQuantity()).isNull();
        assertThat(content.get(1).getBatchNumber()).isEqualTo("PB-KNOWN");
        assertThat(content.get(1).getCompletedQuantity()).isEqualTo(42);
    }
}
