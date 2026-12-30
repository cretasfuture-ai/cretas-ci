package com.cretas.aims.ai.tool.impl.report;

import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.service.PermissionService;
import com.cretas.aims.service.MaterialBatchService;
import com.cretas.aims.dto.material.MaterialStockSummaryDTO;
import java.util.List;
import java.util.Optional;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/** Additional checks for data borrowed from another report endpoint. */
@Component
@RequiredArgsConstructor
public class ReportSupplementAccess {
    private final UserRepository users;
    private final PermissionService permissions;
    private final MaterialBatchService batches;

    public Optional<List<MaterialStockSummaryDTO>> visibleStock(String factoryId, Long id) {
        // A finance report grant alone never grants the stock-summary data.
        if (!allowed(factoryId, id, "warehouse:read_write", "warehouse:read", "inventory:read_write", "inventory:read")) {
            return Optional.empty();
        }
        return Optional.of(batches.listStockSummary(factoryId));
    }

    boolean orders(String factoryId, Long id) {
        return allowed(factoryId, id, "sales:read_write", "sales:read", "finance:read");
    }

    private boolean allowed(String factoryId, Long id, String... codes) {
        return id != null && factoryId != null && !factoryId.isBlank()
                && users.findByIdAndFactoryId(id, factoryId)
                .filter(user -> Boolean.TRUE.equals(user.getIsActive()))
                .map(user -> permissions.hasAnyPermission(user, codes)).orElse(false);
    }
}
