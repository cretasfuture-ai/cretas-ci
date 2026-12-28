package com.cretas.aims.service.reports;

import com.cretas.aims.client.PythonSmartBIClient;
import com.cretas.aims.entity.MaterialBatch;
import org.slf4j.MDC;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.temporal.ChronoUnit;
import java.util.*;

@Service
public class OperatingReportCollector {
    private final PythonSmartBIClient python;
    private final OperatingReportDbSnapshotReader dbReader;

    public OperatingReportCollector(PythonSmartBIClient python, OperatingReportDbSnapshotReader dbReader) {
        this.python = python;
        this.dbReader = dbReader;
    }

    /**
     * B538: HTTP preset calls execute OUTSIDE any database transaction so no JDBC connection is held
     * across network I/O. Only the DB snapshot read enters {@link OperatingReportDbSnapshotReader#read}
     * ({@code REPEATABLE_READ + REQUIRES_NEW}).
     */
    public OperatingReportAssembler.Input collect(OperatingReportContext context, String type, LocalDate start, LocalDate end) throws Exception {
        List<OperatingReportSnapshot.SourceReceipt> receipts = new ArrayList<>();
        long days = ChronoUnit.DAYS.between(start, end) + 1;
        LocalDate previousStart = "monthly".equals(type) ? start.minusMonths(1) : start.minusDays(days);
        LocalDate previousEnd = "monthly".equals(type) ? previousStart.withDayOfMonth(previousStart.lengthOfMonth()) : end.minusDays(days);
        Map<String, Object> sales = preset(context, "salesperson-performance", start, end, receipts);
        Map<String, Object> previous = preset(context, "salesperson-performance", previousStart, previousEnd, receipts);
        Map<String, Object> lastYear = preset(context, "salesperson-performance", start.minusYears(1), end.minusYears(1), receipts);
        Map<String, Object> region = preset(context, "regional-comparison", start, end, receipts);

        OperatingReportDbSnapshotReader.DbSnapshot snapshot =
                dbReader.read(context.factoryId(), start, end);
        receipts.addAll(snapshot.receipts());
        return new OperatingReportAssembler.Input(
                type, start, end, OffsetDateTime.now().toString(), List.copyOf(receipts),
                sales, previous, lastYear, region,
                snapshot.high(), snapshot.low(), snapshot.agingRows(),
                snapshot.incomeData(), snapshot.stock(), snapshot.coverage());
    }

    private Map<String, Object> preset(OperatingReportContext context, String endpoint, LocalDate start, LocalDate end,
                                       List<OperatingReportSnapshot.SourceReceipt> receipts) throws Exception {
        Map<String, String> parameters = new LinkedHashMap<>(Map.of("startDate", start.toString(), "endDate", end.toString()));
        if (endpoint.equals("regional-comparison")) parameters.put("level", "province");
        String previousCorrelation = MDC.get("correlationId");
        Map<String, Object> result;
        try {
            MDC.put("correlationId", context.audit("READ").correlationId());
            // 落库的是全厂完整口径, 与谁点的生成无关 (价格由 OperatingReportProjection 在读时按读者遮):
            // 手动生成也按服务身份取数, 不带 X-User-Id —— 带了 Python 会按那个人的价格权限裁, 残缺的数会被存下来。
            // 能不能生成由 OperatingReportContext.manual 与 AIController 把关; 是谁生成的记在 context.audit 里。
            result = python.getOperatingSalesPreset(context.factoryId(), null, context.userRole(), endpoint, parameters);
        } finally {
            if (previousCorrelation == null) MDC.remove("correlationId");
            else MDC.put("correlationId", previousCorrelation);
        }
        receipt(receipts, "sales-preset/" + endpoint, start + ".." + end + (endpoint.equals("regional-comparison") ? " province" : ""));
        return result;
    }

    static void receipt(List<OperatingReportSnapshot.SourceReceipt> receipts, String endpoint, String basis) {
        receipts.add(new OperatingReportSnapshot.SourceReceipt(endpoint, OffsetDateTime.now().toString(), basis));
    }

    /** Match every stock-summary predicate; denominator comes from the actual grouped query, never a first page. */
    static Map<String, BigDecimal> costCoverage(List<Map<String, Object>> stock, List<MaterialBatch> raw) {
        Map<String, Long> included = new HashMap<>(), priced = new HashMap<>();
        for (MaterialBatch batch : raw) {
            if (batch.getStatus() == null || Set.of("DEPLETED", "USED_UP", "EXPIRED", "SCRAPPED", "DEFECTIVE").contains(batch.getStatus().name()))
                continue;
            if (batch.getOwnership() != null && !batch.getOwnership().name().equals("COMPANY_OWNED")) continue;
            if (batch.getReceiptQuantity() == null || batch.getUsedQuantity() == null || batch.getReservedQuantity() == null)
                continue;
            if (batch.getReceiptQuantity().subtract(batch.getUsedQuantity()).subtract(batch.getReservedQuantity()).signum() <= 0)
                continue;
            String key = batch.getMaterialTypeId() + ":" + batch.getQuantityUnit();
            included.merge(key, 1L, Long::sum);
            if (batch.getUnitPrice() != null) priced.merge(key, 1L, Long::sum);
        }
        Map<String, BigDecimal> result = new HashMap<>();
        for (Map<String, Object> row : stock) {
            String key = row.get("materialTypeId") + ":" + row.get("unit");
            BigDecimal count = OperatingReportAssembler.number(row.get("batchCount"));
            BigDecimal observed = BigDecimal.valueOf(included.getOrDefault(key, 0L));
            result.put(key, count == null || count.compareTo(observed) != 0 ? null
                    : OperatingReportAssembler.ratio(BigDecimal.valueOf(priced.getOrDefault(key, 0L)), count));
        }
        return result;
    }
}
