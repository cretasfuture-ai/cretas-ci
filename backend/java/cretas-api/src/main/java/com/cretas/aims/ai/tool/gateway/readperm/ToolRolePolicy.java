package com.cretas.aims.ai.tool.gateway.readperm;

import com.cretas.aims.repository.FactoryFeatureConfigRepository;
import org.springframework.stereotype.Component;

import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;

/** Per-factory role overrides for the small set of role-scoped AI read tools. */
@Component
public class ToolRolePolicy {
    public static final String MODULE_ID = "ai_tool_read_roles";
    private final FactoryFeatureConfigRepository features;

    public ToolRolePolicy(FactoryFeatureConfigRepository features) {
        this.features = features;
    }

    public Set<String> roles(String factoryId, String toolName) {
        Set<String> defaults = ToolReadPermissionRegistry.ROLE_DECLARATIONS.getOrDefault(toolName, Set.of());
        // Role-scoped tools must have a tenant context. A missing factory is never a reason
        // to fall back to defaults (especially for an administrator/platform principal).
        if (factoryId == null || factoryId.isBlank()) return Set.of();
        if (features == null) return Set.of();
        try {
            var row = features.findByFactoryIdAndModuleIdAndDeletedAtIsNull(factoryId, MODULE_ID);
            if (row.isEmpty()) return defaults;
            if (!Boolean.TRUE.equals(row.get().getEnabled())) return Set.of();
            Map<String, Object> config = row.get().getConfig();
            if (config == null || !(config.get("toolRoles") instanceof Map<?, ?> map) || map.isEmpty()) return Set.of();
            if (!map.containsKey(toolName)) return defaults;
            if (!(map.get(toolName) instanceof Iterable<?> values)) return Set.of();
            Set<String> result = new LinkedHashSet<>();
            for (Object role : values) {
                if (!(role instanceof String name) || name.isBlank()) return Set.of();
                result.add(name);
            }
            return Set.copyOf(result);
        } catch (RuntimeException ignored) {
            // A broken optional override must not widen access.
            return Set.of();
        }
    }
}
