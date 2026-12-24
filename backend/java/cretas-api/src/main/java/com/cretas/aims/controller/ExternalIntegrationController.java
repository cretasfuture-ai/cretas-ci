package com.cretas.aims.controller;

import com.cretas.aims.annotation.RequirePermission;
import com.cretas.aims.dto.common.ApiResponse;
import com.cretas.aims.dto.integration.ExternalSalesOrderPageDTO;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.security.BusinessRowScope;
import com.cretas.aims.security.DataScopeRouteInterceptor;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 统一原型迁移 P10: 工厂端只读看外部软件 (授权状态、外部数据时点、报工对照)。
 * 工厂作用域由 JwtAuthInterceptor 的租户闸保证; 服务层再按 factoryId 过滤并校验授权行 (没授权 = 404)。
 * ⛔ 这里没有任何写入口: 授权只由平台改, 快照只由本机推送写。
 */
@RestController
@RequestMapping("/api/mobile/{factoryId}/external-integrations")
@RequiredArgsConstructor
public class ExternalIntegrationController {

    private final ExternalIntegrationService service;

    /** Optional for direct controller contract tests; production supplies the row-scope guard. */
    @Autowired(required = false)
    private BusinessRowScope businessRowScope;

    @GetMapping
    @RequirePermission({"production:read"})
    public ApiResponse<List<ExternalIntegrationService.IntegrationView>> list(@PathVariable String factoryId) {
        return ApiResponse.success(service.factoryView(factoryId));
    }

    @GetMapping("/{system}/report-comparison")
    @RequirePermission({"production:read"})
    public ApiResponse<ExternalIntegrationService.Comparison> reportComparison(@PathVariable String factoryId,
                                                                               @PathVariable String system) {
        return ApiResponse.success(service.reportComparison(factoryId, system));
    }

    @GetMapping("/{system}/data-issues")
    @RequirePermission({"production:read"})
    public ApiResponse<ExternalIntegrationService.DataIssues> dataIssues(@PathVariable String factoryId,
                                                                         @PathVariable String system) {
        return ApiResponse.success(service.dataIssues(factoryId, system));
    }

    @GetMapping("/{system}/sales-orders")
    @RequirePermission({"sales:read_write", "sales:read"})
    public ApiResponse<ExternalSalesOrderPageDTO> salesOrders(@PathVariable String factoryId,
                                                               @PathVariable String system,
                                                               @RequestParam(defaultValue = "1") int page,
                                                               @RequestParam(defaultValue = "20") int size) {
        requireFactoryWideScope(factoryId);
        return ApiResponse.success(service.salesOrders(factoryId, system, page, size));
    }

    private void requireFactoryWideScope(String factoryId) {
        if (businessRowScope == null) {
            throw new BusinessException(503, "数据范围组件未就绪，访问已停止")
                    .withHint("请稍后重试；若持续失败请联系管理员");
        }
        List<Long> creatorIds = BusinessRowScope.recordCreators(businessRowScope, factoryId);
        if (creatorIds != null) {
            throw new BusinessException(403, "当前数据范围不是全工厂，不能查看外部销售订单快照")
                    .withCode(DataScopeRouteInterceptor.DATA_SCOPE_UNSUPPORTED)
                    .withHint("请工厂总监在网页后台「角色权限 → 数据范围」调整本岗位");
        }
    }
}
