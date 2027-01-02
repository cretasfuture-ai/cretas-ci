package com.cretas.aims.ai.tool.impl.scale;

import com.cretas.aims.dto.scale.ScaleBrandModelDTO;
import com.cretas.aims.entity.scale.ScaleProtocolConfig;
import com.cretas.aims.repository.ScaleProtocolConfigRepository;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.util.*;

/** Project legacy scale references for the caller without modifying stored device or shared brand data. */
record ScaleProtocolVisibility(String factoryId, ScaleProtocolConfigRepository protocols, ObjectMapper mapper) {
    static final List<String> TRANSPORTS = List.of("MODBUS_RTU", "MODBUS_TCP", "SERIAL_ASCII", "TCP_SOCKET", "MQTT");

    private boolean visible(ScaleProtocolConfig protocol) {
        return protocol.getFactoryId() == null || protocol.getFactoryId().equals(factoryId);
    }

    Optional<ScaleProtocolConfig> lookup(String id) {
        return Optional.ofNullable(id).flatMap(protocols::findById).filter(this::visible);
    }

    Map<String, Object> connection(Map<String, Object> stored) {
        var result = new LinkedHashMap<>(stored);
        // Manual registration stores either a transport type or the explicit protocol ID here.
        for (String key : List.of("protocol", "protocolId", "scaleProtocolId")) {
            Object value = result.get(key);
            if (value instanceof String id && ("protocol".equals(key) && TRANSPORTS.contains(id)
                    || lookup(id).isPresent())) {
                continue;
            }
            result.remove(key);
        }
        return result;
    }

    String connectionJson(String json) {
        if (json == null) return null;
        try {
            Map<String, Object> stored = mapper.readValue(json, new TypeReference<>() {});
            return stored == null ? null : mapper.writeValueAsString(connection(stored));
        } catch (JsonProcessingException invalid) {
            return null; // Never echo unverified legacy JSON.
        }
    }

    ScaleBrandModelDTO brand(ScaleBrandModelDTO dto) {
        if (lookup(dto.getDefaultProtocolId()).isEmpty()) dto.setDefaultProtocolId(null);
        if (dto.getSupportedProtocolIds() != null) {
            try {
                var ids = mapper.readTree(dto.getSupportedProtocolIds());
                if (!ids.isArray()) {
                    dto.setSupportedProtocolIds(null);
                    return dto;
                }
                List<String> requested = new ArrayList<>();
                ids.forEach(id -> { if (id.isTextual()) requested.add(id.textValue()); });
                Set<String> allowed = new HashSet<>();
                protocols.findAllById(requested).stream().filter(this::visible)
                        .map(ScaleProtocolConfig::getId).forEach(allowed::add);
                requested.retainAll(allowed);
                dto.setSupportedProtocolIds(mapper.writeValueAsString(requested));
            } catch (JsonProcessingException invalid) {
                dto.setSupportedProtocolIds(null);
            }
        }
        return dto;
    }
}
