package com.cretas.aims.service.quality.release;

import com.cretas.aims.entity.ProductType;
import com.cretas.aims.entity.enums.TransferItemType;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch.Status;
import com.cretas.aims.entity.inventory.InternalTransfer;
import com.cretas.aims.entity.inventory.InternalTransferItem;
import com.cretas.aims.entity.quality.QcReleaseRecord;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.MaterialBatchRepository;
import com.cretas.aims.repository.ProductTypeRepository;
import com.cretas.aims.repository.RawMaterialTypeRepository;
import com.cretas.aims.repository.SemiFinishedInventoryRepository;
import com.cretas.aims.repository.inventory.FinishedGoodsBatchRepository;
import com.cretas.aims.repository.inventory.InternalTransferItemRepository;
import com.cretas.aims.repository.inventory.InternalTransferRepository;
import com.cretas.aims.repository.quality.QcReleaseRecordRepository;
import com.cretas.aims.service.MaterialBatchService;
import com.cretas.aims.service.factory.WarehouseResolver;
import com.cretas.aims.service.inventory.impl.TransferServiceImpl;
import com.cretas.aims.service.quality.FinishedGoodsRecallGuard;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * Contract tests for B354 (recalled/frozen transfer arrival quarantine & clear release error messages)
 * and B864 (pre-reserved PENDING_INSPECTION finished-goods batches remain visible in QC release pending list).
 */
class TransferRecallAndReleaseContractTest {

    private static final String SRC_FACTORY = "F-SRC";
    private static final String DST_FACTORY = "F-DST";

    private SemiFinishedInventoryRepository semiRepo;
    private MaterialBatchRepository materialRepo;
    private FinishedGoodsBatchRepository fgRepo;
    private ProductTypeRepository productRepo;
    private QcReleaseRecordRepository recordRepo;
    private FinishedGoodsRecallGuard recallGuard;
    private QcReleaseService releaseService;

    @BeforeEach
    void setUp() {
        semiRepo = mock(SemiFinishedInventoryRepository.class);
        materialRepo = mock(MaterialBatchRepository.class);
        fgRepo = mock(FinishedGoodsBatchRepository.class);
        productRepo = mock(ProductTypeRepository.class);
        recordRepo = mock(QcReleaseRecordRepository.class);
        recallGuard = mock(FinishedGoodsRecallGuard.class);
        releaseService = new QcReleaseService(semiRepo, materialRepo, fgRepo, productRepo, recordRepo);
        ReflectionTestUtils.setField(releaseService, "finishedGoodsRecallGuard", recallGuard);
        when(semiRepo.findByFactoryIdAndInspectionStatusForRelease(any(), any())).thenReturn(List.of());
        when(materialRepo.findWipBatchesByFactoryIdAndStatus(any(), any())).thenReturn(List.of());
        when(materialRepo.findRawBatchesByFactoryIdAndStatus(any(), any())).thenReturn(List.of());
    }

    private FinishedGoodsBatch fg(String id, String factory, String status, String produced, String reserved) {
        FinishedGoodsBatch b = new FinishedGoodsBatch();
        b.setId(id);
        b.setFactoryId(factory);
        b.setBatchNumber("FG-" + id);
        b.setProductTypeId("PT-1");
        b.setProductName("卤猪蹄");
        b.setUnit("kg");
        b.setWarehouseId("WH-1");
        b.setStatus(status);
        b.setProducedQuantity(new BigDecimal(produced));
        b.setShippedQuantity(BigDecimal.ZERO);
        b.setReservedQuantity(new BigDecimal(reserved));
        return b;
    }

