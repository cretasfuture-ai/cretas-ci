package com.cretas.aims.client;

import com.cretas.aims.config.smartbi.PythonSmartBIConfig;
import com.cretas.aims.security.AuthenticatedActor;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletRequest;
import lombok.extern.slf4j.Slf4j;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;

import java.io.IOException;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * B476: 黑湖来源工厂的结构化生产指标 (Python {@code POST /api/internal/smartbi/blacklake-metric/query})。
 *
 * <p>参数全部来自决策模型给 Tool 的结构化参数 (指标/起止日期/范围), 不传用户原话。
 * 鉴权沿用 Java→Python 内部契约: {@code X-Internal-Secret} + {@link PythonAnalysisIdentity}
 * (X-Factory-Id / X-User-Role / X-User-Id); 出成率要走成本页同一权限判定, 再转发调用者的 Bearer。
 *
 * <p>任何失败 (未配置密钥、网络、非 2xx、success=false、没有 answer) 一律抛 {@link IOException},
 * 调用方必须如实报错, ⛔ 不得退回本系统空表或 0。
 */
@Slf4j
@Component
public class BlacklakeMetricClient {

    static final String PATH = "/api/internal/smartbi/blacklake-metric/query";
    static final String OPERATIONAL_SUMMARY_PATH = "/api/internal/smartbi/blacklake-metric/operational-summary";
    private static final MediaType JSON = MediaType.parse("application/json; charset=utf-8");

    public record UnitTotal(String unit, BigDecimal goodQty, BigDecimal defectQty) { }

    public record QtyByUnit(String unit, BigDecimal qty) { }

    public record NegativeStockItem(String productName, String warehouseName, BigDecimal qty, String unit) { }

    public record WorkOrderStats(int total, int completed, int inProgress, int overdue, BigDecimal completionRatePct) { }

    public record FinishedReceiptStats(int receiptCount, List<QtyByUnit> unitTotals) { }

    public record InventoryStats(String asOfDate, int warehouseCount, int totalRows, int positiveRows,
                                 int negativeRows, List<NegativeStockItem> negativeTop) { }

    public record ProcurementStats(int orderCount, int completedCount, int openCount) { }

    public record SalesFulfillmentStats(int orderCount, int openCount, int overdueCount,
                                        BigDecimal totalAmount, BigDecimal invoicedAmount) { }

    public record BomStats(int itemCount, int parentCount) { }

    public record PartnerLedgerStats(int customerCount, int vendorCount, BigDecimal customerPendingInvoiceAmount,
                                     BigDecimal customerPendingReceiveAmount, BigDecimal vendorPendingPaymentAmount) { }

    public record MetricQueryResult(String answer, Map<String, Object> chartConfig) { }

    public record OperationalSummary(
            String status,
            String collectedAt,
            boolean stale,
            int reportDays,
            long reportCount,
            int processCount,
            int productCount,
            int rowCount,
            long nonzeroDefectRows,
            BigDecimal defectRatePct,
            List<UnitTotal> unitTotals,
            WorkOrderStats workOrders,
            FinishedReceiptStats finishedReceipts,
            InventoryStats inventory,
            ProcurementStats procurement,
            SalesFulfillmentStats salesFulfillment,
            BomStats bom,
            PartnerLedgerStats partnerLedger,
            Integer purchaseRequirementShortageCount,
            Integer outsourceTaskCount,
            Integer outsourceOpenCount,
            Integer unreturnedWorkOrderCount,
            Integer overdueReceivableCount
    ) {
        public OperationalSummary(
                String status, String collectedAt, boolean stale, int reportDays, long reportCount,
                int processCount, int productCount, int rowCount, long nonzeroDefectRows,
                BigDecimal defectRatePct, List<UnitTotal> unitTotals) {
            this(status, collectedAt, stale, reportDays, reportCount, processCount, productCount,
                    rowCount, nonzeroDefectRows, defectRatePct, unitTotals,
                    null, null, null, null, null, null, null,
                    null, null, null, null, null);
        }

        public OperationalSummary(
                String status, String collectedAt, boolean stale, int reportDays, long reportCount,
                int processCount, int productCount, int rowCount, long nonzeroDefectRows,
                BigDecimal defectRatePct, List<UnitTotal> unitTotals,
                WorkOrderStats workOrders, FinishedReceiptStats finishedReceipts,
                InventoryStats inventory, ProcurementStats procurement,
                SalesFulfillmentStats salesFulfillment, BomStats bom,
                PartnerLedgerStats partnerLedger) {
            this(status, collectedAt, stale, reportDays, reportCount, processCount, productCount,
                    rowCount, nonzeroDefectRows, defectRatePct, unitTotals,
                    workOrders, finishedReceipts, inventory, procurement,
                    salesFulfillment, bom, partnerLedger,
                    null, null, null, null, null);
        }
    }

