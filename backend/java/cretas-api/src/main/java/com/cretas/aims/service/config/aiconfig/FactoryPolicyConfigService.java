package com.cretas.aims.service.config.aiconfig;

import com.cretas.aims.dto.finance.report.ShippedRevenueBasis;
import com.cretas.aims.entity.FactorySettings;
import com.cretas.aims.entity.canvas.FactoryThreshold;
import com.cretas.aims.entity.datacenter.OperationLog;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.FactorySettingsRepository;
import com.cretas.aims.repository.canvas.FactoryThresholdRepository;
import com.cretas.aims.repository.datacenter.OperationLogRepository;
import com.cretas.aims.service.PreviewTokenService;
import com.cretas.aims.service.canvas.FactoryThresholdValueWriter;
import com.cretas.aims.service.canvas.ThresholdKeyCatalog;
import com.cretas.aims.service.canvas.ThresholdKeys;
import com.cretas.aims.service.finance.ShippedRevenueBasisSettings;
import com.cretas.aims.ai.tool.gateway.ToolExecutionMode;
import org.springframework.jdbc.core.JdbcTemplate;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.time.Instant;
import java.time.ZoneId;

/** Shared, confirmation-bound writes for the two remaining AI-config cards. */
@Service
@RequiredArgsConstructor
public class FactoryPolicyConfigService {
    public static final String REVENUE = "shipped-revenue-basis";
    public static final String TIME_LIMIT = "time-limit-block";
    public static final String ASK_POLICY = "ask-policy";
    private static final String ENTITY = "FACTORY_POLICY_CONFIG";
    private static final String TOOL = "factory_policy_config_update";
    private static final String VERSION = "1.0.0";
    private final FactorySettingsRepository settings;
    private final FactoryThresholdRepository thresholds;
    private final FactoryThresholdValueWriter thresholdWriter;
    private final com.cretas.aims.service.canvas.ThresholdResolverService resolver;
    private final OperationLogRepository logs;
    private final PreviewTokenService tokens;
    private final JdbcTemplate jdbc;

    public Preview preview(String factoryId, String contract, String value, String utterance, long userId) {
        validate(contract, value);
        Map<String, Object> current = read(factoryId, contract);
        Map<String, Object> target = Map.of(key(contract), value);
        if (value.equals(current.get(key(contract)))) throw new BusinessException(409, "当前设置已是目标值，无需变更").withHint("请返回设置页核对当前值，无需重复确认");
        validate(contract, String.valueOf(current.get(key(contract))));
        if (!REVENUE.equals(contract)) thresholdWriter.validate(factoryId, key(contract), value);
        UUID operationId = UUID.randomUUID();
        var token = tokens.createBoundToken(new PreviewTokenService.BoundTokenRequest(factoryId, userId, null,
                "AI_FACTORY_POLICY_CONFIG", contract, TOOL, VERSION, ToolExecutionMode.EXECUTE, ENTITY,
                operationId.toString(), "UPDATE", withCurrent(Map.of("contract", contract, "value", value,
                "operationId", operationId.toString()), current), current, target, 300));
        return new Preview(operationId, token.getToken(), current, target, message(contract, value), token.getExpiresAt().atZone(ZoneId.systemDefault()).toInstant());
    }

    public Preview previewUndo(String factoryId, String contract, UUID operationId, long userId, String utterance) {
        if (operationId == null) throw new BusinessException(400, "操作编号不能为空");
        var original = findLog(factoryId, contract, operationId.toString(), userId)
                .orElseThrow(() -> new BusinessException(404, "未找到可撤销的本厂配置操作"));
        if (original.getNewValue().containsKey("undoOf")) throw new BusinessException(409, "撤销操作不能再次撤销").withHint("请在配置助手中查看最新回执，或重新预览目标值");
        Map<String, Object> current = read(factoryId, contract);
        Map<String, Object> applied = original.getNewValue();
        if (!current.equals(appliedWithoutUndo(applied))) throw new BusinessException(409, "配置已变化，请重新预览撤销").withHint("请在配置助手中查看最新回执，或重新预览目标值");
        checkLatest(factoryId, contract, operationId.toString());
        String old = String.valueOf(original.getOldValue().get(key(contract)));
        validate(contract, old);
        UUID undoId = UUID.randomUUID();
        Map<String, Object> params = Map.of("contract", contract, "value", old, "operationId", undoId.toString(),
                "undoOf", operationId.toString(), "inherit", Boolean.TRUE.equals(original.getOldValue().get("inherited")));
        var token = tokens.createBoundToken(new PreviewTokenService.BoundTokenRequest(factoryId, userId, null,
                "AI_FACTORY_POLICY_CONFIG", contract, TOOL, VERSION, ToolExecutionMode.EXECUTE, ENTITY,
                undoId.toString(), "UNDO", withCurrent(params, current), current, Map.of(key(contract), old), 300));
        return new Preview(undoId, token.getToken(), current, Map.of(key(contract), old), "确认后恢复操作前值。" + message(contract, old), token.getExpiresAt().atZone(ZoneId.systemDefault()).toInstant());
    }

