package com.cretas.aims.controller;

import com.cretas.aims.config.RequireRole;
import com.cretas.aims.annotation.RequirePermission;
import com.cretas.aims.dto.quality.FactoryRecallDTO;
import org.junit.jupiter.api.Test;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;

import java.lang.reflect.Method;
import java.lang.reflect.Parameter;
import java.util.Arrays;

import static org.assertj.core.api.Assertions.assertThat;

/** The customer-reply void endpoint is a privileged, explicit-detail operation. */
class FactoryRecallCustomerAckVoidContractTest {

    @Test
    void voidEndpointKeepsWritePermissionAndAdministratorRoleGate() throws Exception {
        Method method = FactoryRecallController.class.getDeclaredMethod("voidCustomerAck",
                String.class, Long.class, Long.class, FactoryRecallDTO.CustomerAckVoidRequest.class, Long.class);

        assertThat(method.getAnnotation(DeleteMapping.class).value())
                .containsExactly("/{eventId}/customer-ack/{actionId}");
        assertThat(method.getAnnotation(RequirePermission.class).value())
                .containsExactly("quality:read_write");
        assertThat(method.getAnnotation(RequireRole.class).value())
                .containsExactlyInAnyOrder("factory_super_admin", "permission_admin");
        Parameter actor = method.getParameters()[4];
        assertThat(actor.getAnnotation(RequestAttribute.class).value()).isEqualTo("userId");
        Parameter body = Arrays.stream(method.getParameters())
                .filter(parameter -> parameter.isAnnotationPresent(RequestBody.class))
                .findFirst().orElseThrow();
        assertThat(body.getType()).isEqualTo(FactoryRecallDTO.CustomerAckVoidRequest.class);
    }
}
