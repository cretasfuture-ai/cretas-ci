package com.cretas.aims.service.finance.impl;

import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.lang.reflect.Method;

import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * B788: payment numbers remain tenant/date scoped and unique under the
 * transaction-level lock while retaining PAY-YYYYMMDD-XXXX.
 */
@ExtendWith(MockitoExtension.class)
class PaymentRecordNumberConcurrencyContractTest {
    static EntityManager emptyPaymentSequence() {
        EntityManager manager = org.mockito.Mockito.mock(EntityManager.class);
        Query query = org.mockito.Mockito.mock(Query.class, org.mockito.Mockito.RETURNS_SELF);
        when(manager.createNativeQuery(org.mockito.ArgumentMatchers.anyString())).thenReturn(query);
        when(query.getSingleResult()).thenReturn(0L);
        return manager;
    }

    @Mock private com.cretas.aims.repository.finance.ArApTransactionRepository ledgerRepository;
    @Mock private com.cretas.aims.repository.PaymentRecordRepository paymentRecordRepository;
    @Mock private com.cretas.aims.repository.inventory.SalesOrderRepository salesOrderRepository;
    @Mock private com.cretas.aims.repository.CustomerRepository customerRepository;
    @Mock private com.cretas.aims.service.finance.ArApService arApService;
    @Mock private org.springframework.context.ApplicationEventPublisher eventPublisher;
    @Mock private EntityManager entityManager;
    @Mock private Query lockQuery;
    @Mock private Query countQuery;

    @InjectMocks
    private PaymentRecordServiceImpl service;

    @Test
    void generatePaymentNumber_locksPerTenantAndDateAndCountsOnlyTenantPrefix() throws Exception {
        when(entityManager.createNativeQuery(contains("pg_advisory_xact_lock"))).thenReturn(lockQuery);
        when(entityManager.createNativeQuery(contains("MAX(CAST(SUBSTRING(payment_number"))).thenReturn(countQuery);
        when(lockQuery.setParameter(eq("lockSeed"), org.mockito.ArgumentMatchers.anyString()))
                .thenReturn(lockQuery);
        when(countQuery.setParameter(eq("factoryId"), eq("F001"))).thenReturn(countQuery);
        when(countQuery.setParameter(eq("prefix"), org.mockito.ArgumentMatchers.anyString()))
                .thenReturn(countQuery);
        when(countQuery.setParameter(eq("pattern"), org.mockito.ArgumentMatchers.anyString()))
                .thenReturn(countQuery);
        when(lockQuery.getSingleResult()).thenReturn(1L);
        when(countQuery.getSingleResult()).thenReturn(41L);

        Method method = PaymentRecordServiceImpl.class.getDeclaredMethod("generatePaymentNumber", String.class);
        method.setAccessible(true);
        String number = (String) method.invoke(service, "F001");

        assertTrue(number.matches("PAY-\\d{8}-0042"), number);
        verify(lockQuery).setParameter(eq("lockSeed"), org.mockito.ArgumentMatchers.<String>argThat(
                seed -> seed.startsWith("payment-number:F001:") && seed.matches("payment-number:F001:\\d{8}")));
        verify(countQuery).setParameter(eq("factoryId"), eq("F001"));
        verify(countQuery).setParameter(eq("prefix"), org.mockito.ArgumentMatchers.<String>argThat(
                prefix -> prefix.matches("PAY-\\d{8}-%")));
        verify(countQuery).setParameter(eq("pattern"), org.mockito.ArgumentMatchers.<String>argThat(
                pattern -> pattern.matches("\\^PAY-\\d{8}-\\[0-9\\]\\{4\\}\\$")));
    }
}
