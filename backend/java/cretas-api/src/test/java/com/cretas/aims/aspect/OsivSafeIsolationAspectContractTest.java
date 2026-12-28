package com.cretas.aims.aspect;

import com.cretas.aims.blueprint.activation.FactoryFormalRuntimeReadback;
import com.cretas.aims.service.reports.OperatingReportDbSnapshotReader;
import jakarta.persistence.EntityManager;
import jakarta.persistence.EntityManagerFactory;
import jakarta.persistence.EntityTransaction;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.reflect.MethodSignature;
import org.hibernate.engine.jdbc.spi.JdbcCoordinator;
import org.hibernate.engine.spi.SessionImplementor;
import org.hibernate.resource.jdbc.ResourceRegistry;
import org.hibernate.resource.jdbc.internal.LogicalConnectionManagedImpl;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.orm.jpa.EntityManagerHolder;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.TransactionStatus;
import org.springframework.transaction.interceptor.DefaultTransactionAttribute;
import org.springframework.transaction.interceptor.TransactionAttributeSource;
import org.springframework.transaction.support.SimpleTransactionStatus;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.lang.reflect.Method;
import java.util.concurrent.atomic.AtomicBoolean;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

/**
 * B538 unit contract tests (runnable without PostgreSQL):
 * 1) OperatingReportDbSnapshotReader#read disconnects an idle primary OSIV connection and unbinds
 *    the holder so it does not hold two simultaneous DB connections.
 * 2) Active local transactions, dirty sessions, and open resources are preserved.
 * 3) Global isActualTransactionActive() (e.g. from a secondary manager) neither hides an idle
 *    primary OSIV holder nor causes an active secondary EntityManagerHolder to be detached.
 * 4) FactoryFormalRuntimeReadback applies the same per-factory holder check.
 */
class OsivSafeIsolationAspectContractTest {

    private EntityManagerFactory primaryEmf;
    private EntityManagerFactory secondaryEmf;
    private final Object secondaryDataSource = new Object();

    @AfterEach
    void tearDown() {
        TransactionSynchronizationManager.setActualTransactionActive(false);
        if (primaryEmf != null && TransactionSynchronizationManager.hasResource(primaryEmf)) {
            TransactionSynchronizationManager.unbindResource(primaryEmf);
        }
        if (secondaryEmf != null && TransactionSynchronizationManager.hasResource(secondaryEmf)) {
            TransactionSynchronizationManager.unbindResource(secondaryEmf);
        }
        if (TransactionSynchronizationManager.hasResource(secondaryDataSource)) {
            TransactionSynchronizationManager.unbindResource(secondaryDataSource);
        }
    }

    static class IsolationSample {
        void read() {
        }
    }

    private record HolderFixture(EntityManagerHolder holder, EntityManager em, EntityTransaction tx,
                                 SessionImplementor session, LogicalConnectionManagedImpl jdbc,
                                 ResourceRegistry registry) {
    }

    private static HolderFixture holder(boolean txActive, boolean connected, boolean dirty, boolean hasResources) {
        EntityManager em = mock(EntityManager.class);
        EntityTransaction tx = mock(EntityTransaction.class);
        SessionImplementor session = mock(SessionImplementor.class);
        JdbcCoordinator coordinator = mock(JdbcCoordinator.class);
        LogicalConnectionManagedImpl jdbc = mock(LogicalConnectionManagedImpl.class);
        ResourceRegistry registry = mock(ResourceRegistry.class);
        when(em.getTransaction()).thenReturn(tx);
        when(tx.isActive()).thenReturn(txActive);
        when(em.unwrap(SessionImplementor.class)).thenReturn(session);
        when(session.getJdbcCoordinator()).thenReturn(coordinator);
        when(coordinator.getLogicalConnection()).thenReturn(jdbc);
        when(jdbc.isPhysicallyConnected()).thenReturn(connected);
        when(jdbc.getResourceRegistry()).thenReturn(registry);
        when(registry.hasRegisteredResources()).thenReturn(hasResources);
        when(session.isDirty()).thenReturn(dirty);
        return new HolderFixture(new EntityManagerHolder(em), em, tx, session, jdbc, registry);
    }

    @SuppressWarnings("unchecked")
    private OsivSafeIsolationAspect aspect(EntityManagerFactory primary) {
        ObjectProvider<EntityManagerFactory> provider = mock(ObjectProvider.class);
        when(provider.getObject()).thenReturn(primary);
        return new OsivSafeIsolationAspect(provider);
    }

