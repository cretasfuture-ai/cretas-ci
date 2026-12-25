package com.cretas.aims.ai.tool.impl.finance;

import com.cretas.aims.ai.tool.AbstractBusinessTool;
import com.cretas.aims.ai.tool.BlacklakeSourceAnswer;
import com.cretas.aims.client.BlacklakeMetricClient;
import com.cretas.aims.entity.enums.CounterpartyType;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.security.ArApAmountAccess;
import com.cretas.aims.service.finance.ArApService;
import com.cretas.aims.service.integration.ExternalIntegrationService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * P2.3: 应付供应商欠款查询 Tool (只读)。
 *
 * <p>黑湖来源工厂走 Python {@code partner_ledger} (keyword="vendor" 或供应商名)；
 * 非黑湖工厂走本系统 {@link ArApService#getAgingAnalysis} (SUPPLIER 维度)。
 * 严格沿用 {@link ArApAmountAccess} 与 {@code finance:read} / {@code finance:read_write} 权限门。
 */
@Slf4j
@Component
public class AccountsPayableQueryTool extends AbstractBusinessTool {

    @Autowired
    private ArApService arApService;

    @Autowired(required = false)
    private ArApAmountAccess amountAccess;

    @Autowired(required = false)
    private ExternalIntegrationService externalIntegrationService;

    @Autowired(required = false)
    private BlacklakeMetricClient blacklakeMetricClient;

    @Override
    public String getToolName() {
        return "accounts_payable_query";
    }

    @Override
    public String getDescription() {
        return "查询应付供应商欠款汇总与排名（只读），回答「我们欠供应商多少钱」「应付账款多少」「供应商待付款排名」。"
                + "可选按供应商名称筛选。需要财务查看权限。";
    }

    @Override
    public Map<String, Object> getParametersSchema() {
        Map<String, Object> properties = new LinkedHashMap<>();
        properties.put("vendorName", Map.of(
                "type", "string",
                "description", "可选 — 供应商名称关键字，不填则返回全部应付供应商汇总"
        ));
        Map<String, Object> schema = new LinkedHashMap<>();
        schema.put("type", "object");
        schema.put(com.cretas.aims.service.execution.ToolDispatchService.EXTRACT_OPTIONAL_FLAG, true);
        schema.put("properties", properties);
        schema.put("required", Collections.emptyList());
        return schema;
    }

    @Override
    protected List<String> getRequiredParameters() {
        return Collections.emptyList();
    }

    @Override
    protected Map<String, Object> doExecute(String factoryId,
                                            Map<String, Object> params,
                                            Map<String, Object> context) throws Exception {
        log.info("accounts_payable_query — factory={}", factoryId);
        var access = ArApAmountAccess.currentOrDenied(amountAccess, factoryId);
        if (!access.visible()) {
            throw new BusinessException(403, ArApAmountAccess.deniedMessage());
        }
        String vendorName = getString(params, "vendorName");
        if (access.wholeFactory()) {
            LocalDate today = LocalDate.now();
            String blKeyword = (vendorName != null && !vendorName.isBlank()) ? vendorName.trim() : "vendor";
            Map<String, Object> blacklake = BlacklakeSourceAnswer.answerIfBlacklake(
                    externalIntegrationService, blacklakeMetricClient, factoryId,
                    "partner_ledger", null, blKeyword, today, today, "供应商应付欠款");
            if (blacklake != null) {
                return blacklake;
            }
        }
        if (!access.wholeFactory()) {
            return buildSimpleResult(
                    "供应商应付汇总需要全厂财务数据范围，当前账号的财务范围受限，不显示全厂应付欠款。",
                    Map.of("counterpartyType", "SUPPLIER", "scopeRestricted", true));
        }

        List<Map<String, Object>> aging = arApService.getAgingAnalysis(factoryId, CounterpartyType.SUPPLIER);
        if (aging == null) {
            aging = List.of();
        }
        BigDecimal totalAmount = BigDecimal.ZERO;
        long supplierCount = 0;
        String needle = (vendorName != null && !vendorName.isBlank()) ? vendorName.trim().toLowerCase() : null;
        for (Map<String, Object> row : aging) {
            if (needle != null) {
                String name = String.valueOf(row.getOrDefault("counterpartyName", "")).toLowerCase();
                if (!name.contains(needle)) continue;
            }
            BigDecimal rowTotal = row.get("total") instanceof Number n
                    ? new BigDecimal(n.toString()) : BigDecimal.ZERO;
            if (rowTotal.signum() <= 0) continue;
            totalAmount = totalAmount.add(rowTotal);
            supplierCount++;
        }
        boolean showAmounts = replyShowsAmounts(context, "totalAmount");
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("factoryId", factoryId);
        data.put("counterpartyType", "SUPPLIER");
        data.put("supplierCount", supplierCount);
        data.put("totalAmount", totalAmount);
        data.put("actionHint", "/finance/ar-ap?tab=aging&type=SUPPLIER");

        String msg;
        if (supplierCount == 0) {
            msg = needle != null
                    ? "当前应付流水中未找到包含「" + vendorName.trim() + "」的未结清供应商记录。"
                    : "当前应付流水中暂无未结清的供应商应付记录。";
        } else {
            msg = showAmounts
                    ? String.format("当前应付供应商共 %d 家，合计待付款 ¥%s。", supplierCount, totalAmount)
                    : String.format("当前应付供应商共 %d 家（金额按权限不显示）。", supplierCount);
        }
        return buildSimpleResult(msg, data);
    }

    @Override
    public AccessMode getAccessMode() {
        return AccessMode.READ;
    }

    @Override
    public Set<String> getRequiredPermissions() {
        return Set.of("finance:read_write", "finance:read");
    }
}
