package com.cretas.aims.service.reports;

import com.cretas.aims.client.PythonSmartBIClient;
import com.cretas.aims.dto.finance.report.IncomeStatementDTO;
import com.cretas.aims.repository.MaterialBatchRepository;
import com.cretas.aims.security.ArApAmountAccess;
import com.cretas.aims.service.MaterialBatchService;
import com.cretas.aims.service.finance.ArApService;
import com.cretas.aims.service.finance.IncomeStatementService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.transaction.annotation.EnableTransactionManagement;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.sql.Connection;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.transaction.support.TransactionSynchronizationManager.*;

class OperatingReportTransactionContractTest {
    @EnableTransactionManagement
    static class Transactions {}

    @Test
    void allPresetsPrecedeOneReadOnlySnapshot() throws Exception {
        var events = new ArrayList<String>();
        var source = new DriverManagerDataSource("jdbc:h2:mem:operating_report");
        var python = mock(PythonSmartBIClient.class);
        var margin = mock(OperatingReportGrossMarginQuery.class);
        var access = mock(ArApAmountAccess.class);
        var aging = mock(ArApService.class);
        var income = mock(IncomeStatementService.class);
        var materials = mock(MaterialBatchService.class);
        var batches = mock(MaterialBatchRepository.class);
        var context = mock(OperatingReportContext.class, RETURNS_DEEP_STUBS);
        when(context.factoryId()).thenReturn("F");
        when(access.current("F")).thenReturn(new ArApAmountAccess.Decision(
                "F", null, ArApAmountAccess.Scope.FACTORY, List.of()));
        when(python.getOperatingSalesPreset(any(), any(), any(), any(), any())).thenAnswer(call -> {
            assertFalse(isActualTransactionActive());
            assertFalse(hasResource(source));
            events.add(call.getArgument(3));
            return Map.of();
        });
        var connections = new ArrayList<Object>();
        java.util.function.Consumer<String> check = name -> {
            assertTrue(isActualTransactionActive());
            assertTrue(isCurrentTransactionReadOnly());
            assertEquals(Connection.TRANSACTION_REPEATABLE_READ, getCurrentTransactionIsolationLevel());
            assertNotNull(getResource(source));
            connections.add(getResource(source));
            assertSame(connections.getFirst(), getResource(source));
            events.add(name);
        };
        when(margin.fetch(any(), any(), any())).thenAnswer(call -> {
            check.accept("margin");
            return Map.of("rank", List.of());
        });
        when(aging.getAgingAnalysis(any(), any())).thenAnswer(call -> {
            check.accept("aging");
            return List.of();
        });
        when(income.generate(any(), anyInt(), anyInt(), anyInt(), anyInt())).thenAnswer(call -> {
            check.accept("income");
            return new IncomeStatementDTO();
        });
        when(materials.listStockSummary(any())).thenAnswer(call -> {
            check.accept("stock");
            return List.of();
        });
        when(batches.findByFactoryId(anyString(), any(Pageable.class))).thenAnswer(call -> {
            check.accept("batches");
            return Page.empty();
        });
        try (var beans = new AnnotationConfigApplicationContext()) {
            beans.register(Transactions.class, OperatingReportCollector.class, OperatingReportDbSnapshotReader.class);
            for (var bean : List.of(python, margin, access, aging, income, materials, batches,
                    new ObjectMapper(), new DataSourceTransactionManager(source))) {
                beans.getBeanFactory().registerSingleton(bean.getClass().getName(), bean);
            }
            beans.refresh();
            var day = LocalDate.of(2026, 1, 1);
            beans.getBean(OperatingReportCollector.class).collect(context, "daily", day, day);
            assertFalse(hasResource(source));
            assertEquals(List.of("salesperson-performance", "salesperson-performance", "salesperson-performance",
                    "regional-comparison", "margin", "aging", "income", "stock", "batches"), events);
            assertEquals(Propagation.REQUIRES_NEW, OperatingReportDbSnapshotReader.class
                    .getMethod("read", String.class, LocalDate.class, LocalDate.class)
                    .getAnnotation(Transactional.class).propagation());
        }
    }
}
