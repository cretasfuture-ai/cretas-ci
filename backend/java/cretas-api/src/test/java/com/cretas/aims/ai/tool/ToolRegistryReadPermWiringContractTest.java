package com.cretas.aims.ai.tool;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.cretas.aims.CretasBackendApplication;
import com.cretas.aims.ai.dto.ToolCall;
import com.cretas.aims.ai.tool.gateway.ToolInvocationEntry;
import com.cretas.aims.ai.tool.gateway.readperm.ReadPermModeResolver;
import com.cretas.aims.ai.tool.gateway.readperm.ReadPermShadowLedger;
import com.cretas.aims.ai.tool.gateway.readperm.ToolReadPermissionGate;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.boot.SpringApplication;
import org.springframework.mock.env.MockPropertySource;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ToolRegistryReadPermWiringContractTest {
    @Test
    void fullApplicationInjectsItsReadPermissionModeResolverIntoToolRegistry() throws Exception {
        SpringApplication application = new SpringApplication(CretasBackendApplication.class);
        var previousHook = ToolInvocationEntry.readPermissionHook();
        try {
            ToolInvocationEntry.ReadPermissionHook contextGate;
            try (var context = application.run(
                    "--spring.profiles.active=test",
                    "--spring.main.web-application-type=none",
                    "--spring.datasource.url=jdbc:h2:mem:tool_registry_read_perm_wiring;MODE=PostgreSQL;"
                            + "DATABASE_TO_LOWER=TRUE;DEFAULT_NULL_ORDERING=HIGH;NON_KEYWORDS=MONTH,YEAR,VALUE",
                    "--" + ReadPermModeResolver.PROPERTY + "=shadow")) {
                ToolRegistry registry = context.getBean(ToolRegistry.class);
                ReadPermModeResolver resolver = context.getBean(ReadPermModeResolver.class);
                assertThat(resolver.mode(null)).isEqualTo(ReadPermModeResolver.Mode.SHADOW);
                assertThat(ReflectionTestUtils.getField(registry, "readPermModes"))
                        .as("the application resolver injected into ToolRegistry")
                        .isSameAs(resolver);
                contextGate = context.getBean(ToolReadPermissionGate.class);
                assertThat(ToolInvocationEntry.readPermissionHook())
                        .as("the running context installed its gate").isSameAs(contextGate);
                var invocation = platformRead(registry, context.getBean(WriteGuardService.class));
                assertShadowReplay(invocation);
                context.getEnvironment().getPropertySources().addFirst(new MockPropertySource()
                        .withProperty(ReadPermModeResolver.PROPERTY, "enforce"));
                assertThat(resolver.mode(null)).isEqualTo(ReadPermModeResolver.Mode.ENFORCE);
                assertThatThrownBy(() -> ToolInvocationEntry.replayRead(invocation, "{}"))
                        .isInstanceOfSatisfying(ToolInvocationEntry.Refused.class, refusal ->
                                assertThat(refusal.getReason()).isEqualTo(ToolInvocationEntry.Reason.PERMISSION_DENIED));
            }
            // B668: closing the context must take its gate off the JVM-wide hook (@PreDestroy); otherwise
            // later tests in the same JVM run behind an ENFORCE gate bound to a closed context.
            assertThat(ToolInvocationEntry.readPermissionHook())
                    .as("closed context left its read-permission gate installed").isNotSameAs(contextGate);
        } finally {
            ReadPermShadowLedger.reset();
            // Restore whatever was installed before (e.g. a cached Spring context's gate).
            ToolInvocationEntry.installReadPermissionHook(previousHook);
        }
    }

    private static ToolInvocationEntry.Invocation platformRead(ToolRegistry registry, WriteGuardService writes) {
        var tool = registry.getExecutor("purchase_order_detail").orElseThrow();
        var platform = new AuthenticatedActor(AuthenticatedActorType.PLATFORM_ADMIN, 7L, null, "platform_admin");
        return ToolInvocationEntry.Invocation.of(ToolInvocationEntry.Site.TOOL_DISPATCH_B, tool,
                        ToolCall.of("1", tool.getToolName(), "{}"), Map.of("userId", 7L, ToolRbacGuard.SUBJECT_KEY, platform))
                .readOnly(writes).role(Optional::empty);
    }

    private static void assertShadowReplay(ToolInvocationEntry.Invocation invocation) throws Exception {
        String payload = """
                {"totalAmount":123,"summary":"金额 123 元","exportUrl":"private"}""";
        Logger logger = (Logger) LoggerFactory.getLogger(ToolReadPermissionGate.class);
        var events = new ListAppender<ILoggingEvent>();
        events.start();
        logger.addAppender(events);
        try {
            long before = ReadPermShadowLedger.evaluations();
            assertThat(ToolInvocationEntry.replayRead(invocation, payload)).isEqualTo(payload);
            assertThat(ReadPermShadowLedger.evaluations()).isEqualTo(before + 1);
            assertThat(events.list).extracting(ILoggingEvent::getFormattedMessage)
                    .anySatisfy(line -> assertThat(line).contains("AI_READ_PERM_SHADOW mode=SHADOW",
                            "tool=purchase_order_detail", "decision=WOULD_DENY reason=UNKNOWN_ACTOR"))
                    .anySatisfy(line -> assertThat(line).contains("AI_READ_PERM_SHADOW mode=SHADOW",
                            "tool=purchase_order_detail", "decision=WOULD_STRIP count=3"));
        } finally {
            logger.detachAppender(events);
            events.stop();
        }
    }
}
