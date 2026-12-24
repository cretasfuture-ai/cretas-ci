package com.cretas.aims.ai.tool.impl.common;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.entity.common.BusinessLink;
import com.cretas.aims.service.LinkArrayService;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.security.BusinessRowScope;
import com.cretas.aims.repository.inventory.SalesOrderRepository;
import com.cretas.aims.repository.inventory.PurchaseOrderRepository;
import com.cretas.aims.repository.inventory.ReturnOrderRepository;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.repository.ProductionBatchRepository;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.util.*;

/**
 * 业务单跨域关联查询工具 (Sprint 3 Track-F C-LINKARRAY-1).
 *
 * <p>对齐宏见 ERP linkListArray. 输入 ownerType + ownerId, 同时返回
 * outbound (我 link 了谁) + inbound (谁 link 了我) 完整列表.
 *
 * <p>Intent Code: BUSINESS_LINK_QUERY
 */
@Slf4j
@Component
public class BusinessLinkQueryTool extends AbstractBusinessTool {

    @Autowired
    private LinkArrayService linkArrayService;

    @Autowired
    private ToolRbacGuard rbacGuard;

    @Autowired
    private BusinessRowScope businessRowScope;

    @Autowired private SalesOrderRepository sales;
    @Autowired private PurchaseOrderRepository purchases;
    @Autowired private ReturnOrderRepository returns;
    @Autowired private ProductionPlanRepository plans;
    @Autowired private ProductionBatchRepository batches;

    private static final Map<String, String[]> TYPE_PERMISSIONS = Map.ofEntries(
            Map.entry("SALES_ORDER", new String[]{"sales:read", "sales:read_write"}),
            Map.entry("RETURN_ORDER", new String[]{"sales:read", "sales:read_write", "procurement:read", "procurement:read_write"}),
            Map.entry("PURCHASE_ORDER", new String[]{"procurement:read", "procurement:read_write"}),
            Map.entry("PRODUCTION_PLAN", new String[]{"production:read", "production:read_write"}),
            Map.entry("PRODUCTION_BATCH", new String[]{"production:read", "production:read_write"}),
            Map.entry("MATERIAL_REQUISITION", new String[]{"warehouse:read", "warehouse:read_write", "procurement:read", "procurement:read_write"}),
            Map.entry("SHIPMENT", new String[]{"sales:read", "sales:read_write", "warehouse:read", "warehouse:read_write"})
    );

    @Override
    public String getToolName() {
        return "business_link_query";
    }

    @Override
    public String getDescription() {
        return "查询业务单跨域关联. 输入业务单类型 ownerType (如 SALES_ORDER / RETURN_ORDER / "
                + "PRODUCTION_PLAN / PURCHASE_ORDER) 和业务单 ID, 返回 outbound (我关联了谁) + "
                + "inbound (谁关联了我) 完整列表. 支持 8 类 linkType: "
                + "sale / sample / request / produce / outsource / stock / project / free. "
                + "适用场景: 业务追溯 (这张退货单源自哪张销售单 / 这张销售单关联哪些生产计划 / "
                + "这张采购单源自哪张销售单)";
    }

    @Override
    public Map<String, Object> getParametersSchema() {
        Map<String, Object> properties = new HashMap<>();
        properties.put("ownerType", Map.of(
                "type", "string",
                "description", "业务单类型 (SALES_ORDER / RETURN_ORDER / PRODUCTION_PLAN / PURCHASE_ORDER ...)"));
        properties.put("ownerId", Map.of(
                "type", "string",
                "description", "业务单 ID"));
        return Map.of(
                "type", "object",
                "properties", properties,
                "required", List.of("ownerType", "ownerId"));
    }

    @Override
    protected List<String> getRequiredParameters() {
        return List.of("ownerType", "ownerId");
    }