    private final PythonSmartBIConfig config;
    private final OkHttpClient http;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final String internalSecret;

    @Autowired
    public BlacklakeMetricClient(PythonSmartBIConfig config) {
        this(config, System.getenv("INTERNAL_API_SECRET"));
    }

    BlacklakeMetricClient(PythonSmartBIConfig config, String internalSecret) {
        this.config = config;
        this.internalSecret = internalSecret == null ? "" : internalSecret;
        this.http = new OkHttpClient.Builder()
                .addInterceptor(com.cretas.aims.i18n.RequestLocaleContext::forwardToPython)
                .connectTimeout(config.getConnectTimeout(), TimeUnit.MILLISECONDS)
                .readTimeout(config.getTimeout(), TimeUnit.MILLISECONDS)
                .writeTimeout(config.getTimeout(), TimeUnit.MILLISECONDS)
                .build();
    }

    /** 结构化查询, 返回 Python 生成的完整回答 (含期间与「来源：黑湖」)。scope 为 null 时按指标默认口径。 */
    public String answer(String factoryId, String metric, LocalDate from, LocalDate to, String scope) throws IOException {
        return answer(factoryId, metric, from, to, scope, null);
    }

    /** 结构化查询 (支持可选 SKU / 仓库 / 往来方关键字过滤), 返回 Python 生成的完整回答。 */
    public String answer(String factoryId, String metric, LocalDate from, LocalDate to,
                         String scope, String keyword) throws IOException {
        return query(factoryId, metric, from, to, scope, keyword).answer();
    }

