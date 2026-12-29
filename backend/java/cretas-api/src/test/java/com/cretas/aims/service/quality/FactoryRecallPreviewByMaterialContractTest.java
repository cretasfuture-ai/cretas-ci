package com.cretas.aims.service.quality;

import com.cretas.aims.dto.quality.FactoryRecallDTO;
import com.cretas.aims.dto.quality.FactoryRecallDTO.MatchBasis;
import com.cretas.aims.dto.quality.FactoryRecallDTO.MatchStatus;
import com.cretas.aims.dto.traceability.TraceabilityDTO;
import com.cretas.aims.entity.MaterialBatch;
import com.cretas.aims.entity.ProductionBatch;
import com.cretas.aims.entity.enums.InventoryOwnership;
import com.cretas.aims.entity.enums.MaterialBatchStatus;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.MaterialBatchRepository;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.foodsafety.RecallActionRepository;
import com.cretas.aims.repository.foodsafety.RecallEventRepository;
import com.cretas.aims.repository.inventory.FinishedGoodsBatchRepository;
import com.cretas.aims.repository.inventory.ReturnOrderRepository;
import com.cretas.aims.repository.inventory.SalesDeliveryItemRepository;
import com.cretas.aims.repository.inventory.SalesDeliveryRecordRepository;
import com.cretas.aims.repository.sales.SalesDeliveryItemBatchAllocationRepository;
import com.cretas.aims.service.LinkArrayService;
import com.cretas.aims.service.TraceabilityService;
import com.cretas.aims.service.inventory.ReturnOrderService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class FactoryRecallPreviewByMaterialContractTest {

    private static final String FACTORY = "F006";

    private RecallEventRepository eventRepo;
    private RecallActionRepository actionRepo;
    private ProductionBatchRepository productionBatchRepo;
    private MaterialBatchRepository materialBatchRepo;
    private TraceabilityService traceabilityService;
    private FactoryRecallTraceReader traceReader;
    private FactoryRecallService service;

    @BeforeEach
    void setup() {
        eventRepo = mock(RecallEventRepository.class);
        actionRepo = mock(RecallActionRepository.class);
        productionBatchRepo = mock(ProductionBatchRepository.class);
        materialBatchRepo = mock(MaterialBatchRepository.class);
        traceabilityService = mock(TraceabilityService.class);
        traceReader = mock(FactoryRecallTraceReader.class);

        service = new FactoryRecallService(
                eventRepo,
                actionRepo,
                productionBatchRepo,
                mock(FinishedGoodsBatchRepository.class),
                mock(SalesDeliveryRecordRepository.class),
                mock(SalesDeliveryItemRepository.class),
                mock(SalesDeliveryItemBatchAllocationRepository.class),
                mock(ReturnOrderRepository.class),
                mock(ReturnOrderService.class),
                traceabilityService,
                mock(LinkArrayService.class),
                new ObjectMapper());
        ReflectionTestUtils.setField(service, "materialBatchRepository", materialBatchRepo);
        ReflectionTestUtils.setField(service, "traceReader", traceReader);
    }

    @Test
    void returns404WhenMaterialBatchNotFoundAndNeverReturnsEmptyZero() {
        when(materialBatchRepo.findByFactoryIdAndBatchNumber(FACTORY, "MISSING-LOT"))
                .thenReturn(Optional.empty());

        assertThatThrownBy(() -> service.previewByMaterial(FACTORY, "  MISSING-LOT  "))
                .isInstanceOf(BusinessException.class)
                .satisfies(err -> {
                    BusinessException be = (BusinessException) err;
                    assertThat(be.getCode()).isEqualTo(404);
                    assertThat(be.getErrorCode()).isEqualTo("MATERIAL_BATCH_NOT_FOUND");
                });
        verifyNoInteractions(traceabilityService, eventRepo, actionRepo);
    }

    @Test
    void propagates503WhenLineageEngineUnavailable() {
        MaterialBatch mb = new MaterialBatch();
        mb.setId("MB-1");
        mb.setFactoryId(FACTORY);
        mb.setBatchNumber("RM-001");
        when(materialBatchRepo.findByFactoryIdAndBatchNumber(FACTORY, "RM-001"))
                .thenReturn(Optional.of(mb));
        when(traceabilityService.getImpact(FACTORY, "MATERIAL_BATCH", "MB-1", 0))
                .thenThrow(new BusinessException(503, "Lineage unavailable"));

        assertThatThrownBy(() -> service.previewByMaterial(FACTORY, "RM-001"))
                .isInstanceOf(BusinessException.class)
                .extracting(e -> ((BusinessException) e).getCode()).isEqualTo(503);
        verifyNoInteractions(eventRepo, actionRepo);
    }

    @Test
    void returnsReadOnlyImpactPreviewWithBasisFlagsGapsNullBoxExposureAndZeroWrites() {
        MaterialBatch mb = new MaterialBatch();
        mb.setId("MB-1");
        mb.setFactoryId(FACTORY);
        mb.setBatchNumber("RM-001");
        mb.setOwnership(InventoryOwnership.CUSTOMER_OWNED);
        mb.setStatus(MaterialBatchStatus.AVAILABLE);
        mb.setReceiptQuantity(new BigDecimal("100"));
        mb.setQuantityUnit("kg");
        when(materialBatchRepo.findByFactoryIdAndBatchNumber(FACTORY, "RM-001"))
                .thenReturn(Optional.of(mb));

        TraceabilityDTO.LineageGap gap = TraceabilityDTO.LineageGap.builder()
                .kind("MISSING_UPSTREAM")
                .nodeType("PRODUCTION_BATCH")
                .nodeId("10")
                .batchNumber("PB-10")
                .direction("DOWNSTREAM")
                .reason("Missing edge")
                .build();
        TraceabilityDTO.ImpactResponse impact = TraceabilityDTO.ImpactResponse.builder()
                .rootType("MATERIAL_BATCH")
                .rootId("MB-1")
                .productionBatches(List.of(TraceabilityDTO.LineageNode.builder()
                        .nodeType("PRODUCTION_BATCH").nodeId("10").batchNumber("PB-10").name("Product A").resolved(true).build(),
                        TraceabilityDTO.LineageNode.builder().nodeType("PRODUCTION_BATCH").nodeId("11").resolved(false).build()))
                .finishedBatches(List.of(TraceabilityDTO.LineageNode.builder()
                        .nodeType("FINISHED_BATCH").nodeId("FG-1").batchNumber("FG-001").name("Product A").resolved(true).build()))
                .shipments(List.of(TraceabilityDTO.LineageNode.builder()
                        .nodeType("SHIPMENT_RECORD").nodeId("SH-1").batchNumber("DLV-1").name("Customer X").quantity(5.0).unit("kg").resolved(true).build()))
                .completeness(TraceabilityDTO.LineageCompleteness.builder()
                        .status("INCOMPLETE").summary("1 gap").gaps(List.of(gap)).build())
                .boxExposure(null)
                .build();
        when(traceabilityService.getImpact(FACTORY, "MATERIAL_BATCH", "MB-1", 0)).thenReturn(impact);

        ProductionBatch pb = new ProductionBatch();
        pb.setId(10L);
        pb.setFactoryId(FACTORY);
        when(productionBatchRepo.findByIdInAndFactoryId(java.util.Set.of(10L, 11L), FACTORY)).thenReturn(List.of(pb));
        when(traceReader.read(FACTORY, pb, false)).thenReturn(new FactoryRecallDTO.TraceMatch(
                MatchStatus.PARTIAL,
                "shared",
                List.of(
                        new FactoryRecallDTO.FinishedBatchTrace("FG-1", "FG-001", "Product A",
                                MatchBasis.SHARED_LINEAGE, "Multiple producers", new BigDecimal("12"), "kg",
                                List.of(), FactoryRecallDTO.ShipmentCoverage.NOT_CHECKED, null),
                        new FactoryRecallDTO.FinishedBatchTrace("FG-2", "FG-002", "Product A",
                                MatchBasis.CANDIDATE, "Needs proof", null, "kg",
                                List.of(), FactoryRecallDTO.ShipmentCoverage.NOT_CHECKED, null)),
                null, "kg"));

        FactoryRecallDTO.MaterialBatchRecallPreview preview = service.previewByMaterial(FACTORY, "RM-001");

        assertThat(preview.getMaterialBatch().getBatchNumber()).isEqualTo("RM-001");
        assertThat(preview.getMaterialBatch().getOwnership()).isEqualTo("CUSTOMER_OWNED");
        assertThat(preview.getProductionBatches()).hasSize(2);
        org.mockito.Mockito.verify(productionBatchRepo).findByIdInAndFactoryId(java.util.Set.of(10L, 11L), FACTORY);
        org.mockito.Mockito.verifyNoMoreInteractions(productionBatchRepo);
        assertThat(preview.getFinishedBatches()).extracting(
                FactoryRecallDTO.MaterialImpactedFinishedBatch::getBatchNumber,
                FactoryRecallDTO.MaterialImpactedFinishedBatch::getBasis)
                .containsExactly(
                        org.assertj.core.groups.Tuple.tuple("FG-001", MatchBasis.SHARED_LINEAGE),
                        org.assertj.core.groups.Tuple.tuple("FG-002", MatchBasis.CANDIDATE));
        assertThat(preview.getShipments()).hasSize(1);
        assertThat(preview.getCompleteness().getGaps()).hasSize(1);
        assertThat(preview.getBoxExposure()).isNull();
        verifyNoInteractions(eventRepo, actionRepo);
    }

    @Test
    void canFreezeRootRemainsStrictForSharedLineageAndCandidate() {
        FactoryRecallTraceReader realReader = new FactoryRecallTraceReader(
                mock(ProductionBatchRepository.class),
                mock(FinishedGoodsBatchRepository.class),
                mock(com.cretas.aims.repository.lineage.BatchLineageEdgeRepository.class),
                mock(SalesDeliveryItemBatchAllocationRepository.class),
                mock(SalesDeliveryItemRepository.class),
                mock(com.cretas.aims.service.unit.UnitContractService.class),
                mock(FactoryRecallTransferReader.class));

        ProductionBatch pb = new ProductionBatch();
        pb.setProductTypeId("SKU-1");
        FinishedGoodsBatch fg = new FinishedGoodsBatch();
        fg.setProductTypeId("SKU-1");
        fg.setBatchNumber("FG-1");
        fg.setStatus(FinishedGoodsBatch.Status.AVAILABLE);

        Boolean lineageAllowed = ReflectionTestUtils.invokeMethod(realReader, "canFreezeRoot", pb, fg, MatchBasis.LINEAGE);
        Boolean sharedAllowed = ReflectionTestUtils.invokeMethod(realReader, "canFreezeRoot", pb, fg, MatchBasis.SHARED_LINEAGE);
        Boolean candidateAllowed = ReflectionTestUtils.invokeMethod(realReader, "canFreezeRoot", pb, fg, MatchBasis.CANDIDATE);
        Boolean transferAllowed = ReflectionTestUtils.invokeMethod(realReader, "canFreezeRoot", pb, fg, MatchBasis.TRANSFER_CHILD);

        assertThat(lineageAllowed).isTrue();
        assertThat(sharedAllowed).isFalse();
        assertThat(candidateAllowed).isFalse();
        assertThat(transferAllowed).isFalse();
    }
}