    private PreviewTokenService.BoundTokenExecution bound(String factoryId, String contract, String token, long userId) {
        var snapshot = tokens.readBoundSnapshot(token, factoryId, userId)
                .filter(s -> ENTITY.equals(s.entityType()) && "AI_FACTORY_POLICY_CONFIG".equals(s.intentCode()))
                .orElseThrow(FactoryPolicyConfigService::invalid);
        return tokens.readBoundExecution(token, factoryId, userId)
                .filter(t -> TOOL.equals(t.toolName()) && VERSION.equals(t.descriptorVersion())
                        && ToolExecutionMode.EXECUTE == t.executionMode() && factoryId.equals(t.tenantId())
                        && factoryId.equals(t.factoryId()) && Long.valueOf(userId).equals(t.userId())
                        && contract.equals(t.parameters().get("contract"))
                        && snapshot.entityId() != null && snapshot.entityId().equals(t.parameters().get("operationId")))
                .orElseThrow(FactoryPolicyConfigService::invalid);
    }

    private static BusinessException invalid() {
        return new BusinessException(409, "确认凭证不匹配或已失效，请重新预览").withHint("请刷新配置助手，核对当前值后重新预览");
    }

    @Transactional
    public Readback confirm(String factoryId, String contract, String token, long userId) {
        var execution = bound(factoryId, contract, token, userId);
        Map<String, Object> data = execution.parameters();
        var claim = tokens.claimTokenForSubject(token, factoryId, userId, execution.commandDigest(), ENTITY,
                execution.parameters().get("operationId").toString());
        if (!claim.isSuccess()) throw new BusinessException(409, "确认凭证已使用或已失效，请重新预览").withHint("请刷新配置助手，核对当前值后重新预览");
        // Serialize across application instances until the write, receipt and claim commit together.
        jdbc.queryForObject("select id from factories where id=? for update", String.class, factoryId);
        var before = read(factoryId, contract);
        if (!before.equals(data.get("currentValues"))) {
            throw new BusinessException(409, "配置已变化，请重新预览").withHint("请刷新配置助手，核对当前值后重新预览");
        }
        if (data.containsKey("undoOf")) {
            checkLatest(factoryId, contract, data.get("undoOf").toString());
        }
        String value = String.valueOf(data.get("value"));
        validate(contract, value);
        if (data.containsKey("undoOf") && Boolean.TRUE.equals(data.get("inherit"))) {
            if (REVENUE.equals(contract)) {
                var row = settings.findByFactoryId(factoryId).orElseThrow(FactoryPolicyConfigService::invalid);
                ShippedRevenueBasisSettings.restoreInheritedBasis(row);
                settings.saveAndFlush(row);
            } else {
                var row = thresholds.findByFactoryIdAndThresholdKey(factoryId, key(contract))
                        .orElseThrow(FactoryPolicyConfigService::invalid);
                thresholds.delete(row);
                thresholds.flush();
                resolver.invalidate(factoryId, key(contract));
            }
        } else {
            apply(factoryId, contract, value);
        }
        var after = read(factoryId, contract);
        if (!value.equals(after.get(key(contract)))) throw new BusinessException(409, "配置读回不一致").withHint("请刷新配置助手，核对当前值后重新预览");
        String operationId = String.valueOf(data.get("operationId"));
        Map<String, Object> auditedAfter = new LinkedHashMap<>(after);
        if (data.containsKey("undoOf")) auditedAfter.put("undoOf", data.get("undoOf"));
        logs.saveAndFlush(OperationLog.builder().factoryId(factoryId).userId(userId).module("FACTORY_CONFIG")
                .action("AI_POLICY_CONFIG_CHANGE").entityType(ENTITY).entityId(operationId)
                .oldValue(before).newValue(auditedAfter).diff(List.of(Map.of("field", key(contract), "from", before.get(key(contract)), "to", after.get(key(contract)))))
                .summary("AI 配置助手变更").build());
        if (!tokens.resolveClaim(token, claim.getClaimId(), true, "配置已写入")) throw invalid();
        return new Readback(operationId, Map.of(key(contract), value), (String) data.get("undoOf"));
    }

    private void checkLatest(String factoryId, String contract, String original) {
        var latest = jdbc.queryForList("select entity_id from operation_logs where factory_id=? and entity_type=? "
                + "and action='AI_POLICY_CONFIG_CHANGE' and deleted_at is null and jsonb_exists(new_value, ?) "
                + "order by id desc limit 1", String.class, factoryId, ENTITY, key(contract));
        if (!List.of(original).equals(latest)) throw new BusinessException(409, "只能撤销最近一次配置操作").withHint("请在配置助手中查看最新回执，或重新预览目标值");
    }

    public boolean cancel(String factoryId, String contract, String token, long userId) {
        bound(factoryId, contract, token, userId);
        return tokens.cancelToken(token, factoryId, userId, "factory-policy-cancelled");
    }

