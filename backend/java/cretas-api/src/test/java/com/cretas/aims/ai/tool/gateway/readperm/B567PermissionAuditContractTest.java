package com.cretas.aims.ai.tool.gateway.readperm;

import com.cretas.aims.ai.tool.ToolExecutor;
import com.cretas.aims.ai.tool.ToolRbacEnforcer;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.function.Function;
import java.util.stream.Collectors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class B567PermissionAuditContractTest {
    private static final List<String> REVIEW = List.of("bom_expansion_calculate", "bom_recipe_query",
            "business_link_query", "material_worker_count", "print_document", "scale_protocol_detect");

    @Test
    void compareEveryScannedReadAgainstRawAndEffectiveRbac() throws Exception {
        var tools = ToolReadPermissionShadowProbeTest.readTools().stream()
                .collect(Collectors.toMap(ToolExecutor::getToolName, Function.identity()));
        var raw = (Map<?, ?>) ReflectionTestUtils.getField(ToolRbacEnforcer.class, "TOOL_PERMISSION_MAP");
        var mapped = tools.keySet().stream().filter(raw::containsKey).toList();
        var enforcer = new ToolRbacEnforcer();
        // The read gate can add a requirement where legacy RBAC has no code. It must never
        // contradict an effective or raw mapping, or infer admission solely from sensitive fields.
        var readOnlyCodes = tools.values().stream()
                .filter(tool -> enforcer.resolveRequiredPermissions(tool).isEmpty())
                .map(ToolExecutor::getToolName)
                .filter(ToolReadPermissionRegistry.TOOL_DECLARATIONS::containsKey).toList();
        for (String name : readOnlyCodes) {
            assertThat(raw.containsKey(name)).as(name).isFalse();
            assertThat(ToolReadPermissionRegistry.resolve(tools.get(name)).orElseThrow().toolPermissions())
                    .as(name).isNotEmpty().isEqualTo(ToolReadPermissionRegistry.TOOL_DECLARATIONS.get(name));
        }
        var shared = tools.keySet().stream().filter(name -> !readOnlyCodes.contains(name)).toList();
        var findings = audit(shared, tools, enforcer);
        System.out.printf("B567 reads=%d rawMapped=%d registryOnlyCodes=%d findings=%s%n",
                tools.size(), mapped.size(), readOnlyCodes.size(), findings);
        assertThat(tools.size()).isGreaterThan(100);
        assertThat(mapped).isNotEmpty();
        assertThat(findings).isEmpty();
    }

    @Test
    void scannerCoversEveryReviewTarget() throws Exception {
        var tools = reviewTools();
        assertThat(tools.keySet()).containsExactlyInAnyOrderElementsOf(REVIEW);
    }

    @Test
    void requireExplicitMappingsBeforeEnforcement() throws Exception {
        var tools = reviewTools();
        assertThat(ToolReadPermissionRegistry.ROLE_DECLARATIONS.keySet()).containsExactlyInAnyOrderElementsOf(REVIEW);
        tools.forEach((name, tool) -> {
            assertThat(tool.requiresPermission()).as(name).isTrue();
            assertThat(tool.getRequiredRoles()).as(name).isEqualTo(ToolReadPermissionRegistry.ROLE_DECLARATIONS.get(name));
            assertThat(tool.hasPermission("operator")).as(name).isFalse();
        });
        var findings = audit(REVIEW, tools, new ToolRbacEnforcer());
        System.out.println("B567 permission gaps: " + findings);
        assertThat(findings).as("B567 unresolved permissions").isEmpty();
    }

    private static Map<String, ToolExecutor> reviewTools() throws Exception {
        return ToolReadPermissionShadowProbeTest.readTools().stream()
                .filter(tool -> REVIEW.contains(tool.getToolName()))
                .collect(Collectors.toMap(ToolExecutor::getToolName, Function.identity()));
    }

    @Test
    void reportsAllGapsWithoutHidingMissingToolsOrConflictingCodes() {
        var enforcer = mock(ToolRbacEnforcer.class);
        var missing = fixture("missing", Set.of());
        var conflict = fixture("conflict", Set.of("fixture:read"));
        when(enforcer.resolveRequiredPermissions(missing)).thenReturn(Set.of());
        when(enforcer.resolveRequiredPermissions(conflict)).thenReturn(Set.of("other:read"));
        assertThat(audit(List.of("absent", "missing", "conflict"),
                Map.of("missing", missing, "conflict", conflict), enforcer))
                .containsExactlyInAnyOrderEntriesOf(Map.of("absent", "NOT_SCANNED",
                        "missing", "NO_MAPPING", "conflict", "RBAC_MISMATCH"));
    }

    @Test
    void detectsRawMappingConflictEvenWhenBothResolversAgree() {
        String name = "customer_active";
        var declared = Set.of("fixture:read");
        var tool = fixture(name, declared);
        var enforcer = new ToolRbacEnforcer();
        assertThat(ToolReadPermissionRegistry.resolve(tool).orElseThrow().toolPermissions()).isEqualTo(declared);
        assertThat(enforcer.resolveRequiredPermissions(tool)).isEqualTo(declared);
        assertThat(audit(List.of(name), Map.of(name, tool), enforcer))
                .containsExactlyEntriesOf(Map.of(name, "RBAC_MISMATCH"));
    }

    @Test
    void matchingRawMappingPasses() {
        String name = "customer_active";
        var enforcer = new ToolRbacEnforcer();
        var mapped = enforcer.resolveRequiredPermissions(fixture(name, Set.of()));
        assertThat(mapped).isNotEmpty();
        assertThat(audit(List.of(name), Map.of(name, fixture(name, mapped)), enforcer)).isEmpty();
    }

    @Test
    void matchingExplicitCodesPass() {
        var tool = fixture("matching", Set.of("fixture:read"));
        assertThat(audit(List.of("matching"), Map.of("matching", tool), new ToolRbacEnforcer())).isEmpty();
    }

    private static ToolExecutor fixture(String name, Set<String> codes) {
        var tool = mock(ToolExecutor.class);
        when(tool.getToolName()).thenReturn(name);
        when(tool.getRequiredPermissions()).thenReturn(codes);
        return tool;
    }

    private static Map<String, String> audit(List<String> names, Map<String, ToolExecutor> tools,
                                             ToolRbacEnforcer enforcer) {
        Map<String, String> findings = new TreeMap<>();
        // The effective RBAC resolver hides the raw mapping when a tool declares its own codes.
        var rawMappings = (Map<?, ?>) ReflectionTestUtils.getField(ToolRbacEnforcer.class, "TOOL_PERMISSION_MAP");
        for (String name : names) {
            ToolExecutor tool = tools.get(name);
            if (tool == null) {
                findings.put(name, "NOT_SCANNED");
                continue;
            }
            var declaration = ToolReadPermissionRegistry.resolve(tool);
            var codes = enforcer.resolveRequiredPermissions(tool);
            if (declaration.isEmpty()) {
                findings.put(name, codes.isEmpty() ? "NO_MAPPING" : "RBAC_ONLY");
            } else if (!codes.equals(declaration.get().toolPermissions())
                    || (rawMappings.containsKey(name) && !codes.equals(rawMappings.get(name)))) {
                findings.put(name, "RBAC_MISMATCH");
            } else if (codes.isEmpty() && !ToolReadPermissionRegistry.LOGIN_ONLY_TOOLS.contains(name)
                    && !ToolReadPermissionRegistry.ROLE_TOOLS.contains(name)) {
                // Sensitive-field metadata alone does not establish tool access.
                findings.put(name, "FIELDS_ONLY");
            }
        }
        return findings;
    }
}