    private static ProceedingJoinPoint joinPoint(Object target, Method method) {
        ProceedingJoinPoint jp = mock(ProceedingJoinPoint.class);
        MethodSignature sig = mock(MethodSignature.class);
        when(jp.getTarget()).thenReturn(target);
        when(jp.getSignature()).thenReturn(sig);
        when(sig.getMethod()).thenReturn(method);
        when(sig.getName()).thenReturn(method.getName());
        return jp;
    }

    @Test
    void idleConnectionIsReleasedBeforeHttpAndRestoredOnFailure() throws Throwable {
        primaryEmf = mock(EntityManagerFactory.class);
        HolderFixture primary = holder(false, true, false, false);
        TransactionSynchronizationManager.bindResource(primaryEmf, primary.holder());
        var jp = mock(ProceedingJoinPoint.class);
        when(jp.proceed()).thenAnswer(inv -> {
            verify(primary.jdbc()).manualDisconnect();
            assertThat(TransactionSynchronizationManager.hasResource(primaryEmf)).isFalse();
            throw new java.io.IOException();
        });
        org.junit.jupiter.api.Assertions.assertThrows(java.io.IOException.class,
                () -> aspect(primaryEmf).beforeReportHttp(jp));
        assertThat(TransactionSynchronizationManager.getResource(primaryEmf)).isSameAs(primary.holder());
    }

    private static Method readMethod() throws Exception {
        for (Method m : OperatingReportDbSnapshotReader.class.getDeclaredMethods()) {
            if ("read".equals(m.getName())) {
                return m;
            }
        }
        throw new AssertionError("OperatingReportDbSnapshotReader#read not found");
    }

    @Test
    void readReleasesIdlePrimaryConnectionEvenWhenSecondaryManagerIsActive() throws Throwable {
        primaryEmf = mock(EntityManagerFactory.class);
        HolderFixture primary = holder(false, true, false, false);
        TransactionSynchronizationManager.bindResource(primaryEmf, primary.holder());
        TransactionSynchronizationManager.bindResource(secondaryDataSource, new Object());
        TransactionSynchronizationManager.setActualTransactionActive(true);

        OperatingReportDbSnapshotReader target = mock(OperatingReportDbSnapshotReader.class);
        ProceedingJoinPoint jp = joinPoint(target, readMethod());
        AtomicBoolean primaryUnboundDuringCall = new AtomicBoolean();
        AtomicBoolean secondaryKeptDuringCall = new AtomicBoolean();
        when(jp.proceed()).thenAnswer(inv -> {
            primaryUnboundDuringCall.set(!TransactionSynchronizationManager.hasResource(primaryEmf));
            secondaryKeptDuringCall.set(TransactionSynchronizationManager.hasResource(secondaryDataSource));
            return "ok";
        });

        assertThat(aspect(primaryEmf).beginOutsideTheRequestSession(jp)).isEqualTo("ok");
        verify(primary.jdbc()).manualDisconnect();
        assertThat(primaryUnboundDuringCall).isTrue();
        assertThat(secondaryKeptDuringCall).isTrue();
        assertThat(TransactionSynchronizationManager.getResource(primaryEmf)).isSameAs(primary.holder());
    }

    @Test
    void readPreservesActiveEnlistedDirtyOrCursorHoldingPrimaryConnection() throws Throwable {
        primaryEmf = mock(EntityManagerFactory.class);
        OperatingReportDbSnapshotReader target = mock(OperatingReportDbSnapshotReader.class);
        Method read = readMethod();
        OsivSafeIsolationAspect aspect = aspect(primaryEmf);

        for (HolderFixture fixture : new HolderFixture[]{
                holder(true, true, false, false),
                holder(false, true, true, false),
                holder(false, true, false, true)
        }) {
            TransactionSynchronizationManager.bindResource(primaryEmf, fixture.holder());
            ProceedingJoinPoint jp = joinPoint(target, read);
            boolean expectRetained = fixture.tx().isActive();
            AtomicBoolean boundDuringCall = new AtomicBoolean();
            when(jp.proceed()).thenAnswer(inv -> {
                boundDuringCall.set(TransactionSynchronizationManager.hasResource(primaryEmf));
                return "ok";
            });

            aspect.beginOutsideTheRequestSession(jp);
            verify(fixture.jdbc(), never()).manualDisconnect();
            assertThat(boundDuringCall.get()).isEqualTo(expectRetained);
            assertThat(TransactionSynchronizationManager.getResource(primaryEmf)).isSameAs(fixture.holder());
            TransactionSynchronizationManager.unbindResource(primaryEmf);
        }
    }

