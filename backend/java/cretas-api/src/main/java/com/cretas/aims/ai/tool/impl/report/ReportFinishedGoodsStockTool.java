package com.cretas.aims.ai.tool.impl.report;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.ai.tool.BlacklakeSourceAnswer;
import com.cretas.aims.ai.tool.OperationalCostVisibility;
import com.cretas.aims.ai.tool.PersonalViewGrants;
import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.client.BlacklakeMetricClient;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import com.cretas.aims.entity.Customer;
import com.cretas.aims.entity.ProductType;
import com.cretas.aims.entity.enums.InventoryOwnership;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch.Status;
import com.cretas.aims.i18n.InterfaceMessages;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.repository.ProductTypeRepository;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.security.BusinessRowScope;
import com.cretas.aims.security.PriceMaskResolver;
import com.cretas.aims.service.inventory.SalesService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.util.*;

@Component
public class ReportFinishedGoodsStockTool extends AbstractBusinessTool {
    @Autowired private SalesService sales;
    @Autowired private ToolRbacGuard guard;
    @Autowired private PriceMaskResolver prices;
    @Autowired private CustomerRepository customers;
    @Autowired private BusinessRowScope scope;
    @Autowired private PersonalViewGrants grants;
    @Autowired(required = false) private ProductTypeRepository productTypes;
    @Autowired(required = false) private ExternalIntegrationService externalIntegrationService;
    @Autowired(required = false) private BlacklakeMetricClient blacklakeMetricClient;

    @Override public String getToolName() { return "report_finished_goods_stock"; }
    @Override public String getDescription() {
        return "查询全厂当前成品库存的批次、货权、可用数量与待检或冻结数量。指定品名、物料或批号均为本工具不支持的筛选条件。";
    }
    @Override public AccessMode getAccessMode() { return AccessMode.READ; }
    @Override public Set<String> getRequiredPermissions() {
        return Set.of("sales:read_write", "sales:read", "inventory:read", "quality:read", "quality:read_write");
    }
    @Override public Map<String, Object> getParametersSchema() {
        return Map.of("type", "object", "properties", Map.of(), "additionalProperties", false);
    }
    @Override protected List<String> getRequiredParameters() { return List.of(); }
    @Override protected boolean rejectUnknownReadFilters() { return true; }

    private record Product(String id, String unit) {}
    private static final int LOT_LIMIT = 50;
    private static final Set<String> HELD = Set.of(Status.PENDING_INSPECTION, Status.FROZEN, Status.DEFECTIVE);

