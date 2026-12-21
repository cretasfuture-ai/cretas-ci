package com.cretas.aims.service.reports;

import com.cretas.aims.entity.inventory.SalesOrder;
import com.cretas.aims.entity.inventory.SalesOrderItem;
import com.cretas.aims.integration.DisposablePostgresTargetGuard;
import com.cretas.aims.service.inventory.impl.SalesServiceImpl;
import com.cretas.aims.service.production.PendingProductionCost;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.SingleConnectionDataSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

@EnabledIfEnvironmentVariable(named = "CRETAS_WORKFLOW_PG_URL", matches = ".+")
class AmbiguousShipmentPostgresTest {
    private final LocalDate day = LocalDate.of(2026, 9, 15);
    private final SingleConnectionDataSource source = new SingleConnectionDataSource(
            DisposablePostgresTargetGuard.requireSafeUrl(System.getenv("CRETAS_WORKFLOW_PG_URL")),
            System.getenv().getOrDefault("CRETAS_WORKFLOW_PG_USER", "cretas_ci"),
            System.getenv().getOrDefault("CRETAS_WORKFLOW_PG_PASSWORD", ""), true);
    private final JdbcTemplate jdbc = new JdbcTemplate(source);
    private final PendingProductionCost costs = new PendingProductionCost(jdbc);

    @BeforeEach void seed() {
        jdbc.execute("""
            CREATE TEMP TABLE production_plans(id text,factory_id text,status text,deleted_at timestamp,end_time timestamp);
            CREATE TEMP TABLE production_interim_settlement(id text,factory_id text,production_plan_id text,
                summary jsonb,deleted_at timestamp,posted_at timestamp);
            CREATE TEMP TABLE process_sheet_rows(factory_id text,plan_id text,row_payload jsonb,
                deleted_at timestamp,interim_settled_at timestamp);
            CREATE TEMP TABLE finished_goods_batches(id text,factory_id text,product_type_id text,
                deleted_at timestamp,production_plan_id text,batch_number text,unit_cost numeric);
            CREATE TEMP TABLE batch_lineage_edges(factory_id text,target_id text,source_id text,
                target_type text,source_type text,edge_type text,deleted_at timestamp,meta jsonb);
            CREATE TEMP TABLE sales_orders(id text,factory_id text,order_date date,status text,deleted_at timestamp);
            CREATE TEMP TABLE sales_order_items(id bigint,sales_order_id text,product_type_id text,
                product_name text,unit text,quantity numeric,unit_price numeric,cost_unit_price numeric,
                discount_rate numeric,deleted_at timestamp);
            CREATE TEMP TABLE sales_delivery_records(id text,factory_id text,sales_order_id text,
                record_role text,status text,deleted_at timestamp);
            CREATE TEMP TABLE sales_delivery_items(id bigint,delivery_record_id text,product_type_id text,
                sales_order_item_id bigint,delivered_quantity numeric,deleted_at timestamp);
            INSERT INTO sales_orders VALUES ('o','F','2026-09-15','CONFIRMED',null),('other','F','2026-09-15','CONFIRMED',null);
            INSERT INTO sales_order_items VALUES (1,'o','A','A','kg',1,100,60,0,null),(2,'o','A','A','kg',1,100,60,0,null),
                (3,'other','A','A','kg',1,100,60,0,null),(4,'o','B','B','kg',1,100,60,0,null);
            INSERT INTO sales_delivery_records VALUES ('r','F','o',null,'SHIPPED',null);
            INSERT INTO sales_delivery_items VALUES (11,'r','A',null,1,null);
            INSERT INTO finished_goods_batches VALUES ('b','F','A',null,null,'batch',60);
            INSERT INTO batch_lineage_edges VALUES ('F','r','b','SHIPMENT_RECORD','FINISHED_BATCH','FINISHED_TO_SHIPMENT',null,
                '{"shipmentCarrier":"SALES_DELIVERY_RECORD","origin":"SALES_DELIVERY_SHIPMENT","deliveryItemId":"11","costOrderFrozen":"true"}');
            """);
    }

    @AfterEach void close() { source.destroy(); }

    @Test void reportCountsShipmentOnceAndKeepsUnrelatedRevenue() {
        var query = new OperatingReportGrossMarginQuery(jdbc, costs);
        var pending = costs.findPendingShipmentLinesByOrderDate("F", day, day);
        assertThat(pending).hasSize(1);
        assertThat(pending.get(0).salesOrderItemId()).isNull();
        assertThat(costs.findPendingShipmentLinesByOrderDate("other", day, day)).isEmpty();
        assertThat(costs.findPendingShipmentLinesByOrderDate("F", day.plusDays(1), day.plusDays(1))).isEmpty();
        var result = query.fetch("F", day, day);
        var summary = (Map<?, ?>) result.get("summary");
        assertThat(result.get("pendingProductionCostCount")).isEqualTo(1);
        assertThat((BigDecimal) summary.get("revenue")).isEqualByComparingTo("400");
        assertThat((BigDecimal) summary.get("costedRevenue")).isEqualByComparingTo("200");
        assertThat(summary.get("grossProfit")).isNull();
        assertThat(summary.get("marginRate")).isNull();
        jdbc.update("UPDATE sales_delivery_items SET sales_order_item_id=3");
        assertThat(query.fetch("F", day, day).get("pendingProductionCostCount")).isEqualTo(0);
        jdbc.update("UPDATE sales_delivery_items SET sales_order_item_id=1");
        summary = (Map<?, ?>) query.fetch("F", day, day).get("summary");
        assertThat((BigDecimal) summary.get("costedRevenue")).isEqualByComparingTo("300");
        jdbc.update("UPDATE sales_delivery_items SET sales_order_item_id=null");
        jdbc.update("DELETE FROM sales_order_items WHERE id=2");
        assertThat(costs.findPendingShipmentLinesByOrderDate("F",day,day).get(0).salesOrderItemId()).isEqualTo(1L);
    }

