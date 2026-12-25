package com.cretas.aims.service.production;

import com.cretas.aims.controller.ProductionPlanController;
import com.cretas.aims.controller.ProductionWarehouseReceiptMobileController;
import com.cretas.aims.dto.common.ApiResponse;
import com.cretas.aims.dto.common.PageResponse;
import com.cretas.aims.dto.production.CreateProductionPlanRequest;
import com.cretas.aims.dto.production.ProductionPlanDTO;
import com.cretas.aims.dto.production.ProductionWarehouseReceiptMobileDTO;
import com.cretas.aims.entity.ProductType;
import com.cretas.aims.entity.ProductionBatch;
import com.cretas.aims.entity.ProductionPlan;
import com.cretas.aims.entity.ProductionSettlement;
import com.cretas.aims.entity.ProductionSettlementOutputLine;
import com.cretas.aims.entity.enums.PlanSourceType;
import com.cretas.aims.entity.enums.ProductionBatchStatus;
import com.cretas.aims.entity.enums.ProductionPlanStatus;
import com.cretas.aims.entity.factory.FactoryWarehouse;
import com.cretas.aims.entity.factory.FactoryWarehouseDefault;
import com.cretas.aims.entity.factory.WarehouseCodes;
import com.cretas.aims.entity.factory.WarehouseDefaultPurpose;
import com.cretas.aims.entity.inventory.FinishedGoodsBatch;
import com.cretas.aims.entity.rd.ProductSample;
import com.cretas.aims.event.BatchCompletedEvent;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.mapper.ProductionPlanMapper;
import com.cretas.aims.repository.ProductTypeRepository;
import com.cretas.aims.repository.ProductionBatchRepository;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.repository.ProductionSettlementOutputLineRepository;
import com.cretas.aims.repository.ProductionSettlementRepository;
import com.cretas.aims.repository.RawMaterialTypeRepository;
import com.cretas.aims.repository.factory.FactoryWarehouseDefaultRepository;
import com.cretas.aims.repository.factory.FactoryWarehouseRepository;
import com.cretas.aims.repository.inventory.FinishedGoodsBatchRepository;
import com.cretas.aims.repository.inventory.SalesOrderItemRepository;
import com.cretas.aims.repository.inventory.SalesOrderRepository;
import com.cretas.aims.repository.product.ProductPackagingSpecRepository;
import com.cretas.aims.repository.rd.ProductSampleRepository;
import com.cretas.aims.service.ProductionPlanService;
import com.cretas.aims.service.factory.WarehouseResolver;
import com.cretas.aims.service.impl.ProductionPlanServiceImpl;
import com.cretas.aims.service.orchestration.SupplyChainOrchestrator;
import com.cretas.aims.service.restock.RestockBoardService;
import com.cretas.aims.service.sales.impl.SalesDeliveryBatchAllocationServiceImpl;
import com.cretas.aims.service.workprocess.WorkProcessTaskService;
import com.cretas.aims.service.yield.impl.InterimSettleServiceImpl;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionStatus;
import org.springframework.transaction.support.SimpleTransactionStatus;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * Contract tests for Trial Production from Production Plan:
 * - no-SO trial creation with optional sample
 * - unchanged normal-plan sales-order rules
 * - tenant-isolated sample validation & search
 * - batch inheritance of isTrial / trialSampleId
 * - trial receipt routing to RD_DEFAULT / WH-RD
 * - loud failure when RD warehouse is missing (zero stock written)
 * - custom RD_DEFAULT exclusion from saleable & restock availability (including kg/盒/box & packaging spec)
 */
class ProductionPlanTrialFlowContractTest {

    private static final String FACTORY_ID = "F_TRIAL";
    private static final String OTHER_FACTORY_ID = "F_OTHER";

