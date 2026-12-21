package com.cretas.aims.ai.tool.impl.foodsafety;

import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.dto.traceability.TraceabilityDTO;
import com.cretas.aims.repository.ShipmentRecordRepository;
import com.cretas.aims.security.BusinessRowScope;
import com.cretas.aims.service.TraceabilityService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class BatchFullTraceOutcomeContractTest {
    private static final String FACTORY = "QA75";
    private static final String BATCH = "LOT-20261221-075";
    private final BatchFullTraceTool tool = new BatchFullTraceTool();
    private final TraceabilityService trace = mock(TraceabilityService.class);
    private final ShipmentRecordRepository shipments = mock(ShipmentRecordRepository.class);

    @BeforeEach
    void prepare() {
        ReflectionTestUtils.setField(tool, "businessRowScope", mock(BusinessRowScope.class));
        ReflectionTestUtils.setField(tool, "traceabilityService", trace);
        ReflectionTestUtils.setField(tool, "shipmentRecordRepository", shipments);
        ReflectionTestUtils.setField(tool, "objectMapper", new ObjectMapper());
    }

    private Map<String, Object> query() throws Exception {
        return tool.doExecute(FACTORY, Map.of("batchNumber", BATCH), Map.of("userId", 1L));
    }

    @Test
    void missingBatchHasNoImpactCounts() throws Exception {
        var result = query();
        verify(trace).getFullTrace(FACTORY, BATCH);
        verifyNoInteractions(shipments);
        assertTrue(result.get("message").toString().contains("未查到匹配"));
        assertFalse(result.toString().contains("出货 0"));
        assertEquals(Map.of("batchNumber", BATCH, "traceStatus", "NOT_FOUND"), result.get("data"));
    }

    private com.fasterxml.jackson.databind.JsonNode execute() throws Exception {
        var mapper = new ObjectMapper();
        String args = mapper.writeValueAsString(Map.of("batchNumber", BATCH));
        return mapper.readTree(tool.execute(ToolCall.of("trace", "batch_full_trace", args),
                Map.of("factoryId", FACTORY, "userId", 1L)));
    }

    @Test
    void preservesPermissionDenial() throws Exception {
        when(trace.getFullTrace(FACTORY, BATCH)).thenThrow(new BusinessException(403, "无权访问"));
        assertEquals(403, execute().path("errorCode").asInt());
        verifyNoInteractions(shipments);
    }

    @Test
    void queryFailureIsNotAZeroOrAMiss() throws Exception {
        when(trace.getFullTrace(FACTORY, BATCH)).thenThrow(new IllegalStateException("private-detail"));
        var result = execute();
        verifyNoInteractions(shipments);
        assertFalse(result.path("success").asBoolean(true));
        assertEquals(503, result.path("errorCode").asInt());
        assertTrue(result.toString().contains("查询失败"));
        for (String text : List.of("private-detail", "NOT_FOUND", "出货 0", "affectedShipmentCount", "affectedCustomerCount")) {
            assertFalse(result.toString().contains(text));
        }
    }

    @Test
    void confirmedBatchMayHaveZeroShipments() throws Exception {
        when(trace.getFullTrace(FACTORY, BATCH)).thenReturn(new TraceabilityDTO.FullTraceResponse());
        when(shipments.findByFactoryIdAndBatchNumber(FACTORY, BATCH)).thenReturn(List.of());
        var result = query();
        assertTrue(result.get("message").toString().contains("出货 0 笔"));
        var data = (Map<?, ?>) result.get("data");
        assertEquals(0, data.get("affectedShipmentCount"));
        assertEquals(0, data.get("affectedCustomerCount"));
    }
}
