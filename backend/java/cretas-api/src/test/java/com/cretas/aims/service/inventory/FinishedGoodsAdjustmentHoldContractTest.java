package com.cretas.aims.service.inventory;

import com.cretas.aims.dto.inventory.AdjustFinishedGoodsRequest;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.inventory.FinishedGoodsBatchRepository;
import com.cretas.aims.service.inventory.impl.SalesServiceImpl;
import com.cretas.aims.service.quality.FinishedGoodsRecallGuard;
import com.cretas.aims.service.quality.release.QcReleaseBlocker;
import com.cretas.aims.service.quality.release.QcReleaseService;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class FinishedGoodsAdjustmentHoldContractTest {
    @ParameterizedTest
    @CsvSource({
            "0, 0, false, AVAILABLE",
            "0, 1, false, PENDING_INSPECTION",
            "1, 0, false, DEFECTIVE",
            "1, 1, false, DEFECTIVE",
            "0, 1, true,  DEFECTIVE"
    })
    void replenishDepleted(long failed, long open, boolean recalled, String expected) {
        var batches = mock(FinishedGoodsBatchRepository.class);
        var production = mock(ProductionBatchRepository.class);
        var deviations = mock(QcReleaseBlocker.class);
        var recall = mock(FinishedGoodsRecallGuard.class);
        var release = new QcReleaseService(null, null, null, null, null);
        release.setProductionBatchRepo(production);
        ReflectionTestUtils.setField(release, "releaseBlocker", deviations);
        var sales = new SalesServiceImpl(null, null, null, batches, null, null, null, null);
        ReflectionTestUtils.setField(sales, "qcReleaseService", release);
        ReflectionTestUtils.setField(sales, "finishedGoodsRecallGuard", recall);

        var batch = new FinishedGoodsBatch();
        batch.setId("FG");
        batch.setFactoryId("F");
        batch.setProductionPlanId("P");
        batch.setProducedQuantity(BigDecimal.TEN);
        batch.setShippedQuantity(BigDecimal.TEN);
        batch.setStatus(FinishedGoodsBatch.Status.DEPLETED);
        when(batches.findByIdAndFactoryId("FG", "F")).thenReturn(Optional.of(batch));
        when(batches.findByIdAndFactoryIdForUpdate("FG", "F")).thenReturn(Optional.of(batch));
        when(batches.save(batch)).thenReturn(batch);
        when(recall.staysDefectiveOnRestore(batch)).thenReturn(recalled);
        when(production.countUnclearedNotScrappedInPlans("F", Set.of("P"), "#NO-PREFIX#")).thenReturn(failed);
        when(deviations.openDeviationsForFinishedGoods("F", batch)).thenReturn(open);

        var request = new AdjustFinishedGoodsRequest(BigDecimal.ONE, "补量", AdjustFinishedGoodsRequest.ReferenceType.OTHER);
        var result = sales.adjustFinishedGoodsQuantity("F", "FG", request, 1L);
        assertThat(result.physicalBalance()).isEqualByComparingTo(BigDecimal.ONE);
        assertThat(result.getStatus()).isEqualTo(expected);
        var order = inOrder(batches, recall);
        order.verify(batches).findByIdAndFactoryIdForUpdate("FG", "F");
        order.verify(recall).staysDefectiveOnRestore(batch);
        order.verify(batches).save(batch);
        if (recalled) {
            verifyNoInteractions(production, deviations);
        }
    }
}
