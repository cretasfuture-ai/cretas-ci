package com.cretas.aims.ai.tool.impl;

import com.cretas.aims.ai.tool.ToolRbacEnforcer;
import com.cretas.aims.ai.tool.gateway.readperm.ToolReadPermissionRegistry;
import com.cretas.aims.ai.tool.impl.bom.BomRecipeQueryTool;
import com.cretas.aims.ai.tool.impl.hr.QueryOnlineStaffCountTool;
import com.cretas.aims.entity.bom.BomRecipe;
import com.cretas.aims.entity.bom.BomRecipeItem;
import com.cretas.aims.entity.bom.BomSeasoningItem;
import com.cretas.aims.repository.ProductTypeRepository;
import com.cretas.aims.repository.TimeClockRecordRepository;
import com.cretas.aims.service.TimeClockService;
import com.cretas.aims.service.bom.BomRecipeService;
import com.cretas.aims.service.processsecret.ProcessSecretAccessService;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import org.hibernate.collection.spi.PersistentBag;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * B567 Android QA P0 contract tests for bom_recipe_query and query_online_staff_count:
 * 1) bom_recipe_query denies operator, allows factory_super_admin/workshop_supervisor,
 *    and avoids LazyInitializationException ("结果处理失败") when serializing detached BomRecipe.
 * 2) query_online_staff_count requires hr:read / hr:read_write (denying operator) and returns
 *    actual distinct clocked-in headcount + active employee count matching TimeClockServiceImpl output.
 */
class B567AndroidP0ToolsContractTest {

    private static final String FACTORY = "F006";

    @Test
    @DisplayName("bom_recipe_query enforces RBAC roles matching ToolReadPermissionRegistry and denies operator")
    void bomRecipeQueryEnforcesRoles() {
        BomRecipeQueryTool tool = new BomRecipeQueryTool();

        assertThat(tool.requiresPermission()).isTrue();
        assertThat(tool.getRequiredRoles())
                .isEqualTo(ToolReadPermissionRegistry.ROLE_DECLARATIONS.get("bom_recipe_query"));
        assertThat(tool.hasPermission("operator")).isFalse();
        assertThat(tool.hasPermission("yield_operator")).isFalse();
        assertThat(tool.hasPermission("warehouse_worker")).isFalse();
        assertThat(tool.hasPermission("viewer")).isFalse();
        assertThat(tool.hasPermission(null)).isFalse();
        assertThat(tool.hasPermission("factory_super_admin")).isTrue();
        assertThat(tool.hasPermission("workshop_supervisor")).isTrue();
        assertThat(tool.hasPermission("finance_manager")).isTrue();
    }

    @Test
    @DisplayName("bom_recipe_query hydrates current recipe and strips uninitialized lazy seasoningItems proxy")
    @SuppressWarnings("unchecked")
    void bomRecipeQuerySerializesWithoutLazyInitializationFailure() throws Exception {
        BomRecipeService recipeService = mock(BomRecipeService.class);
        ProductTypeRepository productTypes = mock(ProductTypeRepository.class);
        ProcessSecretAccessService secrets = mock(ProcessSecretAccessService.class);

        when(secrets.decide(any(), anyString(), any(), any()))
                .thenReturn(new ProcessSecretAccessService.Decision(
                        ProcessSecretAccessService.Outcome.NOT_PROTECTED, null, null));

        BomRecipe detachedCurrent = new BomRecipe();
        detachedCurrent.setId("R-100");
        detachedCurrent.setProductTypeId("PT-100");
        detachedCurrent.setProductName("红烧肉");
        detachedCurrent.setItems(new PersistentBag<>());
        detachedCurrent.setSeasoningItems(new PersistentBag<>());

        BomRecipe hydrated = new BomRecipe();
        hydrated.setId("R-100");
        hydrated.setProductTypeId("PT-100");
        hydrated.setProductName("红烧肉");
        BomRecipeItem item = new BomRecipeItem();
        item.setId(1L);
        item.setMaterialName("五花肉");
        item.setStandardQuantity(new BigDecimal("500"));
        item.setUnit("g");
        hydrated.setItems(List.of(item));
        hydrated.setSeasoningItems(new PersistentBag<>());

        when(recipeService.getCurrentRecipe(FACTORY, "PT-100")).thenReturn(Optional.of(detachedCurrent));
        when(recipeService.getRecipe(FACTORY, "R-100")).thenReturn(hydrated);

        BomRecipeQueryTool tool = new BomRecipeQueryTool();
        ReflectionTestUtils.setField(tool, "recipeService", recipeService);
        ReflectionTestUtils.setField(tool, "productTypeRepository", productTypes);
        ReflectionTestUtils.setField(tool, "processSecretAccessService", secrets);

        Map<String, Object> out = (Map<String, Object>) ReflectionTestUtils.invokeMethod(
                tool, "doExecute", FACTORY, new HashMap<>(Map.of("productTypeId", "PT-100")), new HashMap<>());

        ObjectMapper mapper = new ObjectMapper().registerModule(new JavaTimeModule());
        String json = mapper.writeValueAsString(out);

        assertThat(out.get("message")).isEqualTo("查询成功");
        assertThat(json).contains("红烧肉", "五花肉");
        verify(recipeService).getRecipe(FACTORY, "R-100");
        assertThat(hydrated.getSeasoningItems()).isEmpty();
    }

