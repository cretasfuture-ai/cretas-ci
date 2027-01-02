package com.cretas.aims.ai.tool.impl.finance;

import com.cretas.aims.client.PythonServiceCircuitBreaker;
import com.cretas.aims.client.PythonSmartBIClient;
import com.cretas.aims.config.smartbi.PythonSmartBIConfig;
import com.cretas.aims.i18n.RequestLocaleContext;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import okhttp3.OkHttpClient;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import okhttp3.mockwebserver.RecordedRequest;
import okio.Buffer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import java.io.IOException;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Base64;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class FinancePptExportToolContractTest {

    private final ObjectMapper mapper = new ObjectMapper();
    private MockWebServer server;

    @AfterEach
    void tearDown() throws IOException {
        if (server != null) {
            server.shutdown();
        }
    }

    @ParameterizedTest
    @CsvSource({
            "zh-CN,PPT导出成功,白垩纪科技,财务分析报告_2027年2-3月.pptx,%E8%B4%A2%E5%8A%A1%E5%88%86%E6%9E%90%E6%8A%A5%E5%91%8A_2027%E5%B9%B42-3%E6%9C%88.pptx",
            "en-US,PPT exported successfully.,Cretas,financial-analysis-report_2027-02-03.pptx,financial-analysis-report_2027-02-03.pptx",
            "it-IT,PPT esportato con successo.,Cretas,relazione-analisi-finanziaria_2027-02-03.pptx,relazione-analisi-finanziaria_2027-02-03.pptx"
    })
    void exportsBinaryPptxAndForwardsRequestLocale(
            String locale, String expectedMsg, String expectedCompany, String expectedFile, String encodedFile) throws Exception {
        byte[] pptBytes = "PK\u0003\u0004dummy-pptx-bytes".getBytes(StandardCharsets.ISO_8859_1);
        server = new MockWebServer();
        server.start();
        Buffer body = new Buffer().write(pptBytes);
        server.enqueue(new MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "application/vnd.openxmlformats-officedocument.presentationml.presentation")
                .setHeader("Content-Disposition",
                        "attachment; filename=\"report.pptx\"; filename*=UTF-8''" + encodedFile)
                .setBody(body));

        FinancePptExportTool tool = newTool(server);
        Map<String, Object> params = Map.of("chart_images", Map.of("one", "data:image/png;base64,AA=="));

        Map<String, Object> result;
        try (var ignored = RequestLocaleContext.bind(locale)) {
            result = tool.doExecute("F006", params, Map.of());
        }

        assertThat(result.get("message")).isEqualTo(expectedMsg);
        if (!"zh-CN".equals(locale)) {
            assertThat(String.valueOf(result.get("message"))).doesNotContainPattern("\\p{IsHan}");
        }
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) result.get("data");
        assertThat(data).isNotNull();
        assertThat(data.get("success")).isEqualTo(true);
        assertThat(data.get("filename")).isEqualTo(expectedFile);
        assertThat(data.get("sizeBytes")).isEqualTo(pptBytes.length);
        assertThat(Base64.getDecoder().decode(String.valueOf(data.get("pptxBase64")))).isEqualTo(pptBytes);

        RecordedRequest recorded = server.takeRequest();
        assertThat(recorded.getPath()).isEqualTo("/api/smartbi/financial-dashboard/export-ppt");
        assertThat(recorded.getHeader("Accept-Language")).isEqualTo(locale);
        assertThat(recorded.getHeader("X-Factory-Id")).isEqualTo("F006");
        JsonNode sent = mapper.readTree(recorded.getBody().readUtf8());
        assertThat(sent.path("company_name").asText()).isEqualTo(expectedCompany);
        if (!"zh-CN".equals(locale)) {
            assertThat(sent.path("company_name").asText()).doesNotContainPattern("\\p{IsHan}");
        }
    }

    @ParameterizedTest
    @CsvSource({
            "zh-CN,PPT导出失败：内部错误,内部错误",
            "en-US,PPT export failed: Export failed,Export failed",
            "it-IT,Esportazione PPT non riuscita: Errore esportazione,Errore esportazione"
    })
    void handlesLocalizedJsonFailurePayload(String locale, String expectedMsg, String pythonError) throws Exception {
        server = new MockWebServer();
        server.start();
        server.enqueue(new MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "application/json")
                .setBody(mapper.writeValueAsString(Map.of("success", false, "error", pythonError))));

        FinancePptExportTool tool = newTool(server);
        Map<String, Object> params = Map.of("chart_images", Map.of("one", "data:image/png;base64,AA=="));

        Map<String, Object> result;
        try (var ignored = RequestLocaleContext.bind(locale)) {
            result = tool.doExecute("F006", params, Map.of());
        }

        assertThat(result.get("message")).isEqualTo(expectedMsg);
        if (!"zh-CN".equals(locale)) {
            assertThat(String.valueOf(result.get("message"))).doesNotContainPattern("\\p{IsHan}");
        }
    }

    @Test
    void handlesUnavailableServiceAcrossAllLocales() throws Exception {
        server = new MockWebServer();
        server.start();
        for (List<String> row : List.of(
                List.of("zh-CN", "PPT导出失败：Python服务不可用"),
                List.of("en-US", "PPT export failed: Python service unavailable."),
                List.of("it-IT", "Esportazione PPT non riuscita: servizio Python non disponibile."))) {
            server.enqueue(new MockResponse().setResponseCode(503).setBody("unavailable"));
            FinancePptExportTool tool = newTool(server);
            Map<String, Object> params = Map.of("chart_images", Map.of("one", "data:image/png;base64,AA=="));
            Map<String, Object> result;
            try (var ignored = RequestLocaleContext.bind(row.get(0))) {
                result = tool.doExecute("F006", params, Map.of());
            }
            assertThat(result.get("message")).isEqualTo(row.get(1));
            assertThat(result.get("data")).isNull();
        }
    }

    private FinancePptExportTool newTool(MockWebServer mockServer) throws Exception {
        PythonSmartBIConfig config = new PythonSmartBIConfig();
        config.setEnabled(true);
        config.setUrl(mockServer.url("/").newBuilder().host("127.0.0.1").build().toString());
        config.setConnectTimeout(1000);
        config.setTimeout(3000);
        config.setMaxRetries(0);
        PythonServiceCircuitBreaker breaker = new PythonServiceCircuitBreaker();
        for (Map.Entry<String, Object> e : Map.<String, Object>of(
                "failureThreshold", 100,
                "openDurationMs", 100L,
                "halfOpenMaxCalls", 2,
                "successThresholdInHalfOpen", 2).entrySet()) {
            Field f = PythonServiceCircuitBreaker.class.getDeclaredField(e.getKey());
            f.setAccessible(true);
            f.set(breaker, e.getValue());
        }
        PythonSmartBIClient client = new PythonSmartBIClient(
                config,
                new OkHttpClient.Builder().callTimeout(Duration.ofSeconds(5)).build(),
                mapper,
                breaker,
                "test-secret");
        FinancePptExportTool tool = new FinancePptExportTool();
        Field clientField = FinancePptExportTool.class.getDeclaredField("pythonClient");
        clientField.setAccessible(true);
        clientField.set(tool, client);
        return tool;
    }
}