    @Test
    void mapperPreservesTrialOnCreateAndClearsSampleWhenUncheckedOnUpdate() {
        ProductionPlanMapper mapper = new ProductionPlanMapper();
        CreateProductionPlanRequest createReq = new CreateProductionPlanRequest();
        createReq.setProductTypeId("PT-1");
        createReq.setPlannedQuantity(new BigDecimal("10"));
        createReq.setPlannedUnit("盒");
        createReq.setPlannedDate(LocalDate.now());
        createReq.setSourceType(PlanSourceType.MANUAL);
        createReq.setIsTrial(true);
        createReq.setTrialSampleId(" SMP-1 ");

        ProductionPlan plan = mapper.toEntity(createReq, FACTORY_ID, 7L);
        assertThat(plan.getIsTrial()).isTrue();
        assertThat(plan.getTrialSampleId()).isEqualTo("SMP-1");

        // Omitting trial fields on PUT keeps existing values untouched.
        CreateProductionPlanRequest unrelatedUpdate = new CreateProductionPlanRequest();
        unrelatedUpdate.setNotes("edited note");
        mapper.updateEntity(plan, unrelatedUpdate, false, false);
        assertThat(plan.getIsTrial()).isTrue();
        assertThat(plan.getTrialSampleId()).isEqualTo("SMP-1");

        // Explicit isTrial=false clears trialSampleId immediately.
        CreateProductionPlanRequest clearTrial = new CreateProductionPlanRequest();
        clearTrial.setIsTrial(false);
        clearTrial.setTrialSampleId("SHOULD-BE-CLEARED");
        mapper.updateEntity(plan, clearTrial, false, false);
        assertThat(plan.getIsTrial()).isFalse();
        assertThat(plan.getTrialSampleId()).isNull();
    }

    @Test
    void normalizeAndValidateTrialSupportsNoSoWithAndWithoutSampleAndRejectsCrossFactorySample() {
        ProductSampleRepository sampleRepo = mock(ProductSampleRepository.class);
        ProductionPlanServiceImpl service = newService(mock(ProductionPlanRepository.class),
                mock(ProductionBatchRepository.class), mock(WarehouseResolver.class), sampleRepo, null);

        ProductSample sample = new ProductSample();
        sample.setId("SMP-OK");
        sample.setFactoryId(FACTORY_ID);
        sample.setSampleCode("RD-2026-001");
        sample.setName("黑椒试制样");
        when(sampleRepo.findByIdAndFactoryIdAndDeletedAtIsNull("SMP-OK", FACTORY_ID))
                .thenReturn(Optional.of(sample));
        when(sampleRepo.findByIdAndFactoryIdAndDeletedAtIsNull("SMP-OTHER", FACTORY_ID))
                .thenReturn(Optional.empty());

        // Flow 1: trial + no SO + valid sample → CUSTOMER_ORDER normalized to MANUAL, no placeholder order
        CreateProductionPlanRequest withSample = new CreateProductionPlanRequest();
        withSample.setSourceType(PlanSourceType.CUSTOMER_ORDER);
        withSample.setIsTrial(true);
        withSample.setTrialSampleId(" SMP-OK ");
        ReflectionTestUtils.invokeMethod(service, "normalizeAndValidateTrialOnCreate", FACTORY_ID, withSample);
        assertThat(withSample.getSourceType()).isEqualTo(PlanSourceType.MANUAL);
        assertThat(withSample.getSourceOrderId()).isNull();
        assertThat(withSample.getTrialSampleId()).isEqualTo("SMP-OK");

        // Flow 2: trial + no SO + no sample → succeeds cleanly
        CreateProductionPlanRequest noSample = new CreateProductionPlanRequest();
        noSample.setSourceType(PlanSourceType.CUSTOMER_ORDER);
        noSample.setIsTrial(true);
        noSample.setTrialSampleId("  ");
        ReflectionTestUtils.invokeMethod(service, "normalizeAndValidateTrialOnCreate", FACTORY_ID, noSample);
        assertThat(noSample.getSourceType()).isEqualTo(PlanSourceType.MANUAL);
        assertThat(noSample.getTrialSampleId()).isNull();

        // Normal plan: CUSTOMER_ORDER stays CUSTOMER_ORDER (existing SO rules untouched) and forces trialSampleId=null
        CreateProductionPlanRequest normal = new CreateProductionPlanRequest();
        normal.setSourceType(PlanSourceType.CUSTOMER_ORDER);
        normal.setIsTrial(false);
        normal.setTrialSampleId("SMP-OK");
        ReflectionTestUtils.invokeMethod(service, "normalizeAndValidateTrialOnCreate", FACTORY_ID, normal);
        assertThat(normal.getSourceType()).isEqualTo(PlanSourceType.CUSTOMER_ORDER);
        assertThat(normal.getIsTrial()).isFalse();
        assertThat(normal.getTrialSampleId()).isNull();

        // Negative: cross-factory / missing / deleted sample rejected cleanly
        CreateProductionPlanRequest badSample = new CreateProductionPlanRequest();
        badSample.setSourceType(PlanSourceType.MANUAL);
        badSample.setIsTrial(true);
        badSample.setTrialSampleId("SMP-OTHER");
        assertThatThrownBy(() -> ReflectionTestUtils.invokeMethod(
                service, "normalizeAndValidateTrialOnCreate", FACTORY_ID, badSample))
                .isInstanceOf(BusinessException.class)
                .satisfies(ex -> assertThat(((BusinessException) ex).getErrorCode())
                        .isEqualTo("TRIAL_SAMPLE_NOT_FOUND"));
    }

