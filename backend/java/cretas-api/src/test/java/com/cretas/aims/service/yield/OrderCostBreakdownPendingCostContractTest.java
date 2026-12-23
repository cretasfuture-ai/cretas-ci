package com.cretas.aims.service.yield;

import com.cretas.aims.dto.finance.report.ShippedGrossProfitDTO;
import com.cretas.aims.dto.yield.BatchYieldDTO;
import com.cretas.aims.entity.ProductionBatch;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.service.production.PendingProductionCost;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.NoSuchBeanDefinitionException;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class OrderCostBreakdownPendingCostContractTest {
    private final ApplicationContextRunner context = new ApplicationContextRunner()
            .withInitializer(ctx -> {
                for (Class<?> type : OrderCostBreakdownService.class.getConstructors()[0].getParameterTypes()) {
                    if (type != PendingProductionCost.class) {
                        ctx.getBeanFactory().registerSingleton(type.getName(), mock(type));
                    }
                }
            })
            .withBean(OrderCostBreakdownService.class);

    @Test
    void missingPendingCostPreventsServiceStartup() {
        context.run(ctx -> assertThat(ctx.getStartupFailure())
                .hasRootCauseInstanceOf(NoSuchBeanDefinitionException.class)
                .rootCause().hasMessageContaining(PendingProductionCost.class.getName()));
    }

    @Test
    void injectedCheckerCoversEmptyPendingMixedAndCostedPlans() {
        PendingProductionCost checker = mock(PendingProductionCost.class);
        context.withBean(PendingProductionCost.class, () -> checker).run(ctx -> {
            assertThat(ctx).hasSingleBean(OrderCostBreakdownService.class);
            var service = ctx.getBean(OrderCostBreakdownService.class);
            var batches = ctx.getBean(ProductionBatchRepository.class);
            var yields = ctx.getBean(YieldReportService.class);
            when(checker.findPendingPlans("F", List.of("P"))).thenReturn(Set.of("P"));
            when(checker.findPendingPlans("F", List.of("P", "C"))).thenReturn(Set.of("P"));

            var empty = service.computeByPlan("F", "P", false);
            assertThat(empty.getCalculationStatus()).isEqualTo(ShippedGrossProfitDTO.COST_PENDING);
            assertThat(empty.getPendingProductionCostCount()).isOne();

            when(batches.findByIdAndFactoryId(1L, "F")).thenReturn(Optional.of(batch(1L, "P")));
            when(batches.findByIdAndFactoryId(2L, "F")).thenReturn(Optional.of(batch(2L, "C")));
            when(yields.getYield("F", 1L)).thenReturn(yieldWithLabor("99"));
            when(yields.getYield("F", 2L)).thenReturn(yieldWithLabor("12"));

            var pending = service.computeByBatchIds("F", "all", List.of(1L), false);
            assertThat(pending.getCalculationStatus()).isEqualTo(ShippedGrossProfitDTO.COST_PENDING);
            assertThat(pending.isHasData()).isFalse();

            var mixed = service.computeByBatchIds("F", "mixed", List.of(1L, 2L), false);
            assertThat(mixed.getPendingProductionCostCount()).isOne();
            assertThat(mixed.getLaborCost()).isEqualByComparingTo("12");

            var normal = service.computeByBatchIds("F", "normal", List.of(2L), false);
            assertThat(normal.getPendingProductionCostCount()).isZero();
            assertThat(normal.getLaborCost()).isEqualByComparingTo("12");
        });
    }

    private static ProductionBatch batch(long id, String plan) {
        var batch = new ProductionBatch();
        batch.setId(id);
        batch.setProductionPlanId(plan);
        batch.setQuantity(BigDecimal.ONE);
        return batch;
    }

    private static BatchYieldDTO yieldWithLabor(String amount) {
        return BatchYieldDTO.builder().totalLaborCost(new BigDecimal(amount)).steps(List.of()).build();
    }
}