    @Test
    @DisplayName("bom_recipe_query replaces uninitialized lazy collections even if getRecipe returns a proxy")
    @SuppressWarnings("unchecked")
    void bomRecipeQueryByIdReplacesLazyCollections() throws Exception {
        BomRecipeService recipeService = mock(BomRecipeService.class);
        ProductTypeRepository productTypes = mock(ProductTypeRepository.class);
        ProcessSecretAccessService secrets = mock(ProcessSecretAccessService.class);

        when(secrets.decide(any(), anyString(), any(), any()))
                .thenReturn(new ProcessSecretAccessService.Decision(
                        ProcessSecretAccessService.Outcome.NOT_PROTECTED, null, null));

        BomRecipe lazyRecipe = new BomRecipe();
        lazyRecipe.setId("R-200");
        lazyRecipe.setProductTypeId("PT-200");
        lazyRecipe.setProductName("卤猪蹄");
        lazyRecipe.setItems(new PersistentBag<>());
        lazyRecipe.setSeasoningItems(new PersistentBag<>());

        when(recipeService.getRecipe(FACTORY, "R-200")).thenReturn(lazyRecipe);

        BomRecipeQueryTool tool = new BomRecipeQueryTool();
        ReflectionTestUtils.setField(tool, "recipeService", recipeService);
        ReflectionTestUtils.setField(tool, "productTypeRepository", productTypes);
        ReflectionTestUtils.setField(tool, "processSecretAccessService", secrets);

        Map<String, Object> out = (Map<String, Object>) ReflectionTestUtils.invokeMethod(
                tool, "doExecute", FACTORY, new HashMap<>(Map.of("recipeId", "R-200")), new HashMap<>());

        ObjectMapper mapper = new ObjectMapper().registerModule(new JavaTimeModule());
        String json = mapper.writeValueAsString(out);

        assertThat(json).contains("卤猪蹄");
        assertThat(lazyRecipe.getItems()).isEmpty();
        assertThat(lazyRecipe.getSeasoningItems()).isEmpty();
    }

    @Test
    @DisplayName("bom_recipe_query preserves initialized seasoningItems when loaded")
    @SuppressWarnings("unchecked")
    void bomRecipeQueryPreservesSeasoningItems() throws Exception {
        BomRecipeService recipeService = mock(BomRecipeService.class);
        ProductTypeRepository productTypes = mock(ProductTypeRepository.class);
        ProcessSecretAccessService secrets = mock(ProcessSecretAccessService.class);

        when(secrets.decide(any(), anyString(), any(), any()))
                .thenReturn(new ProcessSecretAccessService.Decision(
                        ProcessSecretAccessService.Outcome.NOT_PROTECTED, null, null));

        BomRecipe recipe = new BomRecipe();
        recipe.setId("R-300");
        recipe.setProductTypeId("PT-300");
        recipe.setProductName("酱卤牛肉");
        BomSeasoningItem seasoning = new BomSeasoningItem();
        seasoning.setId(9L);
        seasoning.setName("八角");
        recipe.setSeasoningItems(List.of(seasoning));

        when(recipeService.getRecipe(FACTORY, "R-300")).thenReturn(recipe);

        BomRecipeQueryTool tool = new BomRecipeQueryTool();
        ReflectionTestUtils.setField(tool, "recipeService", recipeService);
        ReflectionTestUtils.setField(tool, "productTypeRepository", productTypes);
        ReflectionTestUtils.setField(tool, "processSecretAccessService", secrets);

        Map<String, Object> out = (Map<String, Object>) ReflectionTestUtils.invokeMethod(
                tool, "doExecute", FACTORY, new HashMap<>(Map.of("recipeId", "R-300")), new HashMap<>());

        String json = new ObjectMapper().registerModule(new JavaTimeModule()).writeValueAsString(out);
        assertThat(json).contains("酱卤牛肉", "八角");
    }

