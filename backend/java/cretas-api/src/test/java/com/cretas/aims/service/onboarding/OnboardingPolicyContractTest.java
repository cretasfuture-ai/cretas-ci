package com.cretas.aims.service.onboarding;

import org.junit.jupiter.api.Test;

import java.math.BigDecimal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

class OnboardingPolicyContractTest {
    @Test
    void defaultsAreConservativeAndCCPImmutable() {
        OnboardingPolicy policy = OnboardingPolicy.defaults();
        assertThat(policy.blendTolerancePp()).isEqualByComparingTo("2");
        assertThat(policy.costVariancePercent()).isEqualByComparingTo("10");
        assertThat(policy.ccpAffectedBatchImmutable()).isTrue();
    }

    @Test
    void invalidThresholdsCannotBePersisted() {
        assertThatIllegalArgumentException().isThrownBy(() ->
                new OnboardingPolicy(BigDecimal.ZERO, BigDecimal.TEN, true));
        assertThatIllegalArgumentException().isThrownBy(() ->
                new OnboardingPolicy(new BigDecimal("2"), new BigDecimal("1001"), true));
    }

    @Test
    void CCPInvariantCannotBeDisabledEvenByCorruptOrLegacyValue() {
        assertThat(new OnboardingPolicy(new BigDecimal("2"), BigDecimal.TEN, false)
                .ccpAffectedBatchImmutable()).isTrue();
    }
}