    @Test void deletedReferenceSuppressesOnlyMatchingLivePricesUntilRelease() {
        var query = new OperatingReportGrossMarginQuery(jdbc, costs);
        jdbc.update("UPDATE sales_order_items SET deleted_at=now() WHERE id=2");
        jdbc.update("UPDATE sales_delivery_items SET sales_order_item_id=2");
        var result = query.fetch("F", day, day);
        var summary = (Map<?, ?>) result.get("summary");
        assertThat(summary.get("grossProfit")).isNull();
        assertThat(summary.get("marginRate")).isNull();
        assertThat(result.get("pendingProductionCostCount")).isEqualTo(1);
        assertThat((BigDecimal) summary.get("costedRevenue")).isEqualByComparingTo("200");

        jdbc.update("UPDATE sales_order_items SET deleted_at=now() WHERE id IN (3,4)");
        summary = (Map<?, ?>) query.fetch("F", day, day).get("summary");
        assertThat((BigDecimal) summary.get("revenue")).isEqualByComparingTo("100");
        assertThat(summary.get("grossProfit")).isNull();
        assertThat(summary.get("marginRate")).isNull();

        jdbc.update("INSERT INTO sales_order_items VALUES (5,'o','A','A','kg',1,100,60,0,null)");
        result = query.fetch("F", day, day);
        assertThat(result.get("pendingProductionCostCount")).isEqualTo(1);
        assertThat((BigDecimal) ((Map<?, ?>) result.get("summary")).get("costedRevenue")).isZero();
        jdbc.update("UPDATE batch_lineage_edges SET meta=meta-'costOrderFrozen'");
        jdbc.update("UPDATE sales_order_items SET cost_unit_price=100");
        summary = (Map<?, ?>) query.fetch("F", day, day).get("summary");
        assertThat((BigDecimal) summary.get("grossProfit")).isZero();
        assertThat((BigDecimal) summary.get("marginRate")).isZero();
    }

    @Test void invalidReferencesCannotTriggerLocalFallback() {
        var query = new OperatingReportGrossMarginQuery(jdbc, costs);
        jdbc.update("INSERT INTO sales_orders VALUES ('foreign','G','2026-09-15','CONFIRMED',null)");
        jdbc.update("INSERT INTO sales_order_items VALUES (5,'foreign','A','A','kg',1,100,60,0,null)");
        for (long id : List.of(3L, 4L, 5L, 99L)) {
            jdbc.update("UPDATE sales_delivery_items SET sales_order_item_id=?", id);
            assertThat(query.fetch("F", day, day).get("pendingProductionCostCount")).isEqualTo(0);
            jdbc.update("UPDATE sales_order_items SET deleted_at=now() WHERE id=?", id);
            assertThat(query.fetch("F", day, day).get("pendingProductionCostCount")).isEqualTo(0);
        }
    }

    @Test void orderProfitRecoversAfterRelease() {
        var service = mock(SalesServiceImpl.class, CALLS_REAL_METHODS);
        ReflectionTestUtils.setField(service, "pendingProductionCost", costs);
        var order = new SalesOrder();
        order.setOrderDate(day);
        order.setTotalAmount(new BigDecimal("200"));
        order.setEstimatedProfit(new BigDecimal("80"));
        order.setItems(new java.util.ArrayList<>());
        for (long id : List.of(1L,2L)) {
            var item = new SalesOrderItem();
            item.setId(id);
            item.setProductTypeId("A");
            item.setQuantity(BigDecimal.ONE);
            item.setUnitPrice(new BigDecimal("100"));
            item.setCostUnitPrice(new BigDecimal("60"));
            order.getItems().add(item);
        }
        doReturn(order).when(service).getSalesOrderById("F","o");
        var result = service.getOrderCostBreakdown("F","o");
        assertThat(result.getPendingProductionCostCount()).isEqualTo(1);
        assertThat(result.getActualProfit()).isNull();
        assertThat(result.getCurrentEstimatedProfit()).isNull();
        assertThat(result.getProfitMarginActual()).isNull();
        assertThat(result.getProfitMarginEstimated()).isNull();
        jdbc.update("UPDATE batch_lineage_edges SET meta=meta-'costOrderFrozen'");
        assertThat(service.getOrderCostBreakdown("F","o").getActualProfit()).isEqualByComparingTo("80");
    }
}
