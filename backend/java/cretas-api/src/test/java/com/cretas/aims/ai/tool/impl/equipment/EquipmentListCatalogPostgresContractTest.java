package com.cretas.aims.ai.tool.impl.equipment;

import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.integration.DisposablePostgresTargetGuard;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.datasource.init.ScriptUtils;

import java.sql.DriverManager;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@EnabledIfEnvironmentVariable(named = "CRETAS_WORKFLOW_PG_VERIFY", matches = "true")
class EquipmentListCatalogPostgresContractTest {
    @Test
    void migrationMakesReadToolDiscoverableAndPreservesExistingRegistrations() throws Exception {
        var url = DisposablePostgresTargetGuard.requireSafeUrl(System.getenv("CRETAS_WORKFLOW_PG_URL"));
        var sql = new ClassPathResource("db/flyway/V20261229_01__register_equipment_list_read.sql");
        var tool = new EquipmentListTool();
        assertThat(tool.getAccessMode()).isEqualTo(ToolExecutor.AccessMode.READ);
        try (var db = DriverManager.getConnection(url, System.getenv("CRETAS_WORKFLOW_PG_USER"),
                System.getenv().getOrDefault("CRETAS_WORKFLOW_PG_PASSWORD", ""));
             var statement = db.createStatement()) {
            statement.execute("""
                    CREATE TEMP TABLE ai_intent_configs (
                        id varchar PRIMARY KEY, factory_id varchar, intent_code varchar NOT NULL,
                        intent_name varchar, intent_category varchar, sensitivity_level varchar, quota_cost integer,
                        keywords jsonb, required_roles jsonb, required_permission varchar, required_entities text,
                        priority integer, description text, tool_name varchar, semantic_domain varchar,
                        semantic_action varchar, semantic_object varchar, business_type varchar, is_active boolean,
                        created_at timestamp NOT NULL, updated_at timestamp NOT NULL, deleted_at timestamp,
                        UNIQUE(intent_code, factory_id), CONSTRAINT unique_code UNIQUE(intent_code))
                    """);
            statement.execute("""
                    INSERT INTO ai_intent_configs (id, factory_id, intent_code, tool_name, is_active, created_at, updated_at)
                    VALUES ('custom','OTHER','EQUIPMENT_LIST','custom_list',false,now(),now())
                    """);
            // A tenant-only registration must block a global rollout under the single-column key.
            assertThatThrownBy(() -> ScriptUtils.executeSqlScript(db, sql))
                    .rootCause().isInstanceOfSatisfying(java.sql.SQLException.class,
                            error -> assertThat(error.getSQLState()).isEqualTo("23505"));
            try (var rows = statement.executeQuery("SELECT factory_id, tool_name, is_active FROM ai_intent_configs")) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getString("factory_id")).isEqualTo("OTHER");
                assertThat(rows.getString("tool_name")).isEqualTo("custom_list");
                assertThat(rows.getBoolean("is_active")).isFalse();
                assertThat(rows.next()).isFalse();
            }
            // Keep both unique indexes for the normal rollout, rerun and disabled-record cases.
            assertThat(statement.executeUpdate(
                    "UPDATE pg_temp.ai_intent_configs SET intent_code='OTHER_LIST' WHERE id='custom'")).isOne();
            ScriptUtils.executeSqlScript(db, sql);
            ScriptUtils.executeSqlScript(db, sql);
            try (var rows = statement.executeQuery("""
                    SELECT tool_name, required_permission, intent_category FROM ai_intent_configs
                    WHERE intent_code = 'EQUIPMENT_LIST' AND deleted_at IS NULL AND is_active
                      AND factory_id IS NULL AND business_type = 'FACTORY'
                    """)) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getString("tool_name")).isEqualTo(tool.getToolName());
                assertThat(tool.getRequiredPermissions()).containsExactly(rows.getString("required_permission"));
                assertThat(rows.getString("intent_category")).isEqualTo("EQUIPMENT");
                assertThat(rows.next()).isFalse();
            }
            assertThat(statement.executeUpdate("UPDATE ai_intent_configs SET is_active=false WHERE factory_id IS NULL"))
                    .isOne();
            ScriptUtils.executeSqlScript(db, sql);
            try (var rows = statement.executeQuery("""
                    SELECT count(*), count(*) FILTER (WHERE is_active),
                           count(*) FILTER (WHERE factory_id='OTHER' AND tool_name='custom_list')
                    FROM ai_intent_configs
                    """)) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getInt(1)).isEqualTo(2);
                assertThat(rows.getInt(2)).isZero();
                assertThat(rows.getInt(3)).isOne();
            }
        }
    }
}
