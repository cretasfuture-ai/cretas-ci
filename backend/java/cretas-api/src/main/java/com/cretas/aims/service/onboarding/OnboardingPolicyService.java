package com.cretas.aims.service.onboarding;

import com.cretas.aims.entity.FactoryFeatureConfig;
import com.cretas.aims.entity.bom.ProductCostVarianceConfig;
import com.cretas.aims.repository.bom.ProductCostVarianceConfigRepository;
import com.cretas.aims.service.canvas.FactoryThresholdValueWriter;
import com.cretas.aims.service.canvas.ThresholdKeys;
import com.cretas.aims.repository.FactoryFeatureConfigRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.Map;

/** Reads and writes the onboarding policy through the existing per-factory feature-config row. */
@Service
@RequiredArgsConstructor
public class OnboardingPolicyService {
    public static final String MODULE_ID = "onboarding_policy";
    public static final String KEY_BLEND_TOLERANCE_PP = "blendTolerancePp";
    public static final String KEY_CCP_AFFECTED_BATCH_IMMUTABLE = "ccpAffectedBatchImmutable";

    private final FactoryFeatureConfigRepository repository;
    private final ProductCostVarianceConfigRepository costs;
    private final FactoryThresholdValueWriter thresholds;
    private final org.springframework.jdbc.core.JdbcTemplate jdbc;

    public OnboardingPolicy resolve(String factoryId) {
        if (factoryId == null || factoryId.isBlank()) return OnboardingPolicy.defaults();
        BigDecimal cost = costs.findByFactoryIdAndProductTypeIdIsNullAndIsActiveTrueAndDeletedAtIsNull(factoryId)
                .map(ProductCostVarianceConfig::getVarianceThreshold)
                .orElse(OnboardingPolicy.DEFAULT_COST_VARIANCE_PERCENT);
        return new OnboardingPolicy(blendTolerance(factoryId), cost, true);
    }

    public BigDecimal blendTolerance(String factoryId) {
        if (factoryId == null || factoryId.isBlank()) return OnboardingPolicy.DEFAULT_BLEND_TOLERANCE_PP;
        return repository.findByFactoryIdAndModuleIdAndDeletedAtIsNull(factoryId, MODULE_ID)
                .map(FactoryFeatureConfig::getConfig).map(c -> c.get(KEY_BLEND_TOLERANCE_PP))
                .map(OnboardingPolicyService::decimal)
                .orElse(OnboardingPolicy.DEFAULT_BLEND_TOLERANCE_PP);
    }

    @Transactional
    public OnboardingPolicy ensureDefault(String factoryId) {
        if (repository.findByFactoryIdAndModuleIdAndDeletedAtIsNull(factoryId, MODULE_ID).isPresent())
            return resolve(factoryId);
        OnboardingPolicy policy = OnboardingPolicy.defaults();
        thresholds.upsert(factoryId, ThresholdKeys.QUALITY_CCP_DEVIATION_HOLD_SCOPE, "AFFECTED_BATCH_ONLY");
        return save(factoryId, policy);
    }

    @Transactional
    public OnboardingPolicy update(String factoryId, BigDecimal blend, BigDecimal cost) {
        // Serialize first writes: a nullable product id does not uniquely constrain factory defaults.
        jdbc.queryForObject("select id from factories where id=? for update", String.class, factoryId);
        var current = resolve(factoryId);
        return save(factoryId, new OnboardingPolicy(blend == null ? current.blendTolerancePp() : blend,
                cost == null ? current.costVariancePercent() : cost, true));
    }

    private OnboardingPolicy save(String factoryId, OnboardingPolicy policy) {
        FactoryFeatureConfig row = repository.findByFactoryIdAndModuleIdAndDeletedAtIsNull(factoryId, MODULE_ID)
                .orElseGet(() -> row(factoryId, policy));
        row.setEnabled(true);
        row.setModuleName("入驻策略");
        row.setConfig(toConfig(policy));
        repository.save(row);
        var cost = costs.findByFactoryIdAndProductTypeIdIsNullAndIsActiveTrueAndDeletedAtIsNull(factoryId)
                .orElseGet(() -> ProductCostVarianceConfig.builder().factoryId(factoryId).isActive(true).build());
        cost.setVarianceThreshold(policy.costVariancePercent());
        costs.save(cost);
        return policy;
    }

    private static FactoryFeatureConfig row(String factoryId, OnboardingPolicy policy) {
        return FactoryFeatureConfig.builder().factoryId(factoryId).moduleId(MODULE_ID)
                .moduleName("入驻策略").enabled(true).config(toConfig(policy)).build();
    }

    private static Map<String, Object> toConfig(OnboardingPolicy p) {
        Map<String, Object> config = new HashMap<>();
        config.put(KEY_BLEND_TOLERANCE_PP, p.blendTolerancePp());
        config.put(KEY_CCP_AFFECTED_BATCH_IMMUTABLE, p.ccpAffectedBatchImmutable());
        return config;
    }

    private static BigDecimal decimal(Object value) {
        try {
            var n = new BigDecimal(value.toString());
            if (n.signum() > 0 && n.compareTo(BigDecimal.valueOf(100)) <= 0) return n;
        } catch (NumberFormatException ignored) {
            // Existing but malformed configuration must not be interpreted as a default.
        }
        throw new com.cretas.aims.exception.BusinessException(409, "工厂配比容差无效")
                .withHint("请联系管理员核对本厂配比容差后重试");
    }
}