    /** P2.4: 结构化查询, 返回回答文本以及可选的 grounded ECharts chartConfig。 */
    @SuppressWarnings("unchecked")
    public MetricQueryResult query(String factoryId, String metric, LocalDate from, LocalDate to,
                                   String scope, String keyword) throws IOException {
        if (internalSecret.isEmpty()) {
            throw new IOException("INTERNAL_API_SECRET not configured");
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("factoryId", factoryId);
        body.put("metric", metric);
        body.put("startDate", from.toString());
        body.put("endDate", to.toString());
        if (scope != null) body.put("scope", scope);
        if (keyword != null && !keyword.isBlank()) {
            String trimmed = keyword.trim();
            body.put("keyword", trimmed.length() > 64 ? trimmed.substring(0, 64) : trimmed);
        }

        Request.Builder builder = new Request.Builder()
                .url(config.getUrl() + PATH)
                .post(RequestBody.create(objectMapper.writeValueAsString(body), JSON))
                .header("X-Internal-Secret", internalSecret);
        PythonAnalysisIdentity.forFactory(factoryId).apply(builder, true);
        String bearer = currentBearer();
        if (bearer != null) builder.header("Authorization", bearer);

        try (Response resp = http.newCall(builder.build()).execute()) {
            String text = resp.body() != null ? resp.body().string() : "";
            if (!resp.isSuccessful()) {
                throw new IOException("blacklake-metric HTTP " + resp.code());
            }
            Map<?, ?> parsed = objectMapper.readValue(text, Map.class);
            if (!Boolean.TRUE.equals(parsed.get("success")) || !(parsed.get("data") instanceof Map<?, ?> data)
                    || !(data.get("answer") instanceof String answer) || answer.isBlank()) {
                throw new IOException("blacklake-metric returned no answer");
            }
            Map<String, Object> chartConfig = data.get("chartConfig") instanceof Map<?, ?> rawChart
                    && !rawChart.isEmpty()
                    ? (Map<String, Object>) rawChart
                    : null;
            return new MetricQueryResult(answer, chartConfig);
        }
    }

    /** 结构化读取黑湖非金额生产/不良汇总 (支持定时任务 system 身份), 失败抛 IOException。 */
    public OperationalSummary operationalSummary(String factoryId, LocalDate from, LocalDate to) throws IOException {
        if (internalSecret.isEmpty()) {
            throw new IOException("INTERNAL_API_SECRET not configured");
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("factoryId", factoryId);
        body.put("startDate", from.toString());
        body.put("endDate", to.toString());

        PythonAnalysisIdentity identity = AuthenticatedActor.fromCurrentExecution().isPresent()
                ? PythonAnalysisIdentity.forFactory(factoryId)
                : PythonAnalysisIdentity.forJob(factoryId);
        Request.Builder builder = new Request.Builder()
                .url(config.getUrl() + OPERATIONAL_SUMMARY_PATH)
                .post(RequestBody.create(objectMapper.writeValueAsString(body), JSON))
                .header("X-Internal-Secret", internalSecret);
        identity.apply(builder, true);

        try (Response resp = http.newCall(builder.build()).execute()) {
            String text = resp.body() != null ? resp.body().string() : "";
            if (!resp.isSuccessful()) {
                throw new IOException("blacklake operational-summary HTTP " + resp.code());
            }
            Map<?, ?> parsed = objectMapper.readValue(text, Map.class);
            if (!Boolean.TRUE.equals(parsed.get("success")) || !(parsed.get("data") instanceof Map<?, ?> data)) {
                throw new IOException("blacklake operational-summary invalid payload");
            }
            List<UnitTotal> units = new ArrayList<>();
            Object rawUnits = data.get("unitTotals");
            if (rawUnits instanceof List<?> list) {
                for (Object item : list) {
                    if (item instanceof Map<?, ?> u) {
                        units.add(new UnitTotal(
                                String.valueOf(u.get("unit")),
                                toDecimal(u.get("goodQty")),
                                toDecimal(u.get("defectQty"))
                        ));
                    }
                }
            }
            return new OperationalSummary(
                    String.valueOf(data.get("status")),
                    data.get("collectedAt") instanceof String s ? s : null,
                    Boolean.TRUE.equals(data.get("stale")),
                    toInt(data.get("reportDays")),
                    toLong(data.get("reportCount")),
                    toInt(data.get("processCount")),
                    toInt(data.get("productCount")),
                    toInt(data.get("rowCount")),
                    toLong(data.get("nonzeroDefectRows")),
                    toDecimal(data.get("defectRatePct")),
                    List.copyOf(units),
                    parseWorkOrders(data.get("workOrders")),
                    parseFinishedReceipts(data.get("finishedReceipts")),
                    parseInventory(data.get("inventory")),
                    parseProcurement(data.get("procurement")),
                    parseSalesFulfillment(data.get("salesFulfillment")),
                    parseBom(data.get("bom")),
                    parsePartnerLedger(data.get("partnerLedger")),
                    toOptInt(data.get("purchaseRequirementShortageCount")),
                    toOptInt(data.get("outsourceTaskCount")),
                    toOptInt(data.get("outsourceOpenCount")),
                    toOptInt(data.get("unreturnedWorkOrderCount")),
                    toOptInt(data.get("overdueReceivableCount"))
            );
        }
    }

    private static WorkOrderStats parseWorkOrders(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) return null;
        return new WorkOrderStats(toInt(m.get("total")), toInt(m.get("completed")),
                toInt(m.get("inProgress")), toInt(m.get("overdue")), toDecimal(m.get("completionRatePct")));
    }

    private static FinishedReceiptStats parseFinishedReceipts(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) return null;
        List<QtyByUnit> totals = new ArrayList<>();
        if (m.get("unitTotals") instanceof List<?> list) {
            for (Object item : list) {
                if (item instanceof Map<?, ?> u) {
                    totals.add(new QtyByUnit(String.valueOf(u.get("unit")), toDecimal(u.get("qty"))));
                }
            }
        }
        return new FinishedReceiptStats(toInt(m.get("receiptCount")), List.copyOf(totals));
    }