    @Test
    @DisplayName("query_online_staff_count requires hr:read/hr:read_write and formats actual clocked-in counts")
    @SuppressWarnings("unchecked")
    void queryOnlineStaffCountEnforcesHrPermissionsAndFormatsCounts() {
        TimeClockService timeClockService = mock(TimeClockService.class);
        TimeClockRecordRepository clockRepo = mock(TimeClockRecordRepository.class);
        LocalDate today = LocalDate.now();

        Map<String, Object> stats = new HashMap<>();
        stats.put("totalRecords", 7);
        stats.put("totalEmployees", 12L);
        stats.put("normalCount", 6);
        stats.put("lateCount", 1);
        stats.put("earlyLeaveCount", 0);
        stats.put("absentCount", 5);
        when(timeClockService.getAllEmployeesAttendanceStatistics(FACTORY, today, today)).thenReturn(stats);
        when(clockRepo.countDistinctUsersByFactoryIdAndClockDateBetween(
                eq(FACTORY), any(LocalDateTime.class), any(LocalDateTime.class))).thenReturn(5L);

        QueryOnlineStaffCountTool tool = new QueryOnlineStaffCountTool();
        ReflectionTestUtils.setField(tool, "timeClockService", timeClockService);
        ReflectionTestUtils.setField(tool, "timeClockRecordRepository", clockRepo);

        assertThat(tool.getRequiredPermissions()).containsExactlyInAnyOrder("hr:read", "hr:read_write");
        assertThat(new ToolRbacEnforcer().resolveRequiredPermissions(tool))
                .containsExactlyInAnyOrder("hr:read", "hr:read_write");

        Map<String, Object> out = (Map<String, Object>) ReflectionTestUtils.invokeMethod(
                tool, "doExecute", FACTORY, new HashMap<>(), new HashMap<>());

        assertThat(out.get("message")).isEqualTo("今日在岗员工 5 人，共 12 名员工");
        Map<String, Object> data = (Map<String, Object>) out.get("data");
        assertThat(data.get("onlineCount")).isEqualTo(5L);
        assertThat(data.get("activeEmployeeCount")).isEqualTo(12L);
        assertThat(data.get("totalEmployees")).isEqualTo(12L);
        assertThat(data.get("date")).isEqualTo(today.toString());
    }

    @Test
    @DisplayName("query_online_staff_count falls back to legacy employees list if repository is absent")
    @SuppressWarnings("unchecked")
    void queryOnlineStaffCountLegacyFallback() {
        TimeClockService timeClockService = mock(TimeClockService.class);
        LocalDate today = LocalDate.now();
        when(timeClockService.getAllEmployeesAttendanceStatistics(FACTORY, today, today))
                .thenReturn(Map.of("employees", List.of(
                        Map.of("userId", 1L, "presentDays", 1),
                        Map.of("userId", 2L, "presentDays", 0),
                        Map.of("userId", 3L, "presentDays", 1))));

        QueryOnlineStaffCountTool tool = new QueryOnlineStaffCountTool();
        ReflectionTestUtils.setField(tool, "timeClockService", timeClockService);

        Map<String, Object> out = (Map<String, Object>) ReflectionTestUtils.invokeMethod(
                tool, "doExecute", FACTORY, new HashMap<>(), new HashMap<>());

        assertThat(out.get("message")).isEqualTo("今日在岗员工 2 人，共 3 名员工");
    }
}
