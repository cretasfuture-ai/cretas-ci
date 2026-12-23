package com.cretas.aims.integration;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.Statement;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** B788 real PostgreSQL proof for the lock and tenant/date sequence SQL. */
@EnabledIfEnvironmentVariable(named = "CRETAS_WORKFLOW_PG_VERIFY", matches = "true")
class PaymentRecordNumberPostgresContractTest {
    private static final String DATE = LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE);
    private static final String PREFIX = "PAY-" + DATE + "-%";
    private static final String PATTERN = "^PAY-" + DATE + "-[0-9]{4}$";

    private static Connection connect() throws Exception {
        return DriverManager.getConnection(System.getenv("CRETAS_WORKFLOW_PG_URL"),
                System.getenv("CRETAS_WORKFLOW_PG_USER"),
                System.getenv().getOrDefault("CRETAS_WORKFLOW_PG_PASSWORD", ""));
    }

    @Test
    void concurrentAllocationsAreUniqueAndTenantScoped() throws Exception {
        String table = "payment_number_" + UUID.randomUUID().toString().replace("-", "");
        try (Connection setup = connect(); Statement statement = setup.createStatement()) {
            statement.execute("CREATE TABLE " + table + " (id varchar PRIMARY KEY, factory_id varchar NOT NULL, "
                    + "payment_number varchar NOT NULL, deleted_at timestamp NULL)");
        }
        CountDownLatch firstLocked = new CountDownLatch(1);
        CountDownLatch releaseFirst = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var first = pool.submit(() -> allocate(table, "F001", firstLocked, releaseFirst));
            assertTrue(firstLocked.await(15, TimeUnit.SECONDS));
            var second = pool.submit(() -> allocate(table, "F001", new CountDownLatch(0), releaseFirst));
            Thread.sleep(250);
            releaseFirst.countDown();
            assertThat(first.get()).matches("PAY-\\d{8}-0001");
            assertThat(second.get()).matches("PAY-\\d{8}-0002");
            assertThat(allocate(table, "F002", new CountDownLatch(0), new CountDownLatch(0)))
                    .matches("PAY-\\d{8}-0001");
        } finally {
            try (Connection cleanup = connect(); Statement statement = cleanup.createStatement()) {
                statement.execute("DROP TABLE IF EXISTS " + table);
            }
        }
    }

    private static String allocate(String table, String factoryId, CountDownLatch locked,
                                   CountDownLatch release) throws Exception {
        try (Connection connection = connect()) {
            connection.setAutoCommit(false);
            String seed = "payment-number:" + factoryId + ":" + DATE;
            try (var lock = connection.prepareStatement(
                    "SELECT pg_advisory_xact_lock(hashtextextended(CAST(? AS text), 0))")) {
                lock.setString(1, seed);
                try (ResultSet ignored = lock.executeQuery()) { ignored.next(); }
            }
            locked.countDown();
            if (release.getCount() > 0) assertTrue(release.await(15, TimeUnit.SECONDS));
            long max;
            try (var query = connection.prepareStatement("SELECT COALESCE(MAX(CAST(SUBSTRING(payment_number FROM 14 FOR 4) AS BIGINT)), 0) "
                    + "FROM " + table + " WHERE factory_id=? AND payment_number LIKE ? AND payment_number ~ ? AND deleted_at IS NULL")) {
                query.setString(1, factoryId); query.setString(2, PREFIX); query.setString(3, PATTERN);
                try (ResultSet rows = query.executeQuery()) { rows.next(); max = rows.getLong(1); }
            }
            String number = String.format("PAY-%s-%04d", DATE, max + 1);
            try (var insert = connection.prepareStatement("INSERT INTO " + table + "(id,factory_id,payment_number) VALUES(?,?,?)")) {
                insert.setString(1, UUID.randomUUID().toString()); insert.setString(2, factoryId); insert.setString(3, number); insert.executeUpdate();
            }
            connection.commit();
            return number;
        }
    }
}
