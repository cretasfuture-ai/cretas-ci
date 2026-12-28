package com.cretas.aims.service.reports;

import com.cretas.aims.entity.MaterialBatch;
import com.cretas.aims.entity.enums.CounterpartyType;
import com.cretas.aims.repository.MaterialBatchRepository;
import com.cretas.aims.security.ArApAmountAccess;
import com.cretas.aims.service.MaterialBatchService;
import com.cretas.aims.service.finance.ArApService;
import com.cretas.aims.service.finance.IncomeStatementService;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * B538: Separate Spring bean holding the {@code REPEATABLE_READ + REQUIRES_NEW} read-only
 * database snapshot transaction for {@link OperatingReportCollector}.
 *
 * <p>Keeping DB reads in a separate bean guarantees {@link OperatingReportCollector#collect}
 * runs all HTTP calls to {@code PythonSmartBIClient} BEFORE acquiring any JDBC connection
 * (and avoids Spring AOP self-invocation bypassing {@code @Transactional}).
 */
@Component
public class OperatingReportDbSnapshotReader {
    private final OperatingReportGrossMarginQuery margin;
    private final ArApService aging;
    private final IncomeStatementService income;
    private final MaterialBatchService materials;
    private final MaterialBatchRepository batches;
    private final ObjectMapper mapper;

    @Autowired(required = false)
    private ArApAmountAccess arApAmounts;

    public OperatingReportDbSnapshotReader(OperatingReportGrossMarginQuery margin,
                                           ArApService aging,
                                           IncomeStatementService income,
                                           MaterialBatchService materials,
                                           MaterialBatchRepository batches,
                                           ObjectMapper mapper) {
        this.margin = margin;
        this.aging = aging;
        this.income = income;
        this.materials = materials;
        this.batches = batches;
        this.mapper = mapper;
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ, propagation = Propagation.REQUIRES_NEW)
    public DbSnapshot read(String factoryId, LocalDate start, LocalDate end) {
        List<OperatingReportSnapshot.SourceReceipt> receipts = new ArrayList<>();
        Map<String, Object> high = margin.fetch(factoryId, start, end);
        OperatingReportCollector.receipt(receipts, "sales-preset.gross-margin original SQL (all product groups)",
                start + ".." + end);
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> rank = new ArrayList<>((List<Map<String, Object>>) high.get("rank"));
        rank.sort(Comparator.comparing(
                (Map<String, Object> row) -> OperatingReportAssembler.number(row.get("marginRate")),
                Comparator.nullsLast(Comparator.<BigDecimal>naturalOrder())));
        Map<String, Object> low = new LinkedHashMap<>(high);
        low.put("rank", rank);

        var access = arApAmounts == null ? null : arApAmounts.current(factoryId);
        List<Map<String, Object>> agingRows = List.of();
        if (access != null && access.wholeFactory()) {
            agingRows = ArApAmountAccess.withDecision(access,
                    () -> aging.getAgingAnalysis(factoryId, CounterpartyType.CUSTOMER));
            OperatingReportCollector.receipt(receipts, "ar-ap/aging?counterpartyType=CUSTOMER",
                    "as of " + LocalDate.now() + "; outstanding balance by due date");
        }
        Map<String, Object> incomeData = mapper.convertValue(
                income.generate(factoryId, start.getYear(), start.getMonthValue(), end.getYear(), end.getMonthValue()),
                new TypeReference<>() {});
        OperatingReportCollector.receipt(receipts, "finance/report/income-statement",
                start.withDayOfMonth(1) + ".." + end.withDayOfMonth(end.lengthOfMonth()) + " POSTED-only");
        List<Map<String, Object>> stock = mapper.convertValue(
                materials.listStockSummary(factoryId), new TypeReference<>() {});
        List<MaterialBatch> raw = batches.findByFactoryId(factoryId, Pageable.unpaged()).getContent();
        Map<String, BigDecimal> coverage = OperatingReportCollector.costCoverage(stock, raw);
        OperatingReportCollector.receipt(receipts, "material-batches/stock-summary",
                "current company-owned available remainder after reservations; Java repeatable-read");
        return new DbSnapshot(high, low, agingRows, incomeData, stock, coverage, List.copyOf(receipts));
    }

    public record DbSnapshot(
            Map<String, Object> high,
            Map<String, Object> low,
            List<Map<String, Object>> agingRows,
            Map<String, Object> incomeData,
            List<Map<String, Object>> stock,
            Map<String, BigDecimal> coverage,
            List<OperatingReportSnapshot.SourceReceipt> receipts) {
    }
}