    @Test
    void dtoEnrichmentExposesSampleCodeAndNameAndIsNullTolerant() {
        ProductSampleRepository sampleRepo = mock(ProductSampleRepository.class);
        ProductSample sample = new ProductSample();
        sample.setId("SMP-1");
        sample.setFactoryId(FACTORY_ID);
        sample.setSampleCode("SC-001");
        sample.setName("川味试样");
        when(sampleRepo.findByIdAndFactoryIdAndDeletedAtIsNull("SMP-1", FACTORY_ID))
                .thenReturn(Optional.of(sample));

        ProductionPlan plan = new ProductionPlan();
        plan.setFactoryId(FACTORY_ID);
        plan.setIsTrial(true);
        plan.setTrialSampleId("SMP-1");

        ProductionPlanServiceImpl service = newService(mock(ProductionPlanRepository.class),
                mock(ProductionBatchRepository.class), mock(WarehouseResolver.class), sampleRepo, null);
        ProductionPlanDTO dto = new ProductionPlanDTO();
        ReflectionTestUtils.invokeMethod(service, "enrichWithTrialSampleInfo", dto, plan);
        assertThat(dto.getIsTrial()).isTrue();
        assertThat(dto.getTrialSampleId()).isEqualTo("SMP-1");
        assertThat(dto.getTrialSampleCode()).isEqualTo("SC-001");
        assertThat(dto.getTrialSampleName()).isEqualTo("川味试样");

        // Null-tolerant when productSampleRepository is not injected in unit tests
        ReflectionTestUtils.setField(service, "productSampleRepository", null);
        ProductionPlanDTO dtoWithoutRepo = new ProductionPlanDTO();
        ReflectionTestUtils.invokeMethod(service, "enrichWithTrialSampleInfo", dtoWithoutRepo, plan);
        assertThat(dtoWithoutRepo.getIsTrial()).isTrue();
        assertThat(dtoWithoutRepo.getTrialSampleId()).isEqualTo("SMP-1");
        assertThat(dtoWithoutRepo.getTrialSampleCode()).isNull();
    }

