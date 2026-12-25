package com.cretas.aims.service.inventory.impl;

import com.cretas.aims.dto.inventory.AllocatePurchaseOrderCostRequest;
import com.cretas.aims.dto.inventory.AllocatePurchaseOrderCostRequest.ItemWeight;
import com.cretas.aims.entity.enums.PurchaseOrderStatus;
import com.cretas.aims.entity.inventory.PurchaseOrder;
import com.cretas.aims.entity.inventory.PurchaseOrderItem;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.FactoryRepository;
import com.cretas.aims.repository.RawMaterialTypeRepository;
import com.cretas.aims.repository.SupplierRepository;
import com.cretas.aims.repository.inventory.PurchaseOrderItemRepository;
import com.cretas.aims.repository.inventory.PurchaseOrderRepository;
import com.cretas.aims.security.PriceSensitive;
import com.cretas.aims.service.inventory.PurchaseService;
import com.cretas.aims.service.material.MaterialReferenceWriteGuard;
import com.itextpdf.text.pdf.PdfReader;
import com.itextpdf.text.pdf.parser.PdfTextExtractor;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.lang.reflect.Field;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
@DisplayName("B039: PurchaseOrder weight-based cost allocation & PDF boundary")
class PurchaseOrderCostAllocationContractTest {

    @Mock private PurchaseOrderRepository purchaseOrderRepository;
    @Mock private PurchaseOrderItemRepository purchaseOrderItemRepository;
    @Mock private SupplierRepository supplierRepository;
    @Mock private RawMaterialTypeRepository materialTypeRepository;
    @Mock private MaterialReferenceWriteGuard materialReferenceWriteGuard;
    @Mock private PurchaseService purchaseServiceForPdf;
    @Mock private FactoryRepository factoryRepository;

    private PurchaseServiceImpl service;
    private PurchaseOrderPdfServiceImpl pdfService;

    private static final String FACTORY_ID = "F006";
    private static final String ORDER_ID = "po-b039-001";
    private static final Long USER_ID = 42L;

    @BeforeEach
    void setUp() {
        service = new PurchaseServiceImpl(
                purchaseOrderRepository,
                purchaseOrderItemRepository,
                null,
                supplierRepository,
                materialTypeRepository,
                null,
                null,
                null,
                null,
                null,
                materialReferenceWriteGuard
        );
        pdfService = new PurchaseOrderPdfServiceImpl(purchaseServiceForPdf, supplierRepository, factoryRepository);
    }

    private void stubSaveEcho() {
        when(purchaseOrderRepository.save(any(PurchaseOrder.class))).thenAnswer(inv -> inv.getArgument(0));
        when(purchaseOrderItemRepository.saveAll(anyList())).thenAnswer(inv -> inv.getArgument(0));
    }

    private PurchaseOrder makeOrder(PurchaseOrderStatus status, long version) {
        PurchaseOrder order = new PurchaseOrder();
        order.setId(ORDER_ID);
        order.setFactoryId(FACTORY_ID);
        order.setOrderNumber("PO-B039-001");
        order.setOrderDate(LocalDate.of(2026, 12, 25));
        order.setStatus(status);
        order.setVersion(version);
        order.setTotalAmount(new BigDecimal("1000.00"));
        order.setItems(new ArrayList<>());
        return order;
    }

    private PurchaseOrderItem makeItem(Long id, String name, String qty, String factor, String unitPrice) {
        PurchaseOrderItem item = new PurchaseOrderItem();
        item.setId(id);
        item.setPurchaseOrderId(ORDER_ID);
        item.setMaterialTypeId("MT-" + id);
        item.setMaterialName(name);
        item.setQuantity(new BigDecimal(qty));
        item.setUnit("kg");
        item.setPriceUnit("kg");
        item.setQuantityToPriceFactor(new BigDecimal(factor));
        item.setUnitPrice(new BigDecimal(unitPrice));
        return item;
    }

