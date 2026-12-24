package com.cretas.aims.service.onboarding;

import java.math.BigDecimal;

/** Factory-scoped controls produced by onboarding.  Defaults are deliberately code-owned. */
public record OnboardingPolicy(BigDecimal blendTolerancePp,
                               BigDecimal costVariancePercent,
                               boolean ccpAffectedBatchImmutable) {
    public static final BigDecimal DEFAULT_BLEND_TOLERANCE_PP = new BigDecimal("2");
    public static final BigDecimal DEFAULT_COST_VARIANCE_PERCENT = new BigDecimal("10");

    public OnboardingPolicy {
        blendTolerancePp = blendTolerancePp == null ? DEFAULT_BLEND_TOLERANCE_PP : blendTolerancePp;
        costVariancePercent = costVariancePercent == null ? DEFAULT_COST_VARIANCE_PERCENT : costVariancePercent;
        // CCP scope is a safety invariant, never a tenant-editable switch.
        ccpAffectedBatchImmutable = true;
        if (blendTolerancePp.signum() <= 0 || blendTolerancePp.compareTo(new BigDecimal("100")) > 0)
            throw new IllegalArgumentException("blendTolerancePp must be in (0,100]");
        if (costVariancePercent.signum() <= 0 || costVariancePercent.compareTo(new BigDecimal("1000")) > 0)
            throw new IllegalArgumentException("costVariancePercent must be in (0,1000]");
    }

    public static OnboardingPolicy defaults() {
        return new OnboardingPolicy(DEFAULT_BLEND_TOLERANCE_PP, DEFAULT_COST_VARIANCE_PERCENT, true);
    }
}