    @Test
    void materializeBatchFromPlanCopiesTrialFlagsToProductionBatch() {
        ProductionPlanRepository planRepo = mock(ProductionPlanRepository.class);
        ProductionBatchRepository batchRepo = mock(ProductionBatchRepository.class);
        ProductTypeRepository productRepo = mock(ProductTypeRepository.class);
        WorkProcessTaskService taskService = mock(WorkProcessTaskService.class);

        ProductType pt = new ProductType();
        pt.setId("PT-1");
        pt.setFactoryId(FACTORY_ID);
        pt.setName("测试成品");
        pt.setUnit("盒");
        when(productRepo.findByIdAndFactoryId("PT-1", FACTORY_ID)).thenReturn(Optional.of(pt));
        when(batchRepo.existsByFactoryIdAndBatchNumber(eq(FACTORY_ID), anyString())).thenReturn(false);
        when(batchRepo.save(any(ProductionBatch.class))).thenAnswer(inv -> inv.getArgument(0));
        when(planRepo.save(any(ProductionPlan.class))).thenAnswer(inv -> inv.getArgument(0));
        when(taskService.spawnTasks(anyString(), any(), anyString(), any(), any(), any())).thenReturn(List.of());

        ProductionPlanServiceImpl service = newService(planRepo, batchRepo, mock(WarehouseResolver.class), null, null);
        ReflectionTestUtils.setField(service, "productTypeRepository", productRepo);
        ReflectionTestUtils.setField(service, "workProcessTaskService", taskService);

        ProductionPlan trialPlan = new ProductionPlan();
        trialPlan.setId("PLAN-TRIAL");
        trialPlan.setFactoryId(FACTORY_ID);
        trialPlan.setPlanNumber("PLAN-T-001");
        trialPlan.setProductTypeId("PT-1");
        trialPlan.setPlannedQuantity(new BigDecimal("5"));
        trialPlan.setPlannedUnit("盒");
        trialPlan.setSourceType(PlanSourceType.MANUAL);
        trialPlan.setSkipProcessReporting(true);
        trialPlan.setIsTrial(true);
        trialPlan.setTrialSampleId("SMP-9");
        trialPlan.setCreatedBy(1L);

        ProductionBatch batch = ReflectionTestUtils.invokeMethod(service, "materializeBatchForPlan", FACTORY_ID, trialPlan);
        assertThat(batch.getIsTrial()).isTrue();
        assertThat(batch.getTrialSampleId()).isEqualTo("SMP-9");

        // Control normal plan
        ProductionPlan normalPlan = new ProductionPlan();
        normalPlan.setId("PLAN-NORM");
        normalPlan.setFactoryId(FACTORY_ID);
        normalPlan.setPlanNumber("PLAN-N-001");
        normalPlan.setProductTypeId("PT-1");
        normalPlan.setPlannedQuantity(new BigDecimal("5"));
        normalPlan.setPlannedUnit("盒");
        normalPlan.setSourceType(PlanSourceType.MANUAL);
        normalPlan.setSkipProcessReporting(true);
        normalPlan.setIsTrial(false);
        normalPlan.setTrialSampleId("SHOULD-NOT-COPY");
        normalPlan.setCreatedBy(1L);

        ProductionBatch normalBatch = ReflectionTestUtils.invokeMethod(service, "materializeBatchForPlan", FACTORY_ID, normalPlan);
        assertThat(normalBatch.getIsTrial()).isFalse();
        assertThat(normalBatch.getTrialSampleId()).isNull();
    }

    @Test
    void completeProductionFailsLoudlyWhenTrialRdWarehouseMissingWithoutSavingOrWritingStock() {
        ProductionPlanRepository planRepo = mock(ProductionPlanRepository.class);
        ProductionBatchRepository batchRepo = mock(ProductionBatchRepository.class);
        WarehouseResolver warehouseResolver = mock(WarehouseResolver.class);
        ApplicationEventPublisher publisher = mock(ApplicationEventPublisher.class);

        ProductionPlan trialPlan = new ProductionPlan();
        trialPlan.setId("PLAN-NO-RD");
        trialPlan.setFactoryId(FACTORY_ID);
        trialPlan.setStatus(ProductionPlanStatus.IN_PROGRESS);
        trialPlan.setPlannedQuantity(new BigDecimal("10"));
        trialPlan.setIsTrial(true);

        when(planRepo.lockStatusForUpdate("PLAN-NO-RD", FACTORY_ID)).thenReturn(Optional.of("IN_PROGRESS"));
        when(planRepo.findByIdAndFactoryId("PLAN-NO-RD", FACTORY_ID)).thenReturn(Optional.of(trialPlan));
        when(batchRepo.findByFactoryIdAndProductionPlanId(FACTORY_ID, "PLAN-NO-RD")).thenReturn(List.of());
        when(warehouseResolver.resolveRdId(FACTORY_ID))
                .thenThrow(new BusinessException(409, "missing WH-RD").withCode("WAREHOUSE_NOT_CONFIGURED"));

        ProductionPlanServiceImpl service = newService(planRepo, batchRepo, warehouseResolver, null, publisher);
        com.cretas.aims.service.discipline.FactoryDisciplinePolicy policy =
                mock(com.cretas.aims.service.discipline.FactoryDisciplinePolicy.class);
        when(policy.requireSettlementBeforeComplete(FACTORY_ID)).thenReturn(false);
        ReflectionTestUtils.setField(service, "disciplinePolicy", policy);
        assertThatThrownBy(() -> service.completeProduction(
                FACTORY_ID, "PLAN-NO-RD", new BigDecimal("10"), 1L, null, true))
                .isInstanceOf(BusinessException.class)
                .satisfies(ex -> assertThat(((BusinessException) ex).getErrorCode())
                        .isEqualTo("WAREHOUSE_NOT_CONFIGURED"));

        verify(planRepo, never()).save(any());
        verify(publisher, never()).publishEvent(any(BatchCompletedEvent.class));
    }

