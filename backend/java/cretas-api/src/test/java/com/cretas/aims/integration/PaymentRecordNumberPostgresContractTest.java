package com.cretas.aims.integration;

import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.service.finance.impl.PaymentRecordServiceImpl;
import org.hibernate.Session;
import org.hibernate.SessionFactory;
import org.hibernate.boot.MetadataSources;
import org.hibernate.boot.registry.StandardServiceRegistryBuilder;
import org.hibernate.cfg.AvailableSettings;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.test.util.ReflectionTestUtils;

import java.sql.DriverManager;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;

@EnabledIfEnvironmentVariable(named = "CRETAS_WORKFLOW_PG_VERIFY", matches = "true")
class PaymentRecordNumberPostgresContractTest {
    private String allocate(Session session, String factory) {
        var service = new PaymentRecordServiceImpl(null, null, null, null, null, null, session);
        return ReflectionTestUtils.invokeMethod(service, "generatePaymentNumber", factory);
    }

    @Test
    void concurrentAllocationsAreUniqueAndTenantScoped() throws Exception {
        String url = DisposablePostgresTargetGuard.requireSafeUrl(System.getenv("CRETAS_WORKFLOW_PG_URL"));
        String schema = "payment_number_" + UUID.randomUUID().toString().replace("-", "");
        String user = System.getenv("CRETAS_WORKFLOW_PG_USER");
        String password = System.getenv().getOrDefault("CRETAS_WORKFLOW_PG_PASSWORD", "");
        try (var db = DriverManager.getConnection(url, user, password); var sql = db.createStatement()) {
            sql.execute("CREATE SCHEMA " + schema);
            try {
                sql.execute("CREATE TABLE " + schema + ".payment_records(factory_id varchar(191), payment_number varchar(50), deleted_at timestamp)");
                var registry = new StandardServiceRegistryBuilder()
                    .applySetting(AvailableSettings.JAKARTA_JDBC_URL, url + (url.contains("?") ? "&" : "?") + "currentSchema=" + schema)
                    .applySetting(AvailableSettings.JAKARTA_JDBC_USER, user)
                    .applySetting(AvailableSettings.JAKARTA_JDBC_PASSWORD, password)
                    .applySetting(AvailableSettings.HBM2DDL_AUTO, "none")
                    .build();
                try (SessionFactory sf = new MetadataSources(registry).buildMetadata().buildSessionFactory();
                     var worker = Executors.newSingleThreadExecutor();
                     Session first = sf.openSession()) {
                    var tx = first.beginTransaction();
                    String number = allocate(first, "F001");
                    assertTrue(number.matches("PAY-\\d{8}-0001"));
                    first.createNativeMutationQuery("INSERT INTO payment_records VALUES ('F001', :number, NULL)")
                            .setParameter("number", number).executeUpdate();
                    var pid = new CompletableFuture<Integer>();
                    var second = worker.submit(() -> sf.fromTransaction(s -> {
                        s.createNativeMutationQuery("SET LOCAL lock_timeout = '12s'").executeUpdate();
                        pid.complete(s.createNativeQuery("SELECT pg_backend_pid()", Integer.class).getSingleResult());
                        return allocate(s, "F001");
                    }));
                    try {
                        int backend = pid.get(5, TimeUnit.SECONDS);
                        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5);
                        boolean waiting = false;
                        while (System.nanoTime() < deadline && !second.isDone()) {
                            try (var rows = sql.executeQuery("SELECT cardinality(pg_blocking_pids(" + backend + "))")) {
                                rows.next();
                                if (rows.getInt(1) > 0) { waiting = true; break; }
                            }
                            Thread.sleep(25);
                        }
                        assertTrue(waiting, "second transaction must wait for the first");
                        String other = sf.fromTransaction(s -> allocate(s, "F002"));
                        assertEquals(number, other);
                        tx.commit();
                    } finally {
                        if (tx.isActive()) tx.rollback();
                    }
                    String prefix = number.substring(0, 13);
                    assertEquals(prefix + "0002", second.get(5, TimeUnit.SECONDS));
                    sql.execute("INSERT INTO " + schema + ".payment_records VALUES ('F001', '" + prefix + "0042', now())");
                    String next = sf.fromTransaction(s -> allocate(s, "F001"));
                    assertEquals(prefix + "0043", next);
                    sql.execute("INSERT INTO " + schema + ".payment_records VALUES ('F001', '" + prefix + "9999', NULL)");
                    assertThrows(BusinessException.class, () -> sf.fromTransaction(s -> allocate(s, "F001")));
                } finally {
                    StandardServiceRegistryBuilder.destroy(registry);
                }
            } finally {
                sql.execute("DROP SCHEMA " + schema + " CASCADE");
            }
        }
    }
}