    @Test
    void releasingRecalledFrozenBatchReportsRecallReasonInsteadOfNotPending() {
        FinishedGoodsBatch batch = fg("recalled-frozen", DST_FACTORY, Status.FROZEN, "10", "0");
        when(fgRepo.findByIdAndFactoryIdForUpdate("recalled-frozen", DST_FACTORY)).thenReturn(Optional.of(batch));
        when(recallGuard.hasRecallRecord(batch)).thenReturn(true);

        assertThatThrownBy(() -> releaseService.decide(DST_FACTORY,
                new QcReleaseService.DecisionCommand(QcReleaseRecord.TargetType.FINISHED_GOODS,
                        "recalled-frozen", QcReleaseRecord.Decision.RELEASED, "复检"),
                1L, "QA"))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getCode()).isEqualTo(409);
                    assertThat(e.getErrorCode()).isEqualTo(QcReleaseService.CODE_BLOCKED_BY_RECALL);
                    assertThat(e.getMessage()).contains("召回").doesNotContain("当前不是待检状态");
                    assertThat(e.getActionHint()).isNotBlank();
                });
    }

    @Test
    void releasingRecalledDefectiveBatchReportsRecallReasonInsteadOfNotPending() {
        FinishedGoodsBatch batch = fg("recalled-defective", DST_FACTORY, Status.DEFECTIVE, "10", "0");
        when(fgRepo.findByIdAndFactoryIdForUpdate("recalled-defective", DST_FACTORY)).thenReturn(Optional.of(batch));
        when(recallGuard.hasRecallRecord(batch)).thenReturn(true);

        assertThatThrownBy(() -> releaseService.decide(DST_FACTORY,
                new QcReleaseService.DecisionCommand(QcReleaseRecord.TargetType.FINISHED_GOODS,
                        "recalled-defective", QcReleaseRecord.Decision.RELEASED, "复检"),
                1L, "QA"))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getCode()).isEqualTo(409);
                    assertThat(e.getErrorCode()).isEqualTo(QcReleaseService.CODE_BLOCKED_BY_RECALL);
                    assertThat(e.getMessage()).contains("召回").doesNotContain("当前不是待检状态");
                    assertThat(e.getActionHint()).isNotBlank();
                });
    }

    @Test
    void releasingFrozenBatchWithoutRecallLinkReportsFrozenReason() {
        FinishedGoodsBatch batch = fg("frozen-only", DST_FACTORY, Status.FROZEN, "10", "0");
        when(fgRepo.findByIdAndFactoryIdForUpdate("frozen-only", DST_FACTORY)).thenReturn(Optional.of(batch));
        when(recallGuard.hasRecallRecord(batch)).thenReturn(false);

        assertThatThrownBy(() -> releaseService.decide(DST_FACTORY,
                new QcReleaseService.DecisionCommand(QcReleaseRecord.TargetType.FINISHED_GOODS,
                        "frozen-only", QcReleaseRecord.Decision.RELEASED, "复检"),
                1L, "QA"))
                .isInstanceOfSatisfying(BusinessException.class, e -> {
                    assertThat(e.getCode()).isEqualTo(409);
                    assertThat(e.getErrorCode()).isEqualTo(QcReleaseService.CODE_BLOCKED_BY_FROZEN);
                    assertThat(e.getMessage()).contains("冻结").doesNotContain("当前不是待检状态");
                    assertThat(e.getActionHint()).isNotBlank();
                });
    }

    @Test
    void pendingListIncludesFullyReservedPendingInspectionBatchByPhysicalBalance() {
        FinishedGoodsBatch reservedPending = fg("PB-PP-AUTO-1", DST_FACTORY, Status.PENDING_INSPECTION, "12", "12");
        FinishedGoodsBatch emptiedPending = fg("PB-PP-AUTO-EMPTY", DST_FACTORY, Status.PENDING_INSPECTION, "0", "0");
        when(fgRepo.findByFactoryIdAndStatusForRelease(DST_FACTORY, Status.PENDING_INSPECTION))
                .thenReturn(List.of(reservedPending, emptiedPending));
        ProductType pt = new ProductType();
        pt.setId("PT-1");
        pt.setName("卤猪蹄");
        when(productRepo.findByFactoryIdAndIdIn(any(), any())).thenReturn(List.of(pt));

        List<QcReleaseService.PendingItem> pending = releaseService.listPending(DST_FACTORY);
        assertThat(pending).singleElement().satisfies(item -> {
            assertThat(item.targetId()).isEqualTo("PB-PP-AUTO-1");
            assertThat(item.quantity()).isEqualByComparingTo("12");
            assertThat(item.unit()).isEqualTo("kg");
        });
    }

    @Test
    void transferArrivalQuarantinesWhenSourceIsRecalledOrFrozenInTransit() {
        InternalTransferRepository transferRepo = mock(InternalTransferRepository.class);
        InternalTransferItemRepository itemRepo = mock(InternalTransferItemRepository.class);
        WarehouseResolver warehouseResolver = mock(WarehouseResolver.class);
        TransferServiceImpl service = new TransferServiceImpl(
                transferRepo, itemRepo, materialRepo, fgRepo,
                mock(ApplicationEventPublisher.class), mock(MaterialBatchService.class),
                mock(RawMaterialTypeRepository.class));
        ReflectionTestUtils.setField(service, "warehouseResolver", warehouseResolver);
        ReflectionTestUtils.setField(service, "finishedGoodsRecallGuard", recallGuard);
        when(warehouseResolver.resolveLogisticsId(DST_FACTORY)).thenReturn("WH-LOG");

        FinishedGoodsBatch savedHolder = new FinishedGoodsBatch();
        when(fgRepo.save(any(FinishedGoodsBatch.class))).thenAnswer(inv -> {
            FinishedGoodsBatch b = inv.getArgument(0);
            b.setId("dst-id");
            savedHolder.setStatus(b.getStatus());
            savedHolder.setRemark(b.getRemark());
            return b;
        });

        InternalTransfer transfer = new InternalTransfer();
        transfer.setId("TRF-1");
        transfer.setTransferNumber("TRF-20261226-0001");
        InternalTransferItem item = new InternalTransferItem();
        item.setId(1L);
        item.setTransfer(transfer);
        item.setTransferId("TRF-1");
        item.setItemType(TransferItemType.FINISHED_GOODS);
        item.setProductTypeId("PT-1");
        item.setItemName("卤猪蹄");
        item.setQuantity(new BigDecimal("10"));
        item.setReceivedQuantity(new BigDecimal("10"));
        item.setUnit("kg");
        item.setSourceBatchId("src-batch");

        // Case 1: source recalled while in transit -> DEFECTIVE with recall remark
        FinishedGoodsBatch recalledSrc = fg("src-batch", SRC_FACTORY, Status.FROZEN, "10", "0");
        when(fgRepo.findByIdAndFactoryIdForUpdate("src-batch", SRC_FACTORY)).thenReturn(Optional.of(recalledSrc));
        when(recallGuard.hasRecallRecord(recalledSrc)).thenReturn(true);
        ReflectionTestUtils.invokeMethod(service, "createTargetInventory",
                DST_FACTORY, "WH-LOG", item, 1L, List.of(), SRC_FACTORY);
        assertThat(savedHolder.getStatus()).isEqualTo(Status.DEFECTIVE);
        assertThat(savedHolder.getRemark()).contains("召回").contains("TRF-20261226-0001");

        // Case 2: source frozen while in transit (without recall link) -> DEFECTIVE with frozen remark
        FinishedGoodsBatch frozenSrc = fg("src-batch", SRC_FACTORY, Status.FROZEN, "10", "0");
        when(fgRepo.findByIdAndFactoryIdForUpdate("src-batch", SRC_FACTORY)).thenReturn(Optional.of(frozenSrc));
        when(recallGuard.hasRecallRecord(frozenSrc)).thenReturn(false);
        ReflectionTestUtils.invokeMethod(service, "createTargetInventory",
                DST_FACTORY, "WH-LOG", item, 1L, List.of(), SRC_FACTORY);
        assertThat(savedHolder.getStatus()).isEqualTo(Status.DEFECTIVE);
        assertThat(savedHolder.getRemark()).contains("冻结").contains("TRF-20261226-0001");

        // Case 3: control -> available source stays AVAILABLE
        FinishedGoodsBatch okSrc = fg("src-batch", SRC_FACTORY, Status.AVAILABLE, "10", "0");
        when(fgRepo.findByIdAndFactoryIdForUpdate("src-batch", SRC_FACTORY)).thenReturn(Optional.of(okSrc));
        when(recallGuard.hasRecallRecord(okSrc)).thenReturn(false);
        ReflectionTestUtils.invokeMethod(service, "createTargetInventory",
                DST_FACTORY, "WH-LOG", item, 1L, List.of(), SRC_FACTORY);
        assertThat(savedHolder.getStatus()).isEqualTo(Status.AVAILABLE);
    }
}