    @Test
    void supplyChainOrchestratorRethrowsMissingRdWarehouseForTrialBatch() {
        WarehouseResolver warehouseResolver = mock(WarehouseResolver.class);
        FinishedGoodsBatchRepository fgRepo = mock(FinishedGoodsBatchRepository.class);
        ProductTypeRepository productRepo = mock(ProductTypeRepository.class);
        PlatformTransactionManager txManager = mock(PlatformTransactionManager.class);
        when(txManager.getTransaction(any())).thenReturn(new SimpleTransactionStatus());
        when(warehouseResolver.resolveRdId(FACTORY_ID))
                .thenThrow(new BusinessException(409, "missing WH-RD").withCode("WAREHOUSE_NOT_CONFIGURED"));

        ProductType pt = new ProductType();
        pt.setId("PT-1");
        pt.setFactoryId(FACTORY_ID);
        pt.setName("测试品");
        pt.setUnit("盒");
        when(productRepo.findByIdAndFactoryId("PT-1", FACTORY_ID)).thenReturn(Optional.of(pt));

        SupplyChainOrchestrator orchestrator = new SupplyChainOrchestrator(
                null, null, null, null, null, fgRepo, null, null, null,
                productRepo, null, null, null, txManager);
        ReflectionTestUtils.setField(orchestrator, "warehouseResolver", warehouseResolver);

        ProductionBatch trialBatch = new ProductionBatch();
        trialBatch.setId(99L);
        trialBatch.setFactoryId(FACTORY_ID);
        trialBatch.setBatchNumber("TB-99");
        trialBatch.setProductTypeId("PT-1");
        trialBatch.setGoodQuantity(new BigDecimal("4"));
        trialBatch.setActualQuantity(new BigDecimal("4"));
        trialBatch.setUnit("盒");
        trialBatch.setStatus(ProductionBatchStatus.COMPLETED);
        trialBatch.setIsTrial(true);

        assertThatThrownBy(() -> ReflectionTestUtils.invokeMethod(orchestrator, "receiveFinishedGoods", trialBatch))
                .isInstanceOf(BusinessException.class)
                .satisfies(ex -> assertThat(((BusinessException) ex).getErrorCode())
                        .isEqualTo("WAREHOUSE_NOT_CONFIGURED"));
        verify(fgRepo, never()).save(any());
    }

