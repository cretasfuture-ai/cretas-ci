package com.cretas.aims.service.integration;

import java.math.BigDecimal;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Optional;
import java.util.Set;

/**
 * 能推送进 47 的外部数据集, 以及每行允许出现的字段 (白名单)。
 * ⛔ 白名单里没有人员 / 工资字段: 推送里出现白名单外的键一律拒收 (不是丢掉), 推送端就得先投影干净。
 * 取值与 external_source_snapshots 的 ck_ess_dataset 一致。
 */
public enum ExternalDataset {
    /** 黑湖报工按「报工日 (北京) × 产品 × 工序 × 单位」汇总后的良品 / 不良数量。 */
    REPORT_OUTPUT("report_output", "报工",
            Set.of("reportDate", "productCode", "productName", "processName", "unit",
                    "goodQty", "defectQty", "reportCount")),
    SALES_ORDER("sales_order", "销售订单", "orderDate", "orderNo",
            Set.of("productName"), Set.of(), Set.of("quantity"), Set.of()),
    PROJECT_COST("project_cost", "工单成本", "costDate", "workOrderCode",
            Set.of("productCode"), Set.of("productName", "outputUnit"), Set.of(),
            Set.of("outputQty", "materialCost", "laborCost", "otherCost", "totalCost", "unitCost")),
    /** 黑湖工单成本明细里的人工行 (costType=2) 按工序: 只有工序名 / 人工金额 / 工时秒, 没有人员字段; 材料没有工序不推。 */
    PROJECT_COST_PROCESS("project_cost_process", "工单工序人工", "costDate", "detailId",
            Set.of("workOrderCode", "processName"), Set.of(), Set.of("laborAmount"), Set.of("durationSeconds")),
    PRODUCTION_ISSUE("production_issue", "生产领料", "issueDate", "lineId",
            Set.of("materialCode"), Set.of("workOrderCode", "materialName", "unit"), Set.of("quantity"),
            Set.of("costUnitPrice", "signedCostAmount", "movingAveragePrice")),
    FINISHED_RECEIPT("finished_receipt", "成品入库", "receiptDate", "lineId",
            Set.of("orderNo", "productCode"), Set.of("workOrderCode", "productName", "warehouseName", "unit"),
            Set.of("quantity"), Set.of("costUnitPrice", "costAmount")),
    STOCK_BALANCE("stock_balance", "分仓库存余额", "asOfDate", "balanceKey",
            Set.of("productCode"), Set.of("productName", "warehouseCode", "warehouseName", "unit"),
            Set.of("quantity"), Set.of()),
    STOCK_MOVEMENT("stock_movement", "出入库日汇总", "bizDate", "movementKey",
            Set.of("direction", "bizType", "productCode"), Set.of("productName", "warehouseName", "unit"),
            Set.of("quantity", "orderCount"), Set.of("amount")),
    WORK_ORDER("work_order", "生产工单", "orderDate", "workOrderCode",
            Set.of("status", "productCode"), Set.of("productName", "unit", "planEndDate", "actualEndDate"),
            Set.of(), Set.of("planQty", "goodQty", "defectQty", "storageQty")),
    PURCHASE_ORDER_EXT("purchase_order_ext", "采购订单", "orderDate", "orderCode",
            Set.of("status"), Set.of("vendorCode", "vendorName", "planArrivalDate"),
            Set.of(), Set.of("itemCount", "totalQty", "receivedQty", "totalAmount")),
    SALE_ORDER_EXT("sale_order_ext", "销售订单汇总", "orderDate", "orderNo",
            Set.of("status"), Set.of("customerCode", "customerName", "isOverdue"),
            Set.of(), Set.of("itemCount", "totalQty", "shippedQty", "returnQty", "totalAmount", "taxExclusiveAmount", "invoicedAmount")),
    BOM_ITEM("bom_item", "BOM配方", "updatedDate", "bomId",
            Set.of("parentProductCode", "childProductCode"), Set.of("feedProcessCode"),
            Set.of("unitQty"), Set.of("parentBaseQty", "lossRate")),
    PARTNER_LEDGER("partner_ledger", "往来对账台账", "asOfDate", "partnerKey",
            Set.of("partnerType", "partnerCode"), Set.of("partnerName"),
            Set.of(), Set.of("contractAmount", "pendingInvoiceAmount", "pendingAmount", "settledAmount")),
    INVOICING_DETAIL("invoicing_detail", "开票流水明细", "bizDate", "lineId",
            Set.of("orderNo", "bizType", "productCode"),
            Set.of("partnerType", "partnerName", "warehouseName", "productName", "unit", "associatedOrderCode"),
            Set.of("qty"),
            Set.of("totalInvoiceQty", "realInvoiceQty", "restInvoiceQty", "restInvoiceAmount", "unitPrice", "taxRate")),
    PROCESS_TASK("process_task", "工序任务明细", "updatedDate", "taskId",
            Set.of("processName", "processStatus", "productCode"),
            Set.of("workOrderCode", "productName", "unit", "isCurrentStage"),
            Set.of(),
            Set.of("planQty", "goodQty", "defectQty", "durationSeconds", "effectiveSeconds", "outputSalary")),
    WORK_ORDER_AUDIT("work_order_audit", "工单核查与当前工序", "asOfDate", "auditKey",
            Set.of("auditType", "workOrderCode"),
            Set.of("status", "currentProcessName", "lastSeenDate", "actionNote"),
            Set.of(), Set.of()),
    PURCHASE_REQUIREMENT("purchase_requirement", "采购需求与缺料", "createdDate", "reqCode",
            Set.of("productCode", "approveStatus", "lackStatus"),
            Set.of("arrivalPlanDate", "productName", "productSpec", "unit", "vendorName"),
            Set.of("reqQty"),
            Set.of("releasedQty", "receivedQty", "lackQty", "lossRate")),
    OUTSOURCE_TASK("outsource_task", "委外加工任务", "outsourceDate", "taskId",
            Set.of("orderCode", "taskCode", "productCode", "processName"),
            Set.of("workOrderCode", "vendorCode", "vendorName", "productName", "unit",
                    "orderStatus", "taskStatus", "expectEndDate"),
            Set.of(),
            Set.of("planQty", "issuedQty", "receivedGoodQty", "receivedDefectQty",
                    "pendingIssueQty", "pendingReceiveQty", "returnQty", "returnMaterialQty",
                    "unitPrice", "totalAmount", "taxExclusiveAmount")),
    OUTSOURCE_MOVEMENT("outsource_movement", "委外收发退料流水", "bizDate", "movementId",
            Set.of("direction", "postTypeName", "orderCode", "productCode"),
            Set.of("taskCode", "workOrderCode", "vendorName", "productName", "processName", "unit"),
            Set.of("qty"),
            Set.of("unitPrice", "taskAmount")),
    PARTNER_PRICE("partner_price", "往来协议价格", "updatedDate", "priceKey",
            Set.of("partnerType", "productCode"),
            Set.of("partnerName", "productName", "productSpec"),
            Set.of(),
            Set.of("price", "lastPrice", "avgPrice", "minPrice", "maxPrice")),
    AR_DOCUMENT("ar_document", "收款与应收单据", "docDate", "docKey",
            Set.of("docType", "docNo"),
            Set.of("customerName", "payMode", "typeDesc", "dueDate", "overdueStatus"),
            Set.of(),
            Set.of("overdueDays", "amount", "pendingAmount", "settledAmount"));