    private static final class Totals {
        BigDecimal available = BigDecimal.ZERO;
        BigDecimal held = BigDecimal.ZERO;
        BigDecimal pendingInspection = BigDecimal.ZERO;
        BigDecimal frozen = BigDecimal.ZERO;
        BigDecimal defective = BigDecimal.ZERO;
        BigDecimal reserved = BigDecimal.ZERO;
        int availableCount;
        int heldCount;
        int pendingInspectionCount;
        int frozenCount;
        int defectiveCount;
        void add(String status, BigDecimal quantity, BigDecimal reservedQty) {
            if (reservedQty != null && !Status.REVERSED.equals(status)) {
                reserved = reserved.add(reservedQty);
            }
            if (HELD.contains(status)) {
                held = held.add(quantity);
                heldCount++;
                if (Status.PENDING_INSPECTION.equals(status)) {
                    pendingInspection = pendingInspection.add(quantity);
                    pendingInspectionCount++;
                } else if (Status.FROZEN.equals(status)) {
                    frozen = frozen.add(quantity);
                    frozenCount++;
                } else if (Status.DEFECTIVE.equals(status)) {
                    defective = defective.add(quantity);
                    defectiveCount++;
                }
            } else if (Status.AVAILABLE.equals(status)) {
                available = available.add(quantity);
                availableCount++;
            }
        }
        void addAll(Totals other) {
            available = available.add(other.available);
            availableCount += other.availableCount;
            held = held.add(other.held);
            heldCount += other.heldCount;
            pendingInspection = pendingInspection.add(other.pendingInspection);
            pendingInspectionCount += other.pendingInspectionCount;
            frozen = frozen.add(other.frozen);
            frozenCount += other.frozenCount;
            defective = defective.add(other.defective);
            defectiveCount += other.defectiveCount;
            reserved = reserved.add(other.reserved);
        }
        Map<String, Object> values() {
            var map = new LinkedHashMap<String, Object>();
            map.put("availableQuantity", available);
            map.put("availableBatchCount", availableCount);
            map.put("heldQuantity", held);
            map.put("heldBatchCount", heldCount);
            map.put("pendingInspectionQuantity", pendingInspection);
            map.put("pendingInspectionBatchCount", pendingInspectionCount);
            map.put("frozenQuantity", frozen);
            map.put("frozenBatchCount", frozenCount);
            map.put("defectiveQuantity", defective);
            map.put("defectiveBatchCount", defectiveCount);
            map.put("reservedQuantity", reserved);
            return map;
        }
        String breakdownSuffix(String unit) {
            if (heldCount == 0 && reserved.signum() == 0) return "";
            String u = (unit == null || unit.isEmpty()) ? "" : " " + unit;
            var parts = new ArrayList<String>();
            if (pendingInspectionCount > 0) {
                parts.add(InterfaceMessages.text("finishedStock.status.pending",
                        pendingInspection.stripTrailingZeros().toPlainString(), u, pendingInspectionCount));
            }
            if (frozenCount > 0) {
                parts.add(InterfaceMessages.text("finishedStock.status.frozen",
                        frozen.stripTrailingZeros().toPlainString(), u, frozenCount));
            }
            if (defectiveCount > 0) {
                parts.add(InterfaceMessages.text("finishedStock.status.defective",
                        defective.stripTrailingZeros().toPlainString(), u, defectiveCount));
            }
            if (reserved.signum() > 0) {
                parts.add(InterfaceMessages.text("finishedStock.status.reserved",
                        reserved.stripTrailingZeros().toPlainString(), u));
            }
            String sep = "zh-CN".equals(com.cretas.aims.i18n.RequestLocaleContext.currentLanguage()) ? "，" : ", ";
            return parts.isEmpty() ? "" : InterfaceMessages.text("finishedStock.breakdown", String.join(sep, parts));
        }
    }

    private static final class Summary {
        final String name;
        final Totals total = new Totals();
        final Map<String, Totals> byOwnership = new LinkedHashMap<>();
        Summary(String name) { this.name = name; }
        void add(FinishedGoodsBatch batch, BigDecimal quantity) {
            BigDecimal reservedQty = Status.REVERSED.equals(batch.getStatus())
                    ? BigDecimal.ZERO : batch.getReservedQuantity();
            total.add(batch.getStatus(), quantity, reservedQty);
            String key = Objects.toString(batch.getOwnership(), "UNKNOWN");
            byOwnership.computeIfAbsent(key, k -> new Totals()).add(batch.getStatus(), quantity, reservedQty);
        }
        Map<String, Object> render(Product product, String displayName, StringJoiner text) {
            var data = new LinkedHashMap<>(total.values());
            data.put("productTypeId", product.id());
            data.put("productName", displayName);
            data.put("unit", product.unit());
            var split = new LinkedHashMap<String, Object>();
            byOwnership.forEach((key, value) -> split.put(key, value.values()));
            data.put("byOwnership", split);
            text.add(InterfaceMessages.text("finishedStock.product", displayName,
                    total.available.stripTrailingZeros().toPlainString(), product.unit(), total.availableCount,
                    total.held.stripTrailingZeros().toPlainString(), total.heldCount)
                    + total.breakdownSuffix(product.unit()));
            if (total.available.signum() == 0 && total.held.signum() > 0) {
                String hint = InterfaceMessages.text("finishedStock.release");
                data.put("nextStep", hint);
                text.add(hint);
            }
            return data;
        }
    }

    private static boolean isBlankOrUuid(String value, String productTypeId) {
        if (value == null || value.isBlank()) return true;
        if (value.equals(productTypeId)) return true;
        return value.length() == 36 && value.matches("[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}");
    }