    @Test
    void interimSettleAndReceiptPathsRouteTrialToRdWarehouseAndNormalToFgWarehouse() {
        WarehouseResolver warehouseResolver = mock(WarehouseResolver.class);
        when(warehouseResolver.resolveRdId(FACTORY_ID)).thenReturn("wh-rd-custom");
        when(warehouseResolver.resolveFinishedGoodsId(FACTORY_ID)).thenReturn("wh-fg-default");

        InterimSettleServiceImpl interim = mock(InterimSettleServiceImpl.class,
                org.mockito.Mockito.CALLS_REAL_METHODS);
        ReflectionTestUtils.setField(interim, "warehouseResolver", warehouseResolver);

        ProductionPlan trialPlan = new ProductionPlan();
        trialPlan.setId("P-TRIAL");
        trialPlan.setFactoryId(FACTORY_ID);
        trialPlan.setIsTrial(true);

        ProductionPlan normalPlan = new ProductionPlan();
        normalPlan.setId("P-NORM");
        normalPlan.setFactoryId(FACTORY_ID);
        normalPlan.setIsTrial(false);

        ProductType pt = new ProductType();
        pt.setId("PT-1");
        pt.setName("成品");

        FinishedGoodsBatch trialFg = new FinishedGoodsBatch();
        ReflectionTestUtils.invokeMethod(interim, "populateInterimFinishedGoods",
                trialFg, trialPlan, pt, "PT-1", new BigDecimal("5"), "盒", 1L, null);
        assertThat(trialFg.getWarehouseId()).isEqualTo("wh-rd-custom");
        assertThat(trialFg.getRemark()).contains("RD-1");

        FinishedGoodsBatch normalFg = new FinishedGoodsBatch();
        ReflectionTestUtils.invokeMethod(interim, "populateInterimFinishedGoods",
                normalFg, normalPlan, pt, "PT-1", new BigDecimal("5"), "盒", 1L, null);
        assertThat(normalFg.getWarehouseId()).isEqualTo("wh-fg-default");
    }

    @Test
    void warehouseResolverExcludesCustomRdDefaultAndMobileReceiptDisplaysRdName() {
        FactoryWarehouseRepository whRepo = mock(FactoryWarehouseRepository.class);
        FactoryWarehouseDefaultRepository defaultRepo = mock(FactoryWarehouseDefaultRepository.class);

        FactoryWarehouse fgWh = warehouse("id-fg", "WH-FG", "成品仓", FactoryWarehouse.WarehouseType.FINISHED);
        FactoryWarehouse customRd = warehouse("id-rd-custom", "PILOT-LAB", "定制中试仓", FactoryWarehouse.WarehouseType.FINISHED);
        FactoryWarehouse stdRd = warehouse("id-rd-std", WarehouseCodes.WH_RD, "研发中试库", FactoryWarehouse.WarehouseType.RD);

        FactoryWarehouseDefault rdDefault = new FactoryWarehouseDefault();
        rdDefault.setFactoryId(FACTORY_ID);
        rdDefault.setPurpose(WarehouseDefaultPurpose.RD_DEFAULT);
        rdDefault.setWarehouseId("id-rd-custom");

        when(defaultRepo.findByFactoryIdAndPurposeAndDeletedAtIsNull(FACTORY_ID, WarehouseDefaultPurpose.RD_DEFAULT))
                .thenReturn(Optional.of(rdDefault));
        when(whRepo.findByIdAndFactoryIdAndDeletedAtIsNull("id-rd-custom", FACTORY_ID))
                .thenReturn(Optional.of(customRd));
        when(whRepo.findByFactoryIdAndCodeAndDeletedAtIsNull(FACTORY_ID, WarehouseCodes.WH_RD))
                .thenReturn(Optional.of(stdRd));
        when(whRepo.findByFactoryIdAndTypeAndDeletedAtIsNullOrderByCodeAsc(FACTORY_ID, FactoryWarehouse.WarehouseType.RD))
                .thenReturn(List.of(stdRd));
        when(whRepo.findByFactoryIdAndDeletedAtIsNullOrderByCodeAsc(FACTORY_ID))
                .thenReturn(List.of(fgWh, customRd, stdRd));

        WarehouseResolver resolver = new WarehouseResolver(whRepo, defaultRepo);
        assertThat(resolver.resolveRdId(FACTORY_ID)).isEqualTo("id-rd-custom");
        assertThat(resolver.resolveRdName(FACTORY_ID)).isEqualTo("定制中试仓");
        assertThat(resolver.rdWarehouseIds(FACTORY_ID)).containsExactlyInAnyOrder("id-rd-custom", "id-rd-std");
        assertThat(resolver.extraRdWarehouseIds(FACTORY_ID)).containsExactly("id-rd-custom");
        assertThat(resolver.salesShipmentWarehouseIds(FACTORY_ID, null)).containsExactly("id-fg");

        // Mobile transit ledger displays RD warehouse name for trial plans
        ProductionSettlementRepository settlementRepo = mock(ProductionSettlementRepository.class);
        ProductionSettlementOutputLineRepository lineRepo = mock(ProductionSettlementOutputLineRepository.class);
        ProductionPlanService planService = mock(ProductionPlanService.class);
        ProductionSettlement settlement = new ProductionSettlement();
        settlement.setId("SET-1");
        settlement.setFactoryId(FACTORY_ID);
        settlement.setProductionPlanId("PLAN-T");
        settlement.setPlanNumber("PT-001");
        settlement.setPostingStatus("PENDING_WAREHOUSE_RECEIPT");
        settlement.setActualFinishedQuantity(new BigDecimal("3"));
        settlement.setQuantityUnit("盒");
        when(settlementRepo.findByFactoryIdAndPostingStatusAndDeletedAtIsNull(FACTORY_ID, "PENDING_WAREHOUSE_RECEIPT"))
                .thenReturn(List.of(settlement));
        when(lineRepo.findByFactoryIdAndSettlementIdOrderByProductTypeIdAscReportedBatchNumberAsc(FACTORY_ID, "SET-1"))
                .thenReturn(List.of());
        ProductionPlanDTO trialDto = ProductionPlanDTO.builder()
                .id("PLAN-T").planNumber("PT-001").productName("试制产品").productUnit("盒").isTrial(true).build();
        when(planService.getProductionPlanById(FACTORY_ID, "PLAN-T")).thenReturn(trialDto);

        ProductionWarehouseReceiptMobileController mobileController = new ProductionWarehouseReceiptMobileController(
                settlementRepo, lineRepo, planService, mock(ProductTypeRepository.class),
                mock(RawMaterialTypeRepository.class), resolver);
        ApiResponse<List<ProductionWarehouseReceiptMobileDTO>> resp =
                mobileController.listTransitLedgers(FACTORY_ID, "PENDING_CONFIRMATION");
        assertThat(resp.getData()).hasSize(1);
        assertThat(resp.getData().get(0).getToWarehouseName()).isEqualTo("定制中试仓");
    }

