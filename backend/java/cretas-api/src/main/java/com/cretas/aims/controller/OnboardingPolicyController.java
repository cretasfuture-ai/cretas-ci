package com.cretas.aims.controller;

import com.cretas.aims.config.RequireRole;
import com.cretas.aims.dto.common.ApiResponse;
import com.cretas.aims.dto.onboarding.OnboardingPolicyRequest;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.repository.FactoryRepository;
import com.cretas.aims.service.onboarding.OnboardingPolicy;
import com.cretas.aims.service.onboarding.OnboardingPolicyService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

/** Factory-scoped onboarding controls; platform bypass is restricted to authorized platform admins. */
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/mobile/{factoryId}/onboarding/policy")
public class OnboardingPolicyController {
    private final OnboardingPolicyService service;
    private final FactoryRepository factories;

    @GetMapping
    @RequireRole({"factory_super_admin", "super_admin", "platform_admin"})
    public ApiResponse<OnboardingPolicy> get(@PathVariable String factoryId) {
        authorize(factoryId);
        return ApiResponse.success(service.resolve(factoryId));
    }

    @PutMapping
    @RequireRole({"factory_super_admin", "super_admin", "platform_admin"})
    public ApiResponse<OnboardingPolicy> update(@PathVariable String factoryId,
                                                 @Valid @RequestBody OnboardingPolicyRequest request) {
        authorize(factoryId);
        if (Boolean.FALSE.equals(request.getCcpAffectedBatchImmutable())) {
            throw new com.cretas.aims.exception.BusinessException(400,
                    "CCP 影响批次及其下游必须保持不可变");
        }
        return ApiResponse.success(service.update(factoryId, request.getBlendTolerancePp(), request.getCostVariancePercent()));
    }

    private void authorize(String factoryId) {
        requireAdmin(factoryId);
        if (!factories.existsById(factoryId)) {
            throw new com.cretas.aims.exception.BusinessException(404, "工厂不存在");
        }
    }

    static void requireAdmin(String factoryId) {
        AuthenticatedActor actor = AuthenticatedActor.fromCurrentRequest().orElse(null);
        boolean authorizedPlatformAdmin = org.springframework.web.context.request.RequestContextHolder.getRequestAttributes()
                instanceof org.springframework.web.context.request.ServletRequestAttributes context
                && com.cretas.aims.security.PlatformRoleBoundary.hasCrossFactoryAuthority(context.getRequest());
        if (actor == null || (!authorizedPlatformAdmin
                && !(actor.type() == com.cretas.aims.security.AuthenticatedActorType.FACTORY_USER
                && "factory_super_admin".equals(actor.role()) && factoryId.equals(actor.factoryId())))) {
            throw new com.cretas.aims.exception.BusinessException(403, "仅限工厂负责人或获授权的平台管理员访问入驻策略");
        }
        if (factoryId.isBlank() || java.util.Set.of("*", "GLOBAL", "PLATFORM", "SHARED")
                .contains(factoryId.toUpperCase(java.util.Locale.ROOT))) {
            throw new com.cretas.aims.exception.BusinessException(404, "工厂不存在");
        }
    }
}
