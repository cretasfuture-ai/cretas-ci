package com.cretas.aims.ai.tool.impl.sales;

import com.cretas.aims.ai.tool.gateway.PreviewStateRecheck;
import com.cretas.aims.entity.Customer;
import com.cretas.aims.entity.enums.PaymentMethod;
import com.cretas.aims.entity.finance.ArApTransaction;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.service.finance.ArApService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class SalesRecordPaymentPreviewConfirmContractTest {

    private static final String FACTORY = "F006";
    private static final long USER = 42L;
    private final ObjectMapper mapper = new ObjectMapper();

    private SalesRecordPaymentTool newTool(ArApService arAp, CustomerRepository customers) {
        SalesRecordPaymentTool tool = new SalesRecordPaymentTool();
        ReflectionTestUtils.setField(tool, "arApService", arAp);
        ReflectionTestUtils.setField(tool, "customerRepository", customers);
        return tool;
    }

    private Customer customer(BigDecimal balance) {
        Customer c = new Customer();
        c.setId("C1");
        c.setFactoryId(FACTORY);
        c.setCurrentBalance(balance);
        return c;
    }

    @Test
    void previewIncludesCurrentBalanceAndRecheckPassesThenExecutes() throws Exception {
        ArApService arAp = mock(ArApService.class);
        CustomerRepository customers = mock(CustomerRepository.class);
        when(customers.findByIdAndFactoryId("C1", FACTORY)).thenReturn(Optional.of(customer(new BigDecimal("100.00"))));
        ArApTransaction saved = new ArApTransaction();
        saved.setId("TX-1");
        when(arAp.recordArPayment(eq(FACTORY), eq("C1"), eq("SO-1"), eq(new BigDecimal("20")),
                eq(PaymentMethod.BANK_TRANSFER), eq("REF-1"), eq(USER), eq("QA-pay")))
                .thenReturn(saved);

        SalesRecordPaymentTool tool = newTool(arAp, customers);
        assertThat(tool.supportsPreview()).isTrue();
        assertThat(tool.previewCreatesNewRecordOnly()).isTrue();

        Map<String, Object> params = Map.of(
                "counterpartyId", "C1",
                "salesOrderId", "SO-1",
                "amount", new BigDecimal("20"),
                "paymentMethod", "BANK_TRANSFER",
                "paymentReference", "REF-1",
                "remark", "QA-pay"
        );
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, USER, FACTORY, "finance_manager");
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            Map<String, Object> ctx = Map.of("factoryId", FACTORY, "userId", USER);
            Map<String, Object> preview = tool.doPreview(FACTORY, params, ctx);
            assertThat(preview.get("status")).isEqualTo("PREVIEW");
            assertThat(preview.get("canDo")).isEqualTo(true);
            @SuppressWarnings("unchecked")
            Map<String, Object> current = (Map<String, Object>) preview.get("currentValues");
            assertThat(current).containsEntry("currentBalance", new BigDecimal("100.00"));
            verify(arAp, never()).recordArPayment(any(), any(), any(), any(), any(), any(), any(), any());

            String storedJson = mapper.writeValueAsString(current);
            var check = PreviewStateRecheck.recheck(tool, storedJson, params,
                    p -> mapper.writeValueAsString(tool.doPreview(FACTORY, p, ctx)), mapper);
            assertThat(check.proceed()).as(check.message()).isTrue();

            Map<String, Object> executed = tool.doExecute(FACTORY, params, ctx);
            assertThat(executed.get("transactionId")).isEqualTo("TX-1");
            verify(arAp).recordArPayment(FACTORY, "C1", "SO-1", new BigDecimal("20"),
                    PaymentMethod.BANK_TRANSFER, "REF-1", USER, "QA-pay");
        }
    }

    @Test
    void recheckRejectsWhenBalanceChangesBetweenPreviewAndConfirm() throws Exception {
        ArApService arAp = mock(ArApService.class);
        CustomerRepository customers = mock(CustomerRepository.class);
        when(customers.findByIdAndFactoryId("C1", FACTORY))
                .thenReturn(Optional.of(customer(new BigDecimal("100.00"))))
                .thenReturn(Optional.of(customer(new BigDecimal("80.00"))));

        SalesRecordPaymentTool tool = newTool(arAp, customers);
        Map<String, Object> params = Map.of("counterpartyId", "C1", "amount", 20);
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, USER, FACTORY, "finance_manager");
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            Map<String, Object> ctx = Map.of("factoryId", FACTORY, "userId", USER);
            Map<String, Object> preview = tool.doPreview(FACTORY, params, ctx);
            String storedJson = mapper.writeValueAsString(preview.get("currentValues"));

            var check = PreviewStateRecheck.recheck(tool, storedJson, params,
                    p -> mapper.writeValueAsString(tool.doPreview(FACTORY, p, ctx)), mapper);
            assertThat(check.proceed()).isFalse();
            assertThat(check.code()).isEqualTo(PreviewStateRecheck.ConfirmStateCheck.STATE_CHANGED);
            verify(arAp, never()).recordArPayment(any(), any(), any(), any(), any(), any(), any(), any());
        }
    }

    @Test
    void recheckRejectsInvalidAmountAndMethodAndDuplicateReference() throws Exception {
        ArApService arAp = mock(ArApService.class);
        CustomerRepository customers = mock(CustomerRepository.class);
        when(arAp.existsPaymentReference(FACTORY, "DUP-1")).thenReturn(true);

        SalesRecordPaymentTool tool = newTool(arAp, customers);
        var actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, USER, FACTORY, "finance_manager");
        try (var ignored = AuthenticatedActor.trustedAsyncScope(actor)) {
            Map<String, Object> ctx = Map.of("factoryId", FACTORY, "userId", USER);
            for (Map<String, Object> bad : java.util.List.of(
                    Map.<String, Object>of("counterpartyId", "C1", "amount", 0),
                    Map.<String, Object>of("counterpartyId", "C1", "amount", 10, "paymentMethod", "CRYPTO"),
                    Map.<String, Object>of("counterpartyId", "C1", "amount", 10, "paymentReference", "DUP-1"))) {
                Map<String, Object> preview = tool.doPreview(FACTORY, bad, ctx);
                assertThat(preview.get("canDo")).isEqualTo(false);
                assertThat(preview.get("status")).isEqualTo("PREVIEW_BLOCKED");
                var check = PreviewStateRecheck.recheck(tool, "{}", bad,
                        p -> mapper.writeValueAsString(tool.doPreview(FACTORY, p, ctx)), mapper);
                assertThat(check.proceed()).isFalse();
                assertThat(check.code()).isEqualTo(PreviewStateRecheck.ConfirmStateCheck.PRECONDITION_CHANGED);
            }
            verify(arAp, never()).recordArPayment(any(), any(), any(), any(), any(), any(), any(), any());
        }
    }
}
