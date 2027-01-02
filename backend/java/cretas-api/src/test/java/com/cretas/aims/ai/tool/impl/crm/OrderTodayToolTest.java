package com.cretas.aims.ai.tool.impl.crm;

import com.cretas.aims.entity.inventory.SalesOrder;
import com.cretas.aims.ai.tool.TimeRangeFilter;
import com.cretas.aims.repository.inventory.SalesOrderRepository;
import org.junit.jupiter.api.Test;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class OrderTodayToolTest {

    @Test
    void onlyTheExactDayReadFromTheRepositorySuppressesThePeriodWarning() {
        var repository = mock(SalesOrderRepository.class);
        var tool = new OrderTodayTool(repository);
        org.springframework.test.util.ReflectionTestUtils.setField(tool, "businessRowScope",
                com.cretas.aims.security.CustomerScopeTestFixture.unrestricted());
        var result = tool.doExecute("F001", Map.of(), Map.of());
        LocalDate today = (LocalDate) result.get("orderDate");
        verify(repository).findByFactoryIdAndDateRange("F001", today, today);
        var annotated = TimeRangeFilter.annotate(tool.getParametersSchema(),
                Map.of(TimeRangeFilter.SAID, today + "~" + today), result);
        assertThat(TimeRangeFilter.notAppliedNotice(annotated)).isNull();
        assertThat(TimeRangeFilter.appliedLabel(annotated)).isEqualTo(today + " 至 " + today);
        for (String period : List.of(today.minusDays(1) + "~" + today.minusDays(1),
                today.minusWeeks(1) + "~" + today, today + "~" + today.plusDays(1))) {
            var different = TimeRangeFilter.annotate(tool.getParametersSchema(),
                    Map.of(TimeRangeFilter.SAID, period), result);
            assertThat(TimeRangeFilter.notAppliedNotice(different)).contains(period.split("~"));
        }
    }

    @Test
    void readsTodaysOrdersFromCanonicalRepository() {
        SalesOrderRepository repository = mock(SalesOrderRepository.class);
        LocalDate today = LocalDate.now();
        SalesOrder order = new SalesOrder();
        order.setId("SO-ID-1");
        when(repository.findByFactoryIdAndDateRange("F001", today, today)).thenReturn(List.of(order));

        var tool = new OrderTodayTool(repository);
        org.springframework.test.util.ReflectionTestUtils.setField(tool, "businessRowScope", com.cretas.aims.security.CustomerScopeTestFixture.unrestricted());
        Map<String, Object> result = tool.doExecute("F001", Map.of(), Map.of());

        assertThat(result.get("source")).isEqualTo("sales_orders");
        assertThat(result.get("total")).isEqualTo(1);
        verify(repository).findByFactoryIdAndDateRange(eq("F001"), eq(today), eq(today));
    }
}
