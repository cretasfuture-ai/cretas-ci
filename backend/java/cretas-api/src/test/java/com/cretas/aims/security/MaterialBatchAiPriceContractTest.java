package com.cretas.aims.security;

import com.cretas.aims.dto.ai.IntentExecuteResponse;
import com.cretas.aims.dto.common.ApiResponse;
import com.cretas.aims.dto.material.MaterialBatchDTO;
import com.cretas.aims.entity.User;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.service.PermissionService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.MediaType;
import org.springframework.http.server.ServletServerHttpRequest;
import org.springframework.mock.web.MockHttpServletRequest;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class MaterialBatchAiPriceContractTest {
    @Mock PermissionService permissions;
    @Mock UserRepository users;
    @InjectMocks PriceFieldResponseAdvice advice;
    private final ObjectMapper mapper = new ObjectMapper().findAndRegisterModules();

    @AfterEach
    void clear() {
        PriceSensitiveContext.clear();
    }

    private JsonNode response(Object data, MockHttpServletRequest request) throws Exception {
        PriceSensitiveContext.clear();
        Object body = advice.beforeBodyWrite(ApiResponse.success(data), null, MediaType.APPLICATION_JSON,
                null, new ServletServerHttpRequest(request), null);
        return mapper.readTree(mapper.writeValueAsBytes(body)).path("data");
    }

    @org.junit.jupiter.api.Test
    void fullAccessKeepsOnlySameFactoryBatchAmounts() throws Exception {
        var request = new MockHttpServletRequest();
        request.setAttribute("userId", 7L);
        request.setAttribute(AuthenticatedActor.REQUEST_ATTRIBUTE,
                new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 7L, "F006", "viewer"));
        User user = new User();
        user.setId(7L);
        user.setFactoryId("F006");
        user.setRoleCode("viewer");
        when(users.findByIdAndFactoryId(7L, "F006")).thenReturn(Optional.of(user));
        when(permissions.hasConfiguredPermission(eq(user), anyString(), any())).thenReturn(true);
        when(permissions.hasPermission(eq(user), anyString())).thenReturn(true);
        when(permissions.hasFreshFinanceRead(user)).thenReturn(true);

        var local = Map.of("id", "M", "batchNumber", "B", "factoryId", "F006",
                "unitPrice", 7, "totalPrice", 35, "totalValue", 35);
        var other = new HashMap<String, Object>(local);
        other.put("factoryId", "OTHER");
        var reply = IntentExecuteResponse.builder().intentCode("MATERIAL_BATCH_QUERY").status("SUCCESS")
                .resultData(Map.of("content", List.of(local, Map.copyOf(other)))).build();
        // ToolReadPriceGuard marks a response verified after the permission recheck;
        // factory isolation must still be applied row by row before publication.
        reply.setToolReadPriceVerified(true);
        var content = response(reply, request).at("/resultData/content");
        assertThat(content.get(0)).isEqualTo(mapper.valueToTree(local));
        for (String key : List.of("unitPrice", "totalPrice", "totalValue")) {
            assertThat(content.get(1).path(key).isNull()).as("other factory " + key).isTrue();
        }
    }

    @ParameterizedTest
    @CsvSource({
            "procurement_manager,true,true,false",
            "finance_manager,true,false,true",
            "viewer,false,false,true",
            "viewer,false,true,true",
            "viewer,false,false,false",
            "warehouse_manager,false,false,false",
            "sales_manager,true,false,false"
    })
    void finalJsonMatchesRest(String role, boolean priceView, boolean purchase, boolean finance) throws Exception {
        var request = new MockHttpServletRequest();
        request.setAttribute("userId", 7L);
        request.setAttribute(AuthenticatedActor.REQUEST_ATTRIBUTE,
                new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, 7L, "F006", role));
        User user = new User();
        user.setId(7L);
        user.setFactoryId("F006");
        user.setRoleCode(role);
        when(users.findByIdAndFactoryId(7L, "F006")).thenReturn(Optional.of(user));
        when(permissions.hasPermission(user, PriceFieldResponseAdvice.PRICE_VIEW_PERMISSION)).thenReturn(priceView);
        when(permissions.hasConfiguredPermission(eq(user), anyString(), any())).thenAnswer(call ->
                switch (call.<String>getArgument(1)) {
                    case "procurement:read" -> purchase;
                    case "finance:read" -> finance;
                    default -> false;
                });

        var rest = response(MaterialBatchDTO.builder().unitPrice(BigDecimal.valueOf(7))
                .totalPrice(BigDecimal.valueOf(35)).totalValue(BigDecimal.valueOf(35)).build(), request);
        Map<String, Object> row = new HashMap<>(Map.of("id", "M", "batchNumber", "B", "factoryId", "F006",
                "unitPrice", 7, "totalPrice", 35, "totalValue", 35,
                "nested", new HashMap<>(Map.of("unitPrice", 99, "totalPrice", 98))));
        var other = new HashMap<>(row);
        other.put("factoryId", "OTHER");
        var reply = IntentExecuteResponse.builder().intentCode("MATERIAL_BATCH_QUERY").status("SUCCESS")
                .resultData(Map.of("content", List.of(row, Map.copyOf(other)))).build();
        var content = response(reply, request).at("/resultData/content");
        var ai = content.get(0);
        boolean expectedVisible = priceView && (purchase || finance);
        for (String key : List.of("unitPrice", "totalPrice", "totalValue")) {
            assertThat(rest.get(key)).as(role + " rest " + key).isEqualTo(mapper.valueToTree(
                    expectedVisible ? Integer.valueOf(key.equals("unitPrice") ? 7 : 35) : null));
            assertThat(ai.get(key)).as(role + " ai " + key).isEqualTo(rest.get(key));
            assertThat(content.get(1).path(key).isNull()).as("other factory " + key).isTrue();
        }
        assertThat(ai.at("/nested/unitPrice").isNull()).isTrue();
        assertThat(ai.at("/nested/totalPrice").isNull()).isTrue();
    }
}