    private Map<String, Object> read(String factoryId, String contract) {
        return switch (contract) {
            case REVENUE -> settings.findByFactoryId(factoryId)
                    .map(s -> Map.<String,Object>of(key(contract), ShippedRevenueBasisSettings.read(factoryId, s.getProductionSettings()).name(),
                            "inherited", ShippedRevenueBasisSettings.inheritsBasis(s.getProductionSettings()),
                            "revision", String.valueOf(s.getVersion())))
                    .orElseThrow(() -> new BusinessException(409, "请先初始化本厂生产设置").withHint("请联系厂长先完成本厂生产设置"));
            case TIME_LIMIT, ASK_POLICY -> {
                var local = thresholds.findByFactoryIdAndThresholdKey(factoryId, key(contract));
                if (local.isPresent() && !Boolean.TRUE.equals(local.get().getEnabled())) {
                    throw new BusinessException(409, "工厂阈值已停用").withHint("请先在阈值中心核对该项开关");
                }
                var effective = local.or(() -> thresholds.findByFactoryIdAndThresholdKey("*", key(contract))
                        .filter(t -> Boolean.TRUE.equals(t.getEnabled())));
                yield Map.of(key(contract), effective.map(FactoryThreshold::getThresholdValue).orElse(defaultValue(contract)),
                        "inherited", local.isEmpty(), "revision", effective.map(t -> t.getId() + "/" + t.getVersion()).orElse("default"));
            }
            default -> throw unknown();
        };
    }

    private void apply(String factoryId, String contract, String value) {
        switch (contract) {
            case REVENUE -> {
                FactorySettings row = settings.findByFactoryId(factoryId).orElseThrow(() -> new BusinessException(409, "请先初始化本厂生产设置").withHint("请联系厂长先完成本厂生产设置"));
                ShippedRevenueBasisSettings.write(row, ShippedRevenueBasis.valueOf(value));
                settings.saveAndFlush(row);
            }
            case TIME_LIMIT, ASK_POLICY -> thresholdWriter.upsert(factoryId, key(contract), value);
            default -> throw unknown();
        }
    }

    private static void validate(String contract, String value) {
        if (contract == null || value == null) throw new BusinessException(400, "配置项和目标值不能为空");
        if (REVENUE.equals(contract)) {
            ShippedRevenueBasisSettings.validate(value);
        } else if (TIME_LIMIT.equals(contract)) {
            if (!"0".equals(value) && !"1".equals(value)) throw new BusinessException(400, "工序时限拦截只能选择开启或关闭");
        } else if (ASK_POLICY.equals(contract)) {
            if (!"CONSERVATIVE".equals(value) && !"AGGRESSIVE".equals(value)) throw new BusinessException(400, "AI 先问程度只能选择 CONSERVATIVE 或 AGGRESSIVE");
        } else throw unknown();
    }

    private static String key(String contract) {
        return switch (contract) {
            case REVENUE -> ShippedRevenueBasisSettings.KEY;
            case TIME_LIMIT -> ThresholdKeys.PRODUCTION_TIME_LIMIT_BLOCK_ON_EXCEED;
            case ASK_POLICY -> ThresholdKeys.AI_INTENT_ASK_POLICY;
            default -> throw unknown();
        };
    }
    private static String defaultValue(String contract) { return TIME_LIMIT.equals(contract) ? "0" : "AGGRESSIVE"; }
    private static String message(String contract, String value) {
        return switch (contract) {
            case REVENUE -> "本厂发货收入按" + ("NET".equals(value) ? "扣除折扣和已完成退货的净额" : "折扣前且未扣退货的总额")
                    + "显示。重新查询历史报表也会应用，不改原始单据。";
            case TIME_LIMIT -> "1".equals(value) ? "本厂工序超时后将拦截后续操作。" : "本厂工序超时后不再按时限拦截。";
            case ASK_POLICY -> "本厂 AI 遇到不确定的问题时会" + ("AGGRESSIVE".equals(value) ? "减少追问。" : "优先追问。");
            default -> throw unknown();
        };
    }
    private java.util.Optional<OperationLog> findLog(String factoryId, String contract, String operationId, long userId) {
        return logs.findOne(org.springframework.data.domain.Example.of(OperationLog.builder().factoryId(factoryId).userId(userId)
                .module("FACTORY_CONFIG").action("AI_POLICY_CONFIG_CHANGE").entityType(ENTITY).entityId(operationId).build()));
    }
    private static Map<String, Object> appliedWithoutUndo(Map<String, Object> values) {
        Map<String, Object> copy = new LinkedHashMap<>(values); copy.remove("undoOf"); return copy;
    }
    private static Map<String, Object> withCurrent(Map<String, Object> params, Map<String, Object> current) {
        Map<String, Object> copy = new LinkedHashMap<>(params); copy.put("currentValues", current); return copy;
    }
    private static BusinessException unknown() { return new BusinessException(404, "未找到此工厂配置合同"); }
    public record Preview(UUID operationId, String confirmationToken, Map<String, Object> current, Map<String, Object> target, String message, Instant expiresAt) {}
    public record Readback(String operationId, Map<String, Object> current, String undoOf) {}
}