    @Override
    protected String getParameterQuestion(String paramName) {
        return switch (paramName) {
            case "ownerType" -> "请提供业务单类型 (如 SALES_ORDER / RETURN_ORDER / PRODUCTION_PLAN)";
            case "ownerId" -> "请提供业务单 ID";
            default -> super.getParameterQuestion(paramName);
        };
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId, Map<String, Object> params,
                                            Map<String, Object> context) throws Exception {
        String ownerType = getString(params, "ownerType");
        String ownerId = getString(params, "ownerId");
        log.info("business_link_query — factory={} owner={}:{}", factoryId, ownerType, ownerId);

        String role = rbacGuard.roleOf(context);
        if (role == null || !factoryId.equals(context.get("factoryId"))) {
            throw new BusinessException(403, "该业务单不在当前账号可见范围内");
        }
        List<Long> creators = businessRowScope.recordAccessForExecution(factoryId, getUserId(context), role).creatorIds();
        if (!canRead(factoryId, ownerType, ownerId, creators, context)) {
            throw new BusinessException(403, "该业务单不在当前账号可见范围内");
        }

        List<BusinessLink> outbound = linkArrayService.getOutboundLinks(factoryId, ownerType, ownerId);
        List<BusinessLink> inbound = linkArrayService.getInboundLinks(factoryId, ownerType, ownerId);

        outbound = visibleLinks(factoryId, outbound, context, creators, true);
        inbound = visibleLinks(factoryId, inbound, context, creators, false);

        Map<String, Object> data = new HashMap<>();
        data.put("ownerType", ownerType);
        data.put("ownerId", ownerId);
        data.put("outbound", outbound);
        data.put("outboundCount", outbound.size());
        data.put("inbound", inbound);
        data.put("inboundCount", inbound.size());

        String message = String.format("查询成功 — outbound %d 条, inbound %d 条",
                outbound.size(), inbound.size());
        return buildSimpleResult(message, data);
    }

    private List<BusinessLink> visibleLinks(String factoryId, List<BusinessLink> links, Map<String, Object> context,
                                            List<Long> creators, boolean outbound) {
        if (links == null || links.isEmpty()) return List.of();
        return links.stream().filter(link -> {
            String type = outbound ? link.getTargetType() : link.getOwnerType();
            String id = outbound ? link.getTargetId() : link.getOwnerId();
            return factoryId.equals(link.getFactoryId()) && canRead(factoryId, type, id, creators, context);
        }).toList();
    }

    private boolean canRead(String factory, String type, String id, List<Long> creators, Map<String, Object> context) {
        if (type == null || id == null || id.isBlank()) return false;
        String key = type.toUpperCase(Locale.ROOT);
        String[] permissions = TYPE_PERMISSIONS.get(key);
        if (permissions == null || !rbacGuard.hasAnyPermission(context, permissions)) return false;
        return switch (key) {
            case "SALES_ORDER" -> sales.findByIdAndFactoryId(id, factory)
                    .filter(o -> visible(o.getCreatedBy(), creators)).isPresent();
            case "PURCHASE_ORDER" -> purchases.findByIdAndFactoryId(id, factory)
                    .filter(o -> visible(o.getCreatedBy(), creators)).isPresent();
            case "PRODUCTION_PLAN" -> plans.findByIdAndFactoryId(id, factory)
                    .filter(o -> visible(o.getCreatedBy(), creators)).isPresent();
            case "PRODUCTION_BATCH" -> {
                try {
                    yield batches.findByIdAndFactoryId(Long.valueOf(id), factory)
                            .filter(o -> visible(o.getCreatedBy(), creators)).isPresent();
                } catch (NumberFormatException invalidId) {
                    yield false;
                }
            }
            case "RETURN_ORDER" -> returns.findByIdAndFactoryId(id, factory)
                    .filter(o -> o.getReturnType() != null && visible(o.getCreatedBy(), creators))
                    .filter(o -> rbacGuard.hasAnyPermission(context, TYPE_PERMISSIONS.get(switch (o.getReturnType()) {
                        case SALES_RETURN -> "SALES_ORDER";
                        case PURCHASE_RETURN -> "PURCHASE_ORDER";
                    }))).isPresent();
            default -> false;
        };
    }

    private static boolean visible(Long creator, List<Long> creators) {
        return creators == null || (creator != null && creators.contains(creator));
    }

    /** spec §8.2 只读查询, 无副作用 */
    @Override
    public AccessMode getAccessMode() {
        return AccessMode.READ;
    }

    @Override
    public boolean requiresPermission() {
        return true;
    }

    @Override
    public Set<String> getRequiredRoles() {
        return Set.of("factory_super_admin", "production_manager", "procurement_manager", "sales_manager",
                "finance_manager", "warehouse_manager");
    }

    @Override
    public boolean hasPermission(String userRole) {
        return userRole != null && (getRequiredRoles().contains(userRole)
                || com.cretas.aims.ai.tool.ToolRbacEnforcer.PLATFORM_ADMIN_ROLES.contains(userRole));
    }
}