    @Test
    @DisplayName("Equal weights split freight and misc evenly with exact landed unit cost")
    void equalWeights_splitEvenly() {
        stubSaveEcho();
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.APPROVED, 1L);
        List<PurchaseOrderItem> originalItems = order.getItems();
        PurchaseOrderItem a = makeItem(1L, "Beef", "10", "1", "20.00");
        PurchaseOrderItem b = makeItem(2L, "Pork", "10", "1", "10.00");
        when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));
        when(purchaseOrderItemRepository.findByPurchaseOrderId(ORDER_ID)).thenReturn(new ArrayList<>(List.of(a, b)));

        AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                new BigDecimal("100.00"),
                new BigDecimal("50.00"),
                1L,
                List.of(
                        new ItemWeight(1L, new BigDecimal("10")),
                        new ItemWeight(2L, new BigDecimal("10"))
                )
        );

        PurchaseOrder result = service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID);

        assertSame(originalItems, result.getItems());

        assertEquals(new BigDecimal("100.00"), result.getFreightCost());
        assertEquals(new BigDecimal("50.00"), result.getMiscCost());
        assertEquals(new BigDecimal("150.00"), result.getAllocatedCostTotal());
        assertEquals("WEIGHT", result.getAllocationBasis());
        assertEquals(USER_ID, result.getCostAllocatedBy());
        assertNotNull(result.getCostAllocatedAt());

        assertEquals(new BigDecimal("50.00"), a.getAllocatedFreightCost());
        assertEquals(new BigDecimal("25.00"), a.getAllocatedMiscCost());
        assertEquals(new BigDecimal("75.00"), a.getAllocatedCostTotal());
        assertEquals(new BigDecimal("27.5000"), a.getLandedUnitCost()); // (200 + 75) / 10

        assertEquals(new BigDecimal("50.00"), b.getAllocatedFreightCost());
        assertEquals(new BigDecimal("25.00"), b.getAllocatedMiscCost());
        assertEquals(new BigDecimal("75.00"), b.getAllocatedCostTotal());
        assertEquals(new BigDecimal("17.5000"), b.getLandedUnitCost()); // (100 + 75) / 10
    }

    @Test
    @DisplayName("3-way equal split reconciles exact 100.00 + 10.00 with highest-id absorber")
    void threeWaySplit_exactReconciliation() {
        stubSaveEcho();
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.FINANCE_APPROVED, 2L);
        PurchaseOrderItem a = makeItem(1L, "A", "10", "1", "10.00");
        PurchaseOrderItem b = makeItem(2L, "B", "10", "1", "10.00");
        PurchaseOrderItem c = makeItem(3L, "C", "10", "1", "10.00");
        when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));
        when(purchaseOrderItemRepository.findByPurchaseOrderId(ORDER_ID)).thenReturn(new ArrayList<>(List.of(c, a, b)));

        AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                new BigDecimal("100.00"),
                new BigDecimal("10.00"),
                2L,
                List.of(
                        new ItemWeight(1L, new BigDecimal("10")),
                        new ItemWeight(2L, new BigDecimal("10")),
                        new ItemWeight(3L, new BigDecimal("10"))
                )
        );

        PurchaseOrder result = service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID);

        // Equal weights -> tie-break highest id (3L) absorbs remainder
        assertEquals(new BigDecimal("33.33"), a.getAllocatedFreightCost());
        assertEquals(new BigDecimal("33.33"), b.getAllocatedFreightCost());
        assertEquals(new BigDecimal("33.34"), c.getAllocatedFreightCost());

        assertEquals(new BigDecimal("3.33"), a.getAllocatedMiscCost());
        assertEquals(new BigDecimal("3.33"), b.getAllocatedMiscCost());
        assertEquals(new BigDecimal("3.34"), c.getAllocatedMiscCost());

        BigDecimal sumAllocated = a.getAllocatedCostTotal()
                .add(b.getAllocatedCostTotal())
                .add(c.getAllocatedCostTotal());
        assertEquals(result.getAllocatedCostTotal(), sumAllocated);
        assertEquals(new BigDecimal("110.00"), sumAllocated);
    }

    @Test
    @DisplayName("Skewed weights pick largest weight line as remainder absorber regardless of id")
    void skewedWeights_largestWeightAbsorbsRemainder() {
        stubSaveEcho();
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.DRAFT, 0L);
        PurchaseOrderItem heavy = makeItem(1L, "Heavy", "2", "10", "5.00"); // factor=10 -> effectiveQty=20, lineAmount=100
        PurchaseOrderItem light1 = makeItem(2L, "Light1", "5", "1", "10.00");
        PurchaseOrderItem light2 = makeItem(3L, "Light2", "5", "1", "10.00");
        when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));
        when(purchaseOrderItemRepository.findByPurchaseOrderId(ORDER_ID)).thenReturn(new ArrayList<>(List.of(heavy, light1, light2)));

        // weights 5 : 1 : 1 -> total 7; amount 1.00 -> light1=0.14, light2=0.14, heavy=0.72
        AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                new BigDecimal("1.00"),
                BigDecimal.ZERO,
                0L,
                List.of(
                        new ItemWeight(1L, new BigDecimal("5")),
                        new ItemWeight(2L, new BigDecimal("1")),
                        new ItemWeight(3L, new BigDecimal("1"))
                )
        );

        service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID);

        assertEquals(new BigDecimal("0.72"), heavy.getAllocatedFreightCost());
        assertEquals(new BigDecimal("0.14"), light1.getAllocatedFreightCost());
        assertEquals(new BigDecimal("0.14"), light2.getAllocatedFreightCost());
        // landedUnitCost uses quantity * factor = 2 * 10 = 20 -> (100.00 + 0.72) / 20 = 5.0360
        assertEquals(new BigDecimal("5.0360"), heavy.getLandedUnitCost());
    }

    @Test
    @DisplayName("Zero and null weight lines are skipped cleanly and receive 0.00")
    void zeroAndNullWeightLines_skipped() {
        stubSaveEcho();
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.APPROVED, 3L);
        PurchaseOrderItem weighted = makeItem(1L, "Beef", "10", "1", "20.00");
        PurchaseOrderItem zeroW = makeItem(2L, "Ice", "5", "1", "1.00");
        PurchaseOrderItem nullW = makeItem(3L, "Label", "100", "1", "0.10");
        when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));
        when(purchaseOrderItemRepository.findByPurchaseOrderId(ORDER_ID)).thenReturn(new ArrayList<>(List.of(weighted, zeroW, nullW)));

        AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                new BigDecimal("80.00"),
                new BigDecimal("20.00"),
                3L,
                List.of(
                        new ItemWeight(1L, new BigDecimal("25")),
                        new ItemWeight(2L, BigDecimal.ZERO),
                        new ItemWeight(3L, null)
                )
        );

        service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID);

        assertEquals(new BigDecimal("80.00"), weighted.getAllocatedFreightCost());
        assertEquals(new BigDecimal("20.00"), weighted.getAllocatedMiscCost());
        assertEquals(new BigDecimal("100.00"), weighted.getAllocatedCostTotal());
        assertEquals(new BigDecimal("0.00"), zeroW.getAllocatedCostTotal());
        assertEquals(new BigDecimal("0.00"), nullW.getAllocatedCostTotal());
        assertNull(nullW.getAllocationWeightKg());
    }

    @Test
    @DisplayName("Zero freight + misc saves weights and zeroes all allocated fields")
    void zeroCosts_clearsAllocationsAndSavesWeights() {
        stubSaveEcho();
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.APPROVED, 4L);
        List<PurchaseOrderItem> originalItems = order.getItems();
        order.setFreightCost(new BigDecimal("100.00"));
        order.setMiscCost(new BigDecimal("20.00"));
        order.setAllocatedCostTotal(new BigDecimal("120.00"));
        order.setAllocationBasis("WEIGHT");
        order.setCostAllocatedAt(LocalDateTime.now());
        order.setCostAllocatedBy(USER_ID);

        PurchaseOrderItem a = makeItem(1L, "Beef", "10", "1", "20.00");
        a.setAllocatedFreightCost(new BigDecimal("100.00"));
        a.setAllocatedMiscCost(new BigDecimal("20.00"));
        a.setAllocatedCostTotal(new BigDecimal("120.00"));
        a.setLandedUnitCost(new BigDecimal("32.0000"));
        when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));
        when(purchaseOrderItemRepository.findByPurchaseOrderId(ORDER_ID)).thenReturn(new ArrayList<>(List.of(a)));

        AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                BigDecimal.ZERO,
                BigDecimal.ZERO,
                4L,
                List.of(new ItemWeight(1L, new BigDecimal("15.5")))
        );

        PurchaseOrder result = service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID);

        assertSame(originalItems, result.getItems());

        assertEquals(new BigDecimal("0.00"), result.getFreightCost());
        assertEquals(new BigDecimal("0.00"), result.getMiscCost());
        assertEquals(new BigDecimal("0.00"), result.getAllocatedCostTotal());
        assertNull(result.getAllocationBasis());
        assertNull(result.getCostAllocatedAt());
        assertNull(result.getCostAllocatedBy());
        assertEquals(new BigDecimal("15.5000"), a.getAllocationWeightKg());
        assertEquals(new BigDecimal("0.00"), a.getAllocatedFreightCost());
        assertEquals(new BigDecimal("0.00"), a.getAllocatedMiscCost());
        assertEquals(new BigDecimal("0.00"), a.getAllocatedCostTotal());
        assertNull(a.getLandedUnitCost());
    }

    @Test
    @DisplayName("Positive total extra cost with zero total weight returns 400")
    void positiveCostWithZeroWeight_returns400() {
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.APPROVED, 1L);
        PurchaseOrderItem a = makeItem(1L, "Box", "10", "1", "5.00");
        when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));
        when(purchaseOrderItemRepository.findByPurchaseOrderId(ORDER_ID)).thenReturn(new ArrayList<>(List.of(a)));

        AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                new BigDecimal("50.00"),
                BigDecimal.ZERO,
                1L,
                List.of(new ItemWeight(1L, BigDecimal.ZERO))
        );

        BusinessException ex = assertThrows(BusinessException.class,
                () -> service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID));
        assertEquals(400, ex.getCode());
    }

    @Test
    @DisplayName("Version mismatch returns 409")
    void versionMismatch_returns409() {
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.APPROVED, 5L);
        when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));

        AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                new BigDecimal("10.00"), BigDecimal.ZERO, 4L, List.of());

        BusinessException ex = assertThrows(BusinessException.class,
                () -> service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID));
        assertEquals(409, ex.getCode());
    }

    @Test
    @DisplayName("CANCELLED and CLOSED orders reject cost allocation with 400")
    void cancelledAndClosedOrders_return400() {
        for (PurchaseOrderStatus blocked : List.of(PurchaseOrderStatus.CANCELLED, PurchaseOrderStatus.CLOSED)) {
            PurchaseOrder order = makeOrder(blocked, 1L);
            when(purchaseOrderRepository.findByIdAndFactoryIdForUpdate(ORDER_ID, FACTORY_ID)).thenReturn(Optional.of(order));

            AllocatePurchaseOrderCostRequest req = new AllocatePurchaseOrderCostRequest(
                    new BigDecimal("10.00"), BigDecimal.ZERO, 1L, List.of());

            BusinessException ex = assertThrows(BusinessException.class,
                    () -> service.allocateOrderCosts(FACTORY_ID, ORDER_ID, req, USER_ID));
            assertEquals(400, ex.getCode());
        }
    }

    @Test
    @DisplayName("External PDF and masked PDF never leak cost allocation fields")
    void pdf_externalAndMasked_neverLeakAllocation() throws Exception {
        PurchaseOrder order = makeOrder(PurchaseOrderStatus.APPROVED, 1L);
        order.setFreightCost(new BigDecimal("123.45"));
        order.setMiscCost(new BigDecimal("67.89"));
        order.setAllocatedCostTotal(new BigDecimal("191.34"));
        order.setAllocationBasis("WEIGHT");
        order.setCostAllocatedAt(LocalDateTime.of(2026, 12, 25, 10, 0));

        PurchaseOrderItem item = makeItem(1L, "牛腩", "10", "1", "20.00");
        item.setAllocatedFreightCost(new BigDecimal("123.45"));
        item.setAllocatedMiscCost(new BigDecimal("67.89"));
        item.setAllocatedCostTotal(new BigDecimal("191.34"));
        item.setLandedUnitCost(new BigDecimal("39.1340"));
        order.setItems(List.of(item));

        when(purchaseServiceForPdf.getPurchaseOrderById(FACTORY_ID, ORDER_ID)).thenReturn(order);
        when(factoryRepository.findById(FACTORY_ID)).thenReturn(Optional.empty());

        // External
        String extText = extractPdfText(pdfService.generatePurchaseOrderPdf(FACTORY_ID, ORDER_ID, false, true));
        for (String forbidden : List.of("运费", "杂费", "附加费用合计", "分摊费用", "落地单价", "123.45", "67.89", "191.34", "39.134")) {
            assertFalse(extText.contains(forbidden), "External PDF leaked: " + forbidden);
        }

        // Internal masked
        String maskedText = extractPdfText(pdfService.generatePurchaseOrderPdf(FACTORY_ID, ORDER_ID, true, false));
        for (String forbidden : List.of("运费", "杂费", "附加费用合计", "分摊费用", "落地单价", "123.45", "67.89", "191.34", "39.134")) {
            assertFalse(maskedText.contains(forbidden), "Masked PDF leaked: " + forbidden);
        }

        // Internal unmasked shows allocation summary & columns
        String internalText = extractPdfText(pdfService.generatePurchaseOrderPdf(FACTORY_ID, ORDER_ID, false, false));
        for (String expected : List.of("运费", "杂费", "附加费用合计", "分摊费用", "落地单价", "123.45", "67.89", "191.34", "39.134")) {
            assertTrue(internalText.contains(expected), "Internal PDF missing: " + expected);
        }
    }

    @Test
    @DisplayName("@PriceSensitive(PURCHASE) guards all cost allocation money fields and spares non-price metadata")
    void priceSensitiveAnnotations_presentAndCorrect() throws Exception {
        for (String name : List.of("freightCost", "miscCost", "allocatedCostTotal")) {
            Field f = PurchaseOrder.class.getDeclaredField(name);
            PriceSensitive ann = f.getAnnotation(PriceSensitive.class);
            assertNotNull(ann, "PurchaseOrder." + name + " must be @PriceSensitive");
            assertEquals(PriceSensitive.PURCHASE, ann.permission());
        }
        for (String name : List.of("allocationBasis", "costAllocatedAt", "costAllocatedBy")) {
            Field f = PurchaseOrder.class.getDeclaredField(name);
            assertNull(f.getAnnotation(PriceSensitive.class), "PurchaseOrder." + name + " should not be @PriceSensitive");
        }
        for (String name : List.of("allocatedFreightCost", "allocatedMiscCost", "allocatedCostTotal", "landedUnitCost")) {
            Field f = PurchaseOrderItem.class.getDeclaredField(name);
            PriceSensitive ann = f.getAnnotation(PriceSensitive.class);
            assertNotNull(ann, "PurchaseOrderItem." + name + " must be @PriceSensitive");
            assertEquals(PriceSensitive.PURCHASE, ann.permission());
        }
        Field weight = PurchaseOrderItem.class.getDeclaredField("allocationWeightKg");
        assertNull(weight.getAnnotation(PriceSensitive.class), "PurchaseOrderItem.allocationWeightKg should not be @PriceSensitive");
    }

    private static String extractPdfText(byte[] pdfBytes) throws Exception {
        PdfReader reader = new PdfReader(pdfBytes);
        try {
            StringBuilder sb = new StringBuilder();
            for (int p = 1; p <= reader.getNumberOfPages(); p++) {
                sb.append(PdfTextExtractor.getTextFromPage(reader, p)).append('\n');
            }
            return sb.toString();
        } finally {
            reader.close();
        }
    }
}