    @Test
    void restockBoardExcludesCustomRdWarehouseAndPreservesLegacyUnitAndPackagingConversion() {
        WarehouseResolver resolver = mock(WarehouseResolver.class);
        FinishedGoodsBatchRepository fgRepo = mock(FinishedGoodsBatchRepository.class);
        when(resolver.extraRdWarehouseIds(FACTORY_ID)).thenReturn(Set.of("id-rd-custom"));
        when(resolver.rdWarehouseIdsForExclusion(FACTORY_ID)).thenReturn(Set.of("id-rd-custom", "id-rd-std"));

        FinishedGoodsBatch normalBox = new FinishedGoodsBatch();
        normalBox.setWarehouseId("id-fg");
        normalBox.setUnit("box"); // legacy alias for 盒
        normalBox.setProducedQuantity(new BigDecimal("10"));
        normalBox.setShippedQuantity(BigDecimal.ZERO);
        normalBox.setSampleConsumedQuantity(BigDecimal.ZERO);
        normalBox.setReservedQuantity(BigDecimal.ZERO);

        FinishedGoodsBatch normalPacked = new FinishedGoodsBatch();
        normalPacked.setWarehouseId("id-fg");
        normalPacked.setUnit("件");
        normalPacked.setPackagingUnit("件");
        normalPacked.setPackagingBaseUnit("盒");
        normalPacked.setPackagingFactor(new BigDecimal("4"));
        normalPacked.setProducedQuantity(new BigDecimal("2"));
        normalPacked.setShippedQuantity(BigDecimal.ZERO);
        normalPacked.setSampleConsumedQuantity(BigDecimal.ZERO);
        normalPacked.setReservedQuantity(BigDecimal.ZERO);

        when(fgRepo.findAvailableBatchesFefoAllWarehousesExcludingIds(
                eq(FACTORY_ID), eq("PT-1"), eq(Set.of("id-rd-custom", "id-rd-std"))))
                .thenReturn(List.of(normalBox, normalPacked));

        RestockBoardService board = mock(RestockBoardService.class, org.mockito.Mockito.CALLS_REAL_METHODS);
        ReflectionTestUtils.setField(board, "warehouseResolver", resolver);
        ReflectionTestUtils.setField(board, "finishedGoodsBatchRepository", fgRepo);

        Object stock = ReflectionTestUtils.invokeMethod(
                board, "finishedGoods", FACTORY_ID, "PT-1", new BigDecimal("500"), Set.of("id-fg"));
        BigDecimal available = (BigDecimal) ReflectionTestUtils.getField(stock, "available");
        BigDecimal shippable = (BigDecimal) ReflectionTestUtils.getField(stock, "shippable");
        assertThat(available).isEqualByComparingTo("18");
        assertThat(shippable).isEqualByComparingTo("18");
    }