    private static InventoryStats parseInventory(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) return null;
        List<NegativeStockItem> negs = new ArrayList<>();
        if (m.get("negativeTop") instanceof List<?> list) {
            for (Object item : list) {
                if (item instanceof Map<?, ?> n) {
                    negs.add(new NegativeStockItem(
                            String.valueOf(n.get("productName")),
                            String.valueOf(n.get("warehouseName")),
                            toDecimal(n.get("qty")),
                            String.valueOf(n.get("unit"))
                    ));
                }
            }
        }
        return new InventoryStats(
                m.get("asOfDate") instanceof String s ? s : null,
                toInt(m.get("warehouseCount")), toInt(m.get("totalRows")),
                toInt(m.get("positiveRows")), toInt(m.get("negativeRows")), List.copyOf(negs));
    }

    private static ProcurementStats parseProcurement(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) return null;
        return new ProcurementStats(toInt(m.get("orderCount")), toInt(m.get("completedCount")), toInt(m.get("openCount")));
    }

    private static SalesFulfillmentStats parseSalesFulfillment(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) return null;
        return new SalesFulfillmentStats(toInt(m.get("orderCount")), toInt(m.get("openCount")),
                toInt(m.get("overdueCount")), toDecimal(m.get("totalAmount")), toDecimal(m.get("invoicedAmount")));
    }

    private static BomStats parseBom(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) return null;
        return new BomStats(toInt(m.get("itemCount")), toInt(m.get("parentCount")));
    }

    private static PartnerLedgerStats parsePartnerLedger(Object raw) {
        if (!(raw instanceof Map<?, ?> m)) return null;
        return new PartnerLedgerStats(
                toInt(m.get("customerCount")), toInt(m.get("vendorCount")),
                toDecimal(m.get("customerPendingInvoiceAmount")),
                toDecimal(m.get("customerPendingReceiveAmount")),
                toDecimal(m.get("vendorPendingPaymentAmount")));
    }

    private static BigDecimal toDecimal(Object value) {
        if (value == null) return null;
        String s = String.valueOf(value).trim();
        return s.isEmpty() || "null".equals(s) ? null : new BigDecimal(s);
    }

    private static int toInt(Object value) {
        return value instanceof Number n ? n.intValue() : 0;
    }

    private static Integer toOptInt(Object value) {
        return value instanceof Number n ? n.intValue() : null;
    }

    private static long toLong(Object value) {
        return value instanceof Number n ? n.longValue() : 0L;
    }

    private static String currentBearer() {
        if (!(RequestContextHolder.getRequestAttributes() instanceof ServletRequestAttributes attributes)) return null;
        HttpServletRequest request = attributes.getRequest();
        String raw = request.getHeader("Authorization");
        if (raw == null || !raw.startsWith("Bearer ") || raw.length() > 8192
                || raw.indexOf('\r') >= 0 || raw.indexOf('\n') >= 0) {
            return null;
        }
        return raw;
    }
}
