package com.cretas.aims.dto.onboarding;

import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import lombok.Data;

import java.math.BigDecimal;

@Data
public class OnboardingPolicyRequest {
    @DecimalMin("0.0001") @DecimalMax("100")
    private BigDecimal blendTolerancePp;
    @DecimalMin("0.01") @DecimalMax("1000") @jakarta.validation.constraints.Digits(integer = 4, fraction = 2)
    private BigDecimal costVariancePercent;
    private Boolean ccpAffectedBatchImmutable;
}
