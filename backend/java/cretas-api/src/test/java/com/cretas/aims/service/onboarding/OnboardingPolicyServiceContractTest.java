package com.cretas.aims.service.onboarding;

import com.cretas.aims.entity.FactoryFeatureConfig;
import com.cretas.aims.repository.FactoryFeatureConfigRepository;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class OnboardingPolicyServiceContractTest {
    @Test
    void corruptFalseCCPValueReadsAsTrueAndFactoryScopeIsBound() {
        FactoryFeatureConfig row = FactoryFeatureConfig.builder().factoryId("F001")
                .moduleId(OnboardingPolicyService.MODULE_ID).config(new HashMap<>(java.util.Map.of(
                        OnboardingPolicyService.KEY_BLEND_TOLERANCE_PP, "2",
                        OnboardingPolicyService.KEY_CCP_AFFECTED_BATCH_IMMUTABLE, false))).build();
        FactoryFeatureConfigRepository repo = mock(FactoryFeatureConfigRepository.class);
        when(repo.findByFactoryIdAndModuleIdAndDeletedAtIsNull("F001", OnboardingPolicyService.MODULE_ID))
                .thenReturn(Optional.of(row));
        var costs = mock(com.cretas.aims.repository.bom.ProductCostVarianceConfigRepository.class);
        var thresholds = mock(com.cretas.aims.service.canvas.FactoryThresholdValueWriter.class);
        OnboardingPolicyService service = new OnboardingPolicyService(repo, costs, thresholds,
                mock(org.springframework.jdbc.core.JdbcTemplate.class));

        OnboardingPolicy policy = service.resolve("F001");

        assertThat(policy.ccpAffectedBatchImmutable()).isTrue();
        assertThat(policy.blendTolerancePp()).isEqualByComparingTo(new BigDecimal("2"));
        service.update("F001", BigDecimal.ONE, new BigDecimal("12.5"));
        verify(costs).save(argThat(c -> "F001".equals(c.getFactoryId()) && c.getProductTypeId() == null
                && c.getVarianceThreshold().compareTo(new BigDecimal("12.5")) == 0));
        verifyNoInteractions(thresholds);
        verify(repo, never()).findByFactoryIdAndModuleIdAndDeletedAtIsNull("F002", OnboardingPolicyService.MODULE_ID);
    }
}