    private final String code;
    private final String label;
    private final Set<String> allowedFields;
    private final String dateField;
    private final String keyField;
    private final Set<String> requiredText;
    private final Set<String> nullableText;
    private final Set<String> requiredDecimal;
    private final Set<String> nullableDecimal;

    ExternalDataset(String code, String label, Set<String> allowedFields) {
        this.code = code;
        this.label = label;
        this.allowedFields = allowedFields;
        this.dateField = "reportDate";
        this.keyField = null;
        this.requiredText = this.nullableText = this.requiredDecimal = this.nullableDecimal = Set.of();
    }

    ExternalDataset(String code, String label, String dateField, String keyField,
                    Set<String> requiredText, Set<String> nullableText,
                    Set<String> requiredDecimal, Set<String> nullableDecimal) {
        this.code = code;
        this.label = label;
        this.dateField = dateField;
        this.keyField = keyField;
        var text = new HashSet<>(requiredText);
        text.add(keyField);
        this.requiredText = Set.copyOf(text);
        this.nullableText = nullableText;
        this.requiredDecimal = requiredDecimal;
        this.nullableDecimal = nullableDecimal;
        var fields = new HashSet<>(text);
        fields.add(dateField);
        fields.addAll(nullableText);
        fields.addAll(requiredDecimal);
        fields.addAll(nullableDecimal);
        this.allowedFields = Set.copyOf(fields);
    }

    public String code() { return code; }

    public String label() { return label; }

    public Set<String> allowedFields() { return allowedFields; }

    String dateField() { return dateField; }

    String keyField() { return keyField; }

    boolean validValue(String field, Object value) {
        if (requiredText.contains(field) || nullableText.contains(field)) {
            return value == null ? nullableText.contains(field)
                    : value instanceof String text && !text.isBlank() && text.equals(text.strip());
        }
        if (requiredDecimal.contains(field) || nullableDecimal.contains(field)) {
            if (value == null) return nullableDecimal.contains(field);
            if (!(value instanceof String || value instanceof Number)) return false;
            try {
                var amount = new BigDecimal(value.toString());
                return amount.precision() - (long) amount.scale() <= 101
                        && amount.scale() >= -100 && amount.scale() <= 100;
            } catch (NumberFormatException e) {
                return false;
            }
        }
        return true;
    }

    public static Optional<ExternalDataset> of(String code) {
        return Arrays.stream(values()).filter(d -> d.code.equals(code)).findFirst();
    }
}
