package com.cretas.aims.ai.tool.impl.scale;

import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.entity.FactoryEquipment;
import com.cretas.aims.entity.enums.DeviceCategory;
import com.cretas.aims.entity.scale.ScaleBrandModel;
import com.cretas.aims.entity.scale.ScaleProtocolConfig;
import com.cretas.aims.repository.EquipmentRepository;
import com.cretas.aims.repository.ScaleBrandModelRepository;
import com.cretas.aims.repository.ScaleProtocolConfigRepository;
import com.cretas.aims.service.scheduling.SchedulingResourceWriteLock;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class ScaleDeviceProtocolVisibilityContractTest {
    private final ObjectMapper mapper = new ObjectMapper();
    private final EquipmentRepository equipment = mock(EquipmentRepository.class);
    private final ScaleProtocolConfigRepository protocols = mock(ScaleProtocolConfigRepository.class);
    private final ScaleBrandModelRepository brands = mock(ScaleBrandModelRepository.class);
    private final FactoryEquipment device = new FactoryEquipment();
    private final ScaleDeviceDetailTool detail = new ScaleDeviceDetailTool();

    @BeforeEach
    void setUp() {
        device.setFactoryId("A");
        device.setId(1L);
        device.setDeviceCategory(DeviceCategory.IOT_SCALE);
        when(equipment.findByIdAndFactoryId(1L, "A")).thenReturn(Optional.of(device));
        protocol("private-B", "B");
        protocol("own-A", "A");
        protocol("global", null);
        wire(detail);
        ReflectionTestUtils.setField(detail, "brandModelRepository", brands);
    }

    private void wire(Object tool) {
        ReflectionTestUtils.setField(tool, "equipmentRepository", equipment);
        ReflectionTestUtils.setField(tool, "protocolRepository", protocols);
        ReflectionTestUtils.setField(tool, "objectMapper", mapper);
    }

    private void protocol(String id, String factory) {
        var protocol = new ScaleProtocolConfig();
        protocol.setId(id);
        protocol.setFactoryId(factory);
        when(protocols.findById(id)).thenReturn(Optional.of(protocol));
    }

    private Map<?, ?> read() throws Exception {
        return (Map<?, ?>) detail.doExecute("A", Map.of("deviceId", 1L), Map.of()).get("data");
    }

    @ParameterizedTest
    @ValueSource(strings = {"private-B", "missing"})
    void staleBindingIsHiddenInEveryDetailField(String id) throws Exception {
        device.setScaleProtocolId(id);
        device.setScaleConnectionParams(mapper.writeValueAsString(Map.of("protocol", id, "port", 9000)));
        var data = read();
        assertThat(data.get("scaleProtocolId")).isNull();
        assertThat(data.get("protocol")).isNull();
        assertThat(mapper.writeValueAsString(data)).doesNotContain(id);
        assertThat(mapper.readTree((String) data.get("connectionParams")).path("port").asInt()).isEqualTo(9000);
    }

    @ParameterizedTest
    @ValueSource(strings = {"own-A", "global"})
    void allowedProtocolRemainsVisibleEvenWithStaleBrandReferences(String id) throws Exception {
        device.setScaleProtocolId(id);
        device.setScaleConnectionParams("{\"protocol\":\"MODBUS_TCP\",\"protocolId\":\"private-B\"}");
        device.setScaleBrandModelId("brand");
        var brand = new ScaleBrandModel();
        brand.setDefaultProtocolId("private-B");
        brand.setSupportedProtocolIds("[\"private-B\",\"global\",\"own-A\"]");
        when(brands.findById("brand")).thenReturn(Optional.of(brand));
        var ids = List.of("private-B", "global", "own-A");
        var configs = ids.stream().map(key -> protocols.findById(key).orElseThrow()).toList();
        when(protocols.findAllById(ids)).thenReturn(configs);
        var data = read();
        assertThat(data.get("scaleProtocolId")).isEqualTo(id);
        assertThat(data.get("protocol")).isNotNull();
        assertThat(mapper.writeValueAsString(data)).doesNotContain("private-B").contains("MODBUS_TCP");
        assertThat(mapper.valueToTree(data).at("/brandModel/supportedProtocolIds").asText())
                .isEqualTo("[\"global\",\"own-A\"]");
    }

    @Test
    void toolEntryDoesNotEchoMalformedConnectionDataOrAnUnboundPrivateId() throws Exception {
        device.setScaleConnectionParams("invalid-private-B");
        var call = ToolCall.of("read", detail.getToolName(), "{\"deviceId\":1}");
        var response = detail.execute(call, Map.of("factoryId", "A", "userId", 7L));
        assertThat(mapper.readTree(response).path("success").asBoolean()).isTrue();
        assertThat(response).contains("equipmentCode").doesNotContain("private-B");
    }

    @Test
    void replacingLegacyBindingDoesNotEchoOldPrivateId() throws Exception {
        var update = new ScaleUpdateDeviceTool();
        wire(update);
        ReflectionTestUtils.setField(update, "resourceWriteLock", mock(SchedulingResourceWriteLock.class));
        device.setScaleProtocolId("private-B");
        device.setScaleConnectionParams("{\"protocol\":\"private-B\"}");
        var result = update.doExecute("A", Map.of("deviceId", 1L, "protocolId", "own-A", "port", 9001), Map.of());
        assertThat(mapper.writeValueAsString(result)).contains("own-A", "9001").doesNotContain("private-B");
        verify(equipment).save(device);
        assertThat(device.getScaleProtocolId()).isEqualTo("own-A");
    }
}
