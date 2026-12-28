package com.cretas.aims.service.inventory;

import com.cretas.aims.entity.enums.TransferItemType;
import com.cretas.aims.entity.enums.TransferStatus;
import com.cretas.aims.entity.enums.TransferType;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch.Status;
import com.cretas.aims.entity.inventory.InternalTransfer;
import com.cretas.aims.entity.inventory.InternalTransferItem;
import com.cretas.aims.entity.inventory.WarehouseTransferMovement;
import com.cretas.aims.repository.MaterialBatchRepository;
import com.cretas.aims.repository.RawMaterialTypeRepository;
import com.cretas.aims.repository.inventory.FinishedGoodsBatchRepository;
import com.cretas.aims.repository.inventory.InternalTransferItemRepository;
import com.cretas.aims.repository.inventory.InternalTransferRepository;
import com.cretas.aims.repository.inventory.WarehouseTransferMovementRepository;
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
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * B354 contract tests exercising the real cross-factory {@link TransferServiceImpl#confirmTransfer}
 * entry point (RECEIVED -> CONFIRMED) when source finished-goods batches were recalled or frozen
 * while the transfer was in transit.
 */
class TransferInTransitRecallConfirmContractTest {

    private static final String SRC_FACTORY = "F-SRC";
    private static final String DST_FACTORY = "F-DST";
    private static final String TRANSFER_ID = "TRF-CROSS-354";
    private static final String TRANSFER_NO = "TRF-20261228-0354";

    private InternalTransferRepository transferRepo;
    private FinishedGoodsBatchRepository fgRepo;
    private WarehouseTransferMovementRepository movementRepo;
    private FinishedGoodsRecallGuard recallGuard;
    private TransferServiceImpl service;

    @BeforeEach
    void setUp() {
        transferRepo = mock(InternalTransferRepository.class);
        InternalTransferItemRepository itemRepo = mock(InternalTransferItemRepository.class);
        MaterialBatchRepository materialRepo = mock(MaterialBatchRepository.class);
        fgRepo = mock(FinishedGoodsBatchRepository.class);
        movementRepo = mock(WarehouseTransferMovementRepository.class);
        recallGuard = mock(FinishedGoodsRecallGuard.class);
        WarehouseResolver warehouseResolver = mock(WarehouseResolver.class);

        service = new TransferServiceImpl(
                transferRepo, itemRepo, materialRepo, fgRepo,
                mock(ApplicationEventPublisher.class), mock(MaterialBatchService.class),
                mock(RawMaterialTypeRepository.class));
        ReflectionTestUtils.setField(service, "warehouseMovementRepository", movementRepo);
        ReflectionTestUtils.setField(service, "warehouseResolver", warehouseResolver);
        ReflectionTestUtils.setField(service, "finishedGoodsRecallGuard", recallGuard);
        when(warehouseResolver.resolveLogisticsId(DST_FACTORY)).thenReturn("WH-DST");
        when(transferRepo.save(any(InternalTransfer.class))).thenAnswer(inv -> inv.getArgument(0));
    }

    private InternalTransfer crossFactoryReceivedTransfer(String firstSourceBatchId) {
        InternalTransfer transfer = new InternalTransfer();
        transfer.setId(TRANSFER_ID);
        transfer.setTransferNumber(TRANSFER_NO);
        transfer.setTransferType(TransferType.HQ_TO_BRANCH);
        transfer.setSourceFactoryId(SRC_FACTORY);
        transfer.setTargetFactoryId(DST_FACTORY);
        transfer.setSourceWarehouseId("WH-SRC");
        transfer.setTargetWarehouseId("WH-DST");
        transfer.setStatus(TransferStatus.RECEIVED);

        InternalTransferItem item = new InternalTransferItem();
        item.setId(101L);
        item.setTransfer(transfer);
        item.setTransferId(TRANSFER_ID);
        item.setItemType(TransferItemType.FINISHED_GOODS);
        item.setProductTypeId("PT-1");
        item.setItemName("酱牛肉");
        item.setQuantity(new BigDecimal("20"));
        item.setReceivedQuantity(new BigDecimal("20"));
        item.setUnit("kg");
        item.setSourceBatchId(firstSourceBatchId);
        transfer.setItems(List.of(item));

        when(transferRepo.findByIdAndEitherFactoryId(TRANSFER_ID, DST_FACTORY)).thenReturn(Optional.of(transfer));
        return transfer;
    }

    private WarehouseTransferMovement dispatch(String sourceBatchId, String qty) {
        WarehouseTransferMovement m = new WarehouseTransferMovement();
        m.setFactoryId(SRC_FACTORY);
        m.setTransferId(TRANSFER_ID);
        m.setTransferItemId(101L);
        m.setKind(WarehouseTransferMovement.Kind.DISPATCH);
        m.setSourceBatchId(sourceBatchId);
        m.setQuantity(new BigDecimal(qty));
        m.setUnit("kg");
        return m;
    }

    private FinishedGoodsBatch batch(String id, String factoryId, String status) {
        FinishedGoodsBatch b = new FinishedGoodsBatch();
        b.setId(id);
        b.setFactoryId(factoryId);
        b.setBatchNumber("FG-" + id);
        b.setProductTypeId("PT-1");
        b.setProductName("酱牛肉");
        b.setUnit("kg");
        b.setStatus(status);
        b.setProducedQuantity(new BigDecimal("20"));
        b.setShippedQuantity(BigDecimal.ZERO);
        b.setReservedQuantity(BigDecimal.ZERO);
        return b;
    }

    private FinishedGoodsBatch captureSavedTarget() {
        FinishedGoodsBatch saved = new FinishedGoodsBatch();
        when(fgRepo.save(any(FinishedGoodsBatch.class))).thenAnswer(inv -> {
            FinishedGoodsBatch arg = inv.getArgument(0);
            arg.setId("dst-batch-new");
            saved.setFactoryId(arg.getFactoryId());
            saved.setStatus(arg.getStatus());
            saved.setRemark(arg.getRemark());
            saved.setProducedQuantity(arg.getProducedQuantity());
            return arg;
        });
        return saved;
    }

    @Test
    void nonRecalledInTransitTransferCreatesAvailableReceivingBatch() {
        crossFactoryReceivedTransfer("src-ok");
        when(movementRepo.findByTransferIdAndKindOrderByIdAsc(TRANSFER_ID, WarehouseTransferMovement.Kind.DISPATCH))
                .thenReturn(List.of(dispatch("src-ok", "20")));
        FinishedGoodsBatch srcOk = batch("src-ok", SRC_FACTORY, Status.AVAILABLE);
        when(fgRepo.findByIdAndFactoryIdForUpdate("src-ok", SRC_FACTORY)).thenReturn(Optional.of(srcOk));
        when(recallGuard.hasRecallRecord(srcOk)).thenReturn(false);
        FinishedGoodsBatch saved = captureSavedTarget();

        InternalTransfer confirmed = service.confirmTransfer(DST_FACTORY, TRANSFER_ID, 8L);

        assertThat(confirmed.getStatus()).isEqualTo(TransferStatus.CONFIRMED);
        assertThat(saved.getFactoryId()).isEqualTo(DST_FACTORY);
        assertThat(saved.getStatus()).isEqualTo(Status.AVAILABLE);
        assertThat(saved.getRemark()).isNull();
        verify(fgRepo).findByIdAndFactoryIdForUpdate("src-ok", SRC_FACTORY);
    }

    @Test
    void recalledInTransitSecondAllocatedBatchQuarantinesReceivingBatch() {
        crossFactoryReceivedTransfer("src-ok");
        when(movementRepo.findByTransferIdAndKindOrderByIdAsc(TRANSFER_ID, WarehouseTransferMovement.Kind.DISPATCH))
                .thenReturn(List.of(dispatch("src-ok", "12"), dispatch("src-recalled", "8")));
        FinishedGoodsBatch srcOk = batch("src-ok", SRC_FACTORY, Status.AVAILABLE);
        FinishedGoodsBatch srcRecalled = batch("src-recalled", SRC_FACTORY, Status.AVAILABLE);
        when(fgRepo.findByIdAndFactoryIdForUpdate("src-ok", SRC_FACTORY)).thenReturn(Optional.of(srcOk));
        when(fgRepo.findByIdAndFactoryIdForUpdate("src-recalled", SRC_FACTORY)).thenReturn(Optional.of(srcRecalled));
        when(recallGuard.hasRecallRecord(srcOk)).thenReturn(false);
        when(recallGuard.hasRecallRecord(srcRecalled)).thenReturn(true);
        FinishedGoodsBatch saved = captureSavedTarget();

        InternalTransfer confirmed = service.confirmTransfer(DST_FACTORY, TRANSFER_ID, 8L);

        assertThat(confirmed.getStatus()).isEqualTo(TransferStatus.CONFIRMED);
        assertThat(saved.getFactoryId()).isEqualTo(DST_FACTORY);
        assertThat(saved.getStatus()).isEqualTo(Status.DEFECTIVE).isNotEqualTo(Status.AVAILABLE);
        assertThat(saved.getRemark()).contains("召回").contains(TRANSFER_NO);
        assertThat(confirmed.getItems().get(0).getTargetBatchId()).isEqualTo("dst-batch-new");
        verify(fgRepo).findByIdAndFactoryIdForUpdate("src-ok", SRC_FACTORY);
        verify(fgRepo).findByIdAndFactoryIdForUpdate("src-recalled", SRC_FACTORY);
    }

    @Test
    void frozenInTransitSourceBatchQuarantinesReceivingBatch() {
        crossFactoryReceivedTransfer("src-frozen");
        when(movementRepo.findByTransferIdAndKindOrderByIdAsc(TRANSFER_ID, WarehouseTransferMovement.Kind.DISPATCH))
                .thenReturn(List.of(dispatch("src-frozen", "20")));
        FinishedGoodsBatch srcFrozen = batch("src-frozen", SRC_FACTORY, Status.FROZEN);
        when(fgRepo.findByIdAndFactoryIdForUpdate("src-frozen", SRC_FACTORY)).thenReturn(Optional.of(srcFrozen));
        when(recallGuard.hasRecallRecord(srcFrozen)).thenReturn(false);
        FinishedGoodsBatch saved = captureSavedTarget();

        InternalTransfer confirmed = service.confirmTransfer(DST_FACTORY, TRANSFER_ID, 8L);

        assertThat(confirmed.getStatus()).isEqualTo(TransferStatus.CONFIRMED);
        assertThat(saved.getStatus()).isEqualTo(Status.DEFECTIVE).isNotEqualTo(Status.AVAILABLE);
        assertThat(saved.getRemark()).contains("冻结").contains(TRANSFER_NO);
    }
}
