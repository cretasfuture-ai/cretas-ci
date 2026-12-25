package com.cretas.aims.controller;

import com.cretas.aims.dto.common.PageRequest;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.exception.GlobalExceptionHandler;
import com.cretas.aims.repository.QualityInspectionRepository;
import com.cretas.aims.service.AIEnterpriseService;
import com.cretas.aims.service.MobileService;
import com.cretas.aims.service.ProcessingService;
import com.cretas.aims.service.ProcessingStageRecordService;
import com.cretas.aims.service.QualityDispositionRuleService;
import com.cretas.aims.service.SpecialApprovalService;
import com.cretas.aims.service.wip.WipInventoryService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * B389: GET /processing/quality/inspections?inspectionStage=... must forward
 * the stage filter to ProcessingService.searchInspections scoped by factoryId.
 */
class ProcessingControllerInspectionStageContractTest {

    private ProcessingService processingService;
    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        processingService = mock(ProcessingService.class);
        ProcessingController controller = new ProcessingController(
                processingService,
                mock(MobileService.class),
                mock(AIEnterpriseService.class),
                mock(ProcessingStageRecordService.class),
                mock(QualityDispositionRuleService.class),
                mock(SpecialApprovalService.class),
                mock(QualityInspectionRepository.class),
                mock(WipInventoryService.class));
        mvc = MockMvcBuilders.standaloneSetup(controller)
                .setControllerAdvice(new GlobalExceptionHandler())
                .build();
    }

    @Test
    @DisplayName("inspectionStage=INCOMING forwards stage filter strictly scoped to factoryId")
    void inspectionStageQueryParamFiltersInspections() throws Exception {
        PageResponse<Map<String, Object>> filtered = PageResponse.of(
                List.of(Map.of("id", "QI-IN-1", "inspectionStage", "INCOMING")), 1, 20, 1L);
        when(processingService.searchInspections(
                eq("F006"), isNull(), isNull(), isNull(), isNull(), isNull(), isNull(),
                eq("INCOMING"), eq(false), any(PageRequest.class)))
                .thenReturn(filtered);

        mvc.perform(get("/api/mobile/F006/processing/quality/inspections")
                        .param("inspectionStage", "INCOMING"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.content.length()").value(1))
                .andExpect(jsonPath("$.data.content[0].inspectionStage").value("INCOMING"));

        verify(processingService).searchInspections(
                eq("F006"), isNull(), isNull(), isNull(), isNull(), isNull(), isNull(),
                eq("INCOMING"), eq(false), any(PageRequest.class));
    }

    @Test
    @DisplayName("inspectionStage with includeStageCounts=true forwards both")
    void inspectionStageWithStageCountsForwardsBoth() throws Exception {
        PageResponse<Map<String, Object>> filtered = PageResponse.of(
                List.of(Map.of("id", "QI-OUT-1", "inspectionStage", "OUTBOUND")), 1, 20, 1L);
        when(processingService.searchInspections(
                eq("F006"), isNull(), isNull(), isNull(), isNull(), isNull(), isNull(),
                eq("OUTBOUND"), eq(true), any(PageRequest.class)))
                .thenReturn(filtered);

        mvc.perform(get("/api/mobile/F006/processing/quality/inspections")
                        .param("inspectionStage", "OUTBOUND")
                        .param("includeStageCounts", "true"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].id").value("QI-OUT-1"));

        verify(processingService).searchInspections(
                eq("F006"), isNull(), isNull(), isNull(), isNull(), isNull(), isNull(),
                eq("OUTBOUND"), eq(true), any(PageRequest.class));
    }

    @Test
    @DisplayName("Omitting or blank inspectionStage preserves existing unfiltered behavior")
    void omittedOrBlankInspectionStagePreservesDefaultPath() throws Exception {
        PageResponse<Map<String, Object>> all = PageResponse.of(
                List.of(Map.of("id", "QI-1"), Map.of("id", "QI-2")), 1, 20, 2L);
        when(processingService.searchInspections(
                eq("F006"), isNull(), isNull(), isNull(), isNull(), isNull(), isNull(),
                any(PageRequest.class)))
                .thenReturn(all);

        mvc.perform(get("/api/mobile/F006/processing/quality/inspections"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content.length()").value(2));

        mvc.perform(get("/api/mobile/F006/processing/quality/inspections")
                        .param("inspectionStage", "   "))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content.length()").value(2));
    }
}
