package com.cretas.aims.ai.tool;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.AppenderBase;
import com.cretas.aims.ai.tool.impl.decoration.HomeLayoutGenerateTool;
import com.cretas.aims.ai.tool.impl.decoration.HomeLayoutUpdateTool;
import com.cretas.aims.ai.tool.impl.material.MaterialBatchCreateTool;
import com.cretas.aims.ai.tool.impl.pagedesign.PageComponentAddTool;
import com.cretas.aims.ai.tool.impl.pagedesign.PageDataBindTool;
import com.cretas.aims.ai.tool.impl.pagedesign.PageGenerateTool;
import com.cretas.aims.ai.tool.impl.pagedesign.PageStyleUpdateTool;
import com.cretas.aims.ai.tool.impl.system.UnsupportedCapabilityTool;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import org.slf4j.LoggerFactory;

import java.util.Map;
import java.util.stream.Stream;

import static com.cretas.aims.utils.IntentLogPrivacy.intentInputSummary;
import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertThrows;

class IntentToolLogPrivacyContractTest {
    static Stream<AbstractBusinessTool> tools() {
        return Stream.of(
                new HomeLayoutGenerateTool(),
                new HomeLayoutUpdateTool(),
                new MaterialBatchCreateTool(),
                new PageComponentAddTool(),
                new PageDataBindTool(),
                new PageGenerateTool(),
                new PageStyleUpdateTool(),
                new UnsupportedCapabilityTool());
    }

    // Stop at the entry log, before a tool can invoke a model or write business data.
    private static final class EntryLogged extends Error {
        EntryLogged(String line) {
            super(line);
        }
    }

    @ParameterizedTest
    @MethodSource("tools")
    void entryLogsOnlyFingerprint(AbstractBusinessTool tool) {
        String input = "青瓷星河八四七独特问题请帮忙看看";
        Logger logger = (Logger) LoggerFactory.getLogger(tool.getClass());
        AppenderBase<ILoggingEvent> capture = new AppenderBase<>() {
            @Override
            protected void append(ILoggingEvent event) {
                throw new EntryLogged(event.getFormattedMessage());
            }
        };
        Level previous = logger.getLevel();
        capture.start();
        logger.addAppender(capture);
        try {
            logger.setLevel(Level.INFO);
            EntryLogged log = assertThrows(EntryLogged.class, () -> tool.doExecute("TEST",
                    Map.of("userInput", input, "question", input), Map.of("userId", 1L)));
            assertThat(log.getMessage()).doesNotContain("青瓷星河").contains(intentInputSummary(input));
        } finally {
            logger.detachAppender(capture);
            logger.setLevel(previous);
            capture.stop();
        }
    }
}
