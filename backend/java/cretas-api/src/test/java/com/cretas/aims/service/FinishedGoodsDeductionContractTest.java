package com.cretas.aims.service;

import com.cretas.aims.entity.DisposalRecord;
import com.cretas.aims.entity.enums.InventoryOwnership;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.inventory.InternalTransferItemRepository;
import com.cretas.aims.repository.inventory.InternalTransferRepository;
import com.cretas.aims.repository.inventory.WarehouseTransferMovementRepository;
import com.cretas.aims.service.discipline.FactoryDisciplinePolicy;
import com.cretas.aims.service.factory.WarehouseResolver;
import com.cretas.aims.service.inventory.FinishedGoodsReservationLock;
import com.cretas.aims.service.lineage.LineageEdgeRecorder;
import com.cretas.aims.service.quality.FactoryRecallService;
import com.cretas.aims.service.quality.quarantine.QuarantineMoveService;
import com.cretas.aims.service.quality.release.QcReleaseService;
import org.springframework.context.ApplicationEventPublisher;
import com.cretas.aims.repository.DisposalRecordRepository;
import com.cretas.aims.repository.inventory.FinishedGoodsAdjustmentLogRepository;
import com.cretas.aims.repository.inventory.FinishedGoodsBatchRepository;
import com.cretas.aims.service.finance.DisposalCostAccountingService;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.doThrow;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.AdditionalAnswers.returnsFirstArg;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class FinishedGoodsDeductionContractTest {
    @ParameterizedTest
    @CsvSource({"FROZEN, 0", "DEFECTIVE, 0", "FROZEN, 2"})
    void quarantinePreservesSourceHoldAndMovesOnlyFreeStock(String status, int reserved) {
        var batches = mock(FinishedGoodsBatchRepository.class);
        var transfers = mock(InternalTransferRepository.class);
        var items = mock(InternalTransferItemRepository.class);
        var qc = mock(QcReleaseService.class);
        var policy = mock(FactoryDisciplinePolicy.class);
        var warehouses = mock(WarehouseResolver.class);
        var service = new QuarantineMoveService(batches, transfers, items,
                mock(WarehouseTransferMovementRepository.class), mock(FinishedGoodsReservationLock.class),
                qc, policy, warehouses, mock(LineageEdgeRecorder.class), mock(ApplicationEventPublisher.class),
                mock(FactoryRecallService.class));
        var source = new FinishedGoodsBatch();
        source.setId("FG");
        source.setBatchNumber("FG-1");
        source.setFactoryId("TEST");
        source.setWarehouseId("A");
        source.setProductionPlanId("PLAN");
        source.setStatus(status);
        source.setProducedQuantity(BigDecimal.TEN);
        source.setReservedQuantity(BigDecimal.valueOf(reserved));
        when(warehouses.resolveQuarantineWarehouseId("TEST")).thenReturn(Optional.of("Q"));
        when(policy.quarantineMoveMode("TEST")).thenReturn(FactoryDisciplinePolicy.QuarantineMoveMode.QUARANTINE_CHANNEL);
        doThrow(new BusinessException(409, "hold")).when(qc).assertFinishedGoodsHoldsClear("TEST", source);
        when(batches.findByIdAndFactoryIdForUpdate("FG", "TEST")).thenReturn(Optional.of(source));
        when(transfers.saveAndFlush(any())).thenAnswer(returnsFirstArg());
        when(items.saveAndFlush(any())).thenAnswer(returnsFirstArg());
        when(batches.saveAndFlush(any())).thenAnswer(call -> {
            FinishedGoodsBatch saved = call.getArgument(0);
            if (saved != source) {
                saved.setId("TARGET");
                when(batches.findById("TARGET")).thenReturn(Optional.of(saved));
            }
            return saved;
        });

        var quantity = BigDecimal.valueOf(10 - reserved);
        var move = service.moveHeldFinishedGoods("TEST", "FG", quantity, "Q", 2L);

        verify(batches).saveAndFlush(source);
        assertThat(source.getStatus()).isEqualTo(status);
        assertThat(source.physicalBalance()).isEqualByComparingTo(BigDecimal.valueOf(reserved));
        assertThat(source.getAvailableQuantity()).isZero();
        var target = batches.findById(move.targetBatchId()).orElseThrow();
        assertThat(target.getProducedQuantity()).isEqualByComparingTo(quantity);
        assertThat(target.getProductionPlanId()).isEqualTo("PLAN");
        assertThat(target.getStatus()).isEqualTo(FinishedGoodsBatch.Status.DEFECTIVE);
    }

    @ParameterizedTest
    @CsvSource({
            "DEFECTIVE, 0, false, DEFECTIVE",
            "FROZEN, 0, false, FROZEN",
            "EXPIRED, 0, false, EXPIRED",
            "AVAILABLE, 0, false, DEPLETED",
            "AVAILABLE, 2, false, AVAILABLE",
            "DEFECTIVE, 0, true, DEFECTIVE"
    })
    void approveScrapOfAllFreeStock(String status, int reserved, boolean customerOwned, String expected) {
        var records = mock(DisposalRecordRepository.class);
        var batches = mock(FinishedGoodsBatchRepository.class);
        var service = new DisposalRecordService(records, null, null, null, batches,
                mock(FinishedGoodsAdjustmentLogRepository.class));
        var accounting = mock(DisposalCostAccountingService.class);
        ReflectionTestUtils.setField(service, "disposalCostAccountingService", accounting);

        var batch = new FinishedGoodsBatch();
        batch.setId("FG");
        batch.setFactoryId("TEST");
        batch.setStatus(status);
        batch.setProducedQuantity(BigDecimal.TEN);
        batch.setShippedQuantity(BigDecimal.valueOf(3));
        batch.setSampleConsumedQuantity(BigDecimal.ONE);
        batch.setReservedQuantity(BigDecimal.valueOf(reserved));
        batch.setUnitCost(BigDecimal.ONE);
        when(batches.findByIdAndFactoryIdForUpdate("FG", "TEST")).thenReturn(Optional.of(batch));
        when(batches.findById("FG")).thenReturn(Optional.of(batch));

        var record = new DisposalRecord();
        record.setId(1L);
        record.setFactoryId("TEST");
        record.setFinishedGoodsBatchId("FG");
        record.setDisposalType("SCRAP");
        if (customerOwned) {
            batch.setOwnership(InventoryOwnership.CUSTOMER_OWNED);
            record.setCustomerConfirmedBy("test");
            record.setCustomerConfirmedAt(java.time.LocalDate.of(2026, 12, 1));
            record.setCustomerConfirmationEvidence("https://example.test/confirmed.jpg");
        }
        record.setDisposalQuantity(BigDecimal.valueOf(6 - reserved));
        when(records.findByIdAndFactoryIdForUpdate(1L, "TEST")).thenReturn(Optional.of(record));
        when(records.save(record)).thenReturn(record);

        service.approveDisposal("TEST", 1L, 2, "test", "platform_admin");

        verify(batches).save(batch);
        assertThat(batch.getProducedQuantity()).isEqualByComparingTo(BigDecimal.valueOf(4 + reserved));
        assertThat(batch.physicalBalance()).isEqualByComparingTo(BigDecimal.valueOf(reserved));
        assertThat(batch.getAvailableQuantity()).isZero();
        assertThat(batch.getStatus()).isEqualTo(expected);
        if (customerOwned) {
            assertThat(record.getActualLoss()).isZero();
            verify(accounting, never()).postApprovedDisposal(any(), any(), any());
        } else {
            assertThat(record.getActualLoss()).isEqualByComparingTo(BigDecimal.valueOf(6 - reserved));
            verify(accounting).postApprovedDisposal(record, record.getActualLoss(), 2L);
        }
    }
}