    @Test
    void trialSampleSearchEndpointScopesToCurrentFactory() {
        ProductSampleRepository sampleRepo = mock(ProductSampleRepository.class);
        ProductSample s = new ProductSample();
        s.setId("SMP-1");
        s.setFactoryId(FACTORY_ID);
        s.setSampleCode("SC-01");
        s.setName("香辣鸡翅");
        s.setStatus("APPROVED");
        when(sampleRepo.searchByFactoryAndKeyword(eq(FACTORY_ID), eq("香辣"), any(Pageable.class)))
                .thenReturn(new PageImpl<>(List.of(s)));

        ProductionPlanController controller = mock(ProductionPlanController.class,
                org.mockito.Mockito.CALLS_REAL_METHODS);
        ReflectionTestUtils.setField(controller, "productSampleRepository", sampleRepo);

        ApiResponse<PageResponse<Map<String, Object>>> resp =
                controller.searchTrialSamples(FACTORY_ID, " 香辣 ", 1, 20);
        assertThat(resp.getData().getContent()).hasSize(1);
        assertThat(resp.getData().getContent().get(0))
                .containsEntry("id", "SMP-1")
                .containsEntry("sampleCode", "SC-01")
                .containsEntry("name", "香辣鸡翅");
        verify(sampleRepo, never()).searchByFactoryAndKeyword(eq(OTHER_FACTORY_ID), anyString(), any());
    }

    private static FactoryWarehouse warehouse(String id, String code, String name, FactoryWarehouse.WarehouseType type) {
        FactoryWarehouse wh = new FactoryWarehouse();
        wh.setId(id);
        wh.setFactoryId(FACTORY_ID);
        wh.setCode(code);
        wh.setName(name);
        wh.setType(type);
        wh.setIsActive(true);
        return wh;
    }

    private static ProductionPlanServiceImpl newService(
            ProductionPlanRepository planRepo,
            ProductionBatchRepository batchRepo,
            WarehouseResolver warehouseResolver,
            ProductSampleRepository sampleRepo,
            ApplicationEventPublisher publisher) {
        ProductionPlanServiceImpl service = new ProductionPlanServiceImpl(
                planRepo, batchRepo, null, null, null,
                mock(ProductTypeRepository.class), new ProductionPlanMapper(), null, null,
                mock(com.cretas.aims.repository.ProductionLineRepository.class),
                mock(com.cretas.aims.repository.UserRepository.class),
                null,
                mock(SalesOrderRepository.class),
                mock(SalesOrderItemRepository.class));
        ReflectionTestUtils.setField(service, "warehouseResolver", warehouseResolver);
        ReflectionTestUtils.setField(service, "productSampleRepository", sampleRepo);
        ReflectionTestUtils.setField(service, "applicationEventPublisher", publisher);
        return service;
    }
}