    @Test
    void nonReportIsolationDetachesOnlyIdleHoldersWhenSecondaryManagerIsActive() throws Throwable {
        primaryEmf = mock(EntityManagerFactory.class);
        secondaryEmf = mock(EntityManagerFactory.class);
        HolderFixture idlePrimary = holder(false, true, false, false);
        HolderFixture activeSecondary = holder(true, true, false, false);
        TransactionSynchronizationManager.bindResource(primaryEmf, idlePrimary.holder());
        TransactionSynchronizationManager.bindResource(secondaryEmf, activeSecondary.holder());
        TransactionSynchronizationManager.setActualTransactionActive(true);

        IsolationSample target = new IsolationSample();
        ProceedingJoinPoint jp = joinPoint(target, IsolationSample.class.getDeclaredMethod("read"));
        AtomicBoolean primaryDetached = new AtomicBoolean();
        AtomicBoolean secondaryRetained = new AtomicBoolean();
        when(jp.proceed()).thenAnswer(inv -> {
            primaryDetached.set(!TransactionSynchronizationManager.hasResource(primaryEmf));
            secondaryRetained.set(TransactionSynchronizationManager.hasResource(secondaryEmf));
            throw new IllegalStateException("boom");
        });

        OsivSafeIsolationAspect aspect = aspect(primaryEmf);
        TransactionAttributeSource attrs = mock(TransactionAttributeSource.class);
        DefaultTransactionAttribute attr = new DefaultTransactionAttribute();
        attr.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
        attr.setReadOnly(true);
        when(attrs.getTransactionAttribute(any(), eq(IsolationSample.class))).thenReturn(attr);
        ReflectionTestUtils.setField(aspect, "attributes", attrs);

        assertThatThrownBy(() -> aspect.beginOutsideTheRequestSession(jp))
                .isInstanceOf(IllegalStateException.class)
                .hasMessage("boom");
        assertThat(primaryDetached).isTrue();
        assertThat(secondaryRetained).isTrue();
        assertThat(TransactionSynchronizationManager.getResource(primaryEmf)).isSameAs(idlePrimary.holder());
        assertThat(TransactionSynchronizationManager.getResource(secondaryEmf)).isSameAs(activeSecondary.holder());
    }

    @Test
    void factoryFormalRuntimeReadbackIgnoresUnrelatedActiveManagerAndPreservesOwnActiveTx() {
        primaryEmf = mock(EntityManagerFactory.class);
        PlatformTransactionManager txManager = mock(PlatformTransactionManager.class);
        TransactionStatus status = new SimpleTransactionStatus();
        when(txManager.getTransaction(any())).thenReturn(status);
        FactoryFormalRuntimeReadback readback = new FactoryFormalRuntimeReadback(txManager, primaryEmf);

        // Idle holder + unrelated active transaction manager -> detach during read, rebind after
        HolderFixture idlePrimary = holder(false, true, false, false);
        TransactionSynchronizationManager.bindResource(primaryEmf, idlePrimary.holder());
        TransactionSynchronizationManager.setActualTransactionActive(true);
        AtomicBoolean unboundDuringRead = new AtomicBoolean();
        String result = readback.read(() -> {
            unboundDuringRead.set(!TransactionSynchronizationManager.hasResource(primaryEmf));
            return "fresh";
        });
        assertThat(result).isEqualTo("fresh");
        assertThat(unboundDuringRead).isTrue();
        assertThat(TransactionSynchronizationManager.getResource(primaryEmf)).isSameAs(idlePrimary.holder());

        // Active transaction on this factory -> keep bound so REQUIRES_NEW suspends it
        TransactionSynchronizationManager.unbindResource(primaryEmf);
        HolderFixture activePrimary = holder(true, true, false, false);
        TransactionSynchronizationManager.bindResource(primaryEmf, activePrimary.holder());
        AtomicBoolean retainedDuringRead = new AtomicBoolean();
        readback.read(() -> {
            retainedDuringRead.set(TransactionSynchronizationManager.hasResource(primaryEmf));
            return "suspended";
        });
        assertThat(retainedDuringRead).isTrue();
        assertThat(TransactionSynchronizationManager.getResource(primaryEmf)).isSameAs(activePrimary.holder());
    }
}