    private Map<String, String> resolveMissingProductNames(String factoryId, Map<Product, Summary> products) {
        if (productTypes == null || products.isEmpty()) return Map.of();
        var missingIds = new LinkedHashSet<String>();
        products.forEach((product, summary) -> {
            if (isBlankOrUuid(summary.name, product.id()) && product.id() != null && !product.id().isBlank()) {
                missingIds.add(product.id());
            }
        });
        if (missingIds.isEmpty()) return Map.of();
        var resolved = new HashMap<String, String>();
        for (ProductType pt : productTypes.findByFactoryIdAndIdIn(factoryId, missingIds)) {
            if (pt.getId() != null && pt.getName() != null && !pt.getName().isBlank()) {
                resolved.put(pt.getId(), pt.getName().trim());
            }
        }
        return resolved;
    }

    private static String displayProductName(Product product, String rawName, Map<String, String> resolved) {
        if (!isBlankOrUuid(rawName, product.id())) {
            return rawName;
        }
        String lookup = resolved.get(product.id());
        if (lookup != null && !lookup.isBlank()) {
            return lookup;
        }
        return InterfaceMessages.text("finishedStock.unknown");
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId, Map<String, Object> params, Map<String, Object> context) {
        var actor = guard.subjectOf(context).orElseThrow(SecurityException::new);
        if (actor.type() != AuthenticatedActorType.FACTORY_USER || !factoryId.equals(actor.factoryId())
                || !guard.hasAnyPermission(context, getRequiredPermissions().toArray(String[]::new))) {
            throw new SecurityException("NO_PERMISSION");
        }
        boolean mask = prices.shouldMaskToolPrice(actor);
        java.time.LocalDate today = java.time.LocalDate.now();
        String blKeyword = getString(params, "productName");
        if (blKeyword == null || blKeyword.isBlank()) blKeyword = getString(params, "keyword");
        Map<String, Object> blacklake = BlacklakeSourceAnswer.answerIfBlacklake(
                externalIntegrationService, blacklakeMetricClient, factoryId,
                "finished_receipt", null, blKeyword, today.minusDays(29), today, "成品入库");
        if (blacklake != null) {
            return blacklake;
        }
        boolean maskCost = prices.shouldMaskOperationalCost()
                || !replyShowsPriceSpec(context, com.cretas.aims.security.PriceSensitive.PURCHASE);
        var products = new LinkedHashMap<Product, Summary>();
        var lots = new ArrayList<Map<String, Object>>();
        int lotsCount = 0;
        var owners = new HashMap<String, Optional<Customer>>();
        int page = 1;
        while (true) {
            var result = sales.getFinishedGoodsBatches(factoryId, page, 200);
            for (var batch : result.getContent()) {
                var product = new Product(batch.getProductTypeId(), batch.getUnit());
                boolean reversed = Status.REVERSED.equals(batch.getStatus());
                BigDecimal availableQty = batch.getAvailableQuantity();
                BigDecimal quantity = reversed || availableQty == null ? BigDecimal.ZERO : availableQty;
                products.computeIfAbsent(product, k -> new Summary(batch.getProductName())).add(batch, quantity);
                if (reversed) continue;
                // SalesService orders by createdAt DESC, id DESC. Count every page, project only the newest lots.
                if (++lotsCount > LOT_LIMIT) continue;
                var lot = new LinkedHashMap<String, Object>();
                lot.put("productTypeId", product.id());
                lot.put("productName", batch.getProductName());
                lot.put("batchNumber", batch.getBatchNumber());
                lot.put("status", batch.getStatus());
                lot.put("availableQuantity", quantity);
                lot.put("reservedQuantity", batch.getReservedQuantity() == null ? BigDecimal.ZERO : batch.getReservedQuantity());
                lot.put("physicalQuantity", batch.physicalBalance());
                lot.put("negative", quantity.signum() < 0);
                lot.put("zero", quantity.signum() == 0);
                lot.put("unit", product.unit());
                lot.put("ownership", batch.getOwnership());
                if (batch.getOwnership() == InventoryOwnership.CUSTOMER_OWNED && batch.getOwnerCustomerId() != null) {
                    owners.computeIfAbsent(batch.getOwnerCustomerId(), id -> visibleOwner(factoryId, id, context))
                            .ifPresent(owner -> {
                                lot.put("ownerCustomerId", owner.getId());
                                lot.put("ownerCustomerName", owner.getName());
                            });
                }
                lot.put("warehouseId", batch.getWarehouseId());
                lot.put("storageLocation", batch.getStorageLocation());
                lot.put("productionDate", Objects.toString(batch.getProductionDate(), null));
                lot.put("expireDate", Objects.toString(batch.getExpireDate(), null));
                lot.put("unitPrice", mask ? null : batch.getUnitPrice());
                lot.put("unitCost", maskCost ? null : batch.getUnitCost());
                lots.add(lot);
            }
            if (page++ >= result.getTotalPages()) break;
        }
        var resolvedNames = resolveMissingProductNames(factoryId, products);
        for (var lot : lots) {
            String pid = Objects.toString(lot.get("productTypeId"), null);
            String pname = Objects.toString(lot.get("productName"), null);
            if (isBlankOrUuid(pname, pid)) {
                String lookedUp = pid != null ? resolvedNames.get(pid) : null;
                lot.put("productName", lookedUp != null && !lookedUp.isBlank()
                        ? lookedUp : InterfaceMessages.text("finishedStock.unknown"));
            }
        }
        var text = new StringJoiner("\n");
        text.add(InterfaceMessages.text(products.isEmpty() ? "finishedStock.empty" : "finishedStock.title"));
        var summaries = new ArrayList<Map<String, Object>>();
        var totalsByUnit = new LinkedHashMap<String, Totals>();
        products.forEach((product, summary) -> {
            String displayName = displayProductName(product, summary.name, resolvedNames);
            summaries.add(summary.render(product, displayName, text));
            Totals unitTotal = totalsByUnit.computeIfAbsent(Objects.toString(product.unit(), ""), k -> new Totals());
            unitTotal.addAll(summary.total);
        });
        var unitSummary = new LinkedHashMap<String, Object>();
        if (!totalsByUnit.isEmpty()) {
            var totalParts = new ArrayList<String>();
            totalsByUnit.forEach((unit, t) -> {
                unitSummary.put(unit, t.values());
                String u = unit.isEmpty() ? "" : " " + unit;
                totalParts.add(InterfaceMessages.text("finishedStock.totalUnit",
                        t.available.stripTrailingZeros().toPlainString(), u, t.availableCount,
                        t.held.stripTrailingZeros().toPlainString(), t.heldCount));
            });
            text.add(InterfaceMessages.text("finishedStock.total", String.join("；", totalParts)));
        }
        if (maskCost && lotsCount > 0) text.add(OperationalCostVisibility.notice());
        if (lotsCount > LOT_LIMIT) {
            text.add(InterfaceMessages.text("finishedStock.truncated", LOT_LIMIT, lotsCount));
            return Map.of("message", text.toString(), "products", summaries, "lots", lots,
                    "unitQuantities", unitSummary, "lotsTruncated", true, "lotsCount", lotsCount);
        }
        return Map.of("message", text.toString(), "products", summaries, "lots", lots, "unitQuantities", unitSummary);
    }

    private Optional<Customer> visibleOwner(String factory, String id, Map<String, Object> context) {
        if (!guard.hasAnyPermission(context, "sales:read", "sales:read_write", "finance:read", "finance:read_write")) {
            return Optional.empty();
        }
        var access = scope.recordAccessForExecution(factory, getUserId(context), getUserRole(context));
        var creators = PersonalViewGrants.customerNameOwners(grants, access == null ? List.of() : access.creatorIds(), context);
        return customers.findByIdAndFactoryId(id, factory)
                .filter(customer -> BusinessRowScope.isCustomerVisible(factory, customer, creators));
    }
}
