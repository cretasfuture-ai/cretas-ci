package com.cretas.aims.i18n;

import com.cretas.aims.controller.NotificationController;
import com.cretas.aims.entity.Notification;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.enums.NotificationType;
import com.cretas.aims.exception.GlobalExceptionHandler;
import com.cretas.aims.repository.NotificationRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.security.AuthenticatedActor;
import com.cretas.aims.security.AuthenticatedActorType;
import com.cretas.aims.security.PriceVisibility;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.PageImpl;
import org.springframework.http.HttpHeaders;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Contract test for B078: GET /api/mobile/{factoryId}/notifications localizes known system
 * notifications and controller error messages under Accept-Language: en-US / it-IT while
 * leaving zh-CN unchanged and never mutating JPA entities.
 */
class NotificationReadLocalizationContractTest {

    private static final String FACTORY = "F006";
    private static final long USER_ID = 42L;

    private NotificationRepository notificationRepository;
    private UserRepository userRepository;
    private MockMvc mvc;
    private AuthenticatedActor actor;

    @BeforeEach
    void setUp() {
        notificationRepository = mock(NotificationRepository.class);
        userRepository = mock(UserRepository.class);
        PriceVisibility priceVisibility = mock(PriceVisibility.class);
        when(priceVisibility.canView(any(), any())).thenReturn(true);
        User user = new User();
        user.setId(USER_ID);
        user.setFactoryId(FACTORY);
        user.setRoleCode("finance_manager");
        user.setIsActive(true);
        when(userRepository.findByIdAndFactoryId(USER_ID, FACTORY)).thenReturn(Optional.of(user));
        when(userRepository.findById(USER_ID)).thenReturn(Optional.of(user));

        NotificationController controller = new NotificationController(notificationRepository, userRepository);
        ReflectionTestUtils.setField(controller, "priceVisibility", priceVisibility);
        FactoryLocaleResolver resolver = new FactoryLocaleResolver(userRepository, null);
        mvc = MockMvcBuilders.standaloneSetup(controller)
                .setControllerAdvice(new GlobalExceptionHandler())
                .addInterceptors(new RequestLocaleInterceptor(resolver))
                .build();
        actor = new AuthenticatedActor(AuthenticatedActorType.FACTORY_USER, USER_ID, FACTORY, "finance_manager");
    }

    private Notification notice(long id, String title, String content) {
        Notification n = new Notification();
        n.setId(id);
        n.setFactoryId(FACTORY);
        n.setUserId(USER_ID);
        n.setType(NotificationType.INFO);
        n.setSource("SYSTEM");
        n.setTitle(title);
        n.setContent(content);
        n.setIsRead(false);
        return n;
    }

    @Test
    void localizesStoredChineseNotificationsForEnglishAndItalianAndKeepsChineseUnchanged() throws Exception {
        Notification payment = notice(1L,
                "[收款提醒] 销售订单 SO-100",
                "订单 SO-100 未结清, 交货日期 2026-12-30. 请跟进客户回款.\n(原定接收岗位 finance_manager 没有人, 已转发给厂长)");
        Notification variance = notice(2L,
                "入库超收提醒 — 猪蹄",
                "采购单 PO-1 入库单 RC-1 存在超收差异。\n品名: 猪蹄\n采购量: 10 kg\n实收量: 12 kg\n差异: +2 kg");
        Notification alert = notice(3L, "[严重] 良率下降", "Line 2 yield below threshold");
        Notification custom = notice(4L, "[自定义] 临时通知", "保留原文不翻译");
        Notification arFail = notice(5L,
                "[严重] 发货应收挂账失败, 需补账",
                "发货单 DN-9 已发货, 但应收未能自动挂账(应挂金额 1280.50)。原因: 期间已关账。请到待补账列表处理, 编号 PEND-9");

        when(notificationRepository.findForUserUnreadFirst(eq(FACTORY), eq(USER_ID), anyString(), any()))
                .thenReturn(new PageImpl<>(List.of(payment, variance, alert, custom, arFail)));

        // zh-CN unchanged
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "zh-CN"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("[收款提醒] 销售订单 SO-100"))
                .andExpect(jsonPath("$.data.content[1].title").value("入库超收提醒 — 猪蹄"))
                .andExpect(jsonPath("$.data.content[2].title").value("[严重] 良率下降"))
                .andExpect(jsonPath("$.data.content[3].title").value("[自定义] 临时通知"));

        // en-US localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "en-US"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("[Payment reminder] Sales order SO-100"))
                .andExpect(jsonPath("$.data.content[0].content").value(
                        "Order SO-100 is not fully settled; delivery date 2026-12-30. Please follow up with the customer for payment.\n"
                                + "(The intended recipient role finance_manager has no members; forwarded to the factory manager)"))
                .andExpect(jsonPath("$.data.content[1].title").value("Goods receipt over-receipt alert — 猪蹄"))
                .andExpect(jsonPath("$.data.content[2].title").value("[Critical] Yield drop"))
                .andExpect(jsonPath("$.data.content[2].content").value("Line 2 yield below threshold"))
                .andExpect(jsonPath("$.data.content[3].title").value("[自定义] 临时通知"))
                .andExpect(jsonPath("$.data.content[4].title").value("[Critical] Receivable posting for shipment failed, manual posting needed"));

        // it-IT localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "it-IT"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("[Promemoria incasso] Ordine di vendita SO-100"))
                .andExpect(jsonPath("$.data.content[2].title").value("[Critico] Calo della resa"))
                .andExpect(jsonPath("$.data.content[3].title").value("[自定义] 临时通知"));

        // Stored entity must remain untouched
        assertThat(payment.getTitle()).isEqualTo("[收款提醒] 销售订单 SO-100");
        assertThat(variance.getTitle()).isEqualTo("入库超收提醒 — 猪蹄");
        assertThat(alert.getTitle()).isEqualTo("[严重] 良率下降");
    }

    @Test
    void localizesHiddenMaskSentinelAndControllerErrorMessages() throws Exception {
        PriceVisibility denyAll = mock(PriceVisibility.class);
        when(denyAll.canView(any(), any())).thenReturn(false);
        NotificationController controller = new NotificationController(notificationRepository, userRepository);
        ReflectionTestUtils.setField(controller, "priceVisibility", denyAll);
        FactoryLocaleResolver resolver = new FactoryLocaleResolver(userRepository, null);
        MockMvc restrictedMvc = MockMvcBuilders.standaloneSetup(controller)
                .setControllerAdvice(new GlobalExceptionHandler())
                .addInterceptors(new RequestLocaleInterceptor(resolver))
                .build();

        Notification masked = notice(9L,
                "入库超收提醒 — 猪蹄",
                "采购单 PO-1 金额 ¥500.00");
        when(notificationRepository.findForUserUnreadFirst(eq(FACTORY), eq(USER_ID), anyString(), any()))
                .thenReturn(new PageImpl<>(List.of(masked)));

        restrictedMvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "en-US"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].content").value("采购单 PO-1 金额 Hidden by permissions"));

        restrictedMvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .param("userId", "999")
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "en-US"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.message").value("You can only view your own notifications"));

        restrictedMvc.perform(get("/api/mobile/{factoryId}/notifications/{id}", FACTORY, 777L)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "it-IT"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.message").value("Notifica non trovata: 777"));

        restrictedMvc.perform(get("/api/mobile/{factoryId}/notifications/{id}", FACTORY, 777L)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "zh-CN"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.message").value("通知不存在: 777"));
    }

    @Test
    void localizesQualityFailAlertBodyAndEmbeddedWorkflowBomErrors() throws Exception {
        Notification qcFail = notice(9219L,
                "[严重] 质量不达标",
                "质检不合格 — 批次ID: 16082, 合格率: 50.0%, 不合格数: 5");
        Notification shortagePkg = notice(9209L,
                "缺料分析失败",
                "销售单 SO-9209 缺料分析异常, 请排查: 成品尚未配置任何包材关系");
        Notification shortageNetContent = notice(9210L,
                "Shortage analysis failed",
                "Shortage analysis for sales order SO-9210 failed, please investigate: SKU 未配置有效净含量，不能创建或激活 BOM");

        when(notificationRepository.findForUserUnreadFirst(eq(FACTORY), eq(USER_ID), anyString(), any()))
                .thenReturn(new PageImpl<>(List.of(qcFail, shortagePkg, shortageNetContent)));

        // zh-CN untouched
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "zh-CN"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].content").value("质检不合格 — 批次ID: 16082, 合格率: 50.0%, 不合格数: 5"))
                .andExpect(jsonPath("$.data.content[1].content").value("销售单 SO-9209 缺料分析异常, 请排查: 成品尚未配置任何包材关系"))
                .andExpect(jsonPath("$.data.content[2].content").value(
                        "Shortage analysis for sales order SO-9210 failed, please investigate: SKU 未配置有效净含量，不能创建或激活 BOM"));

        // en-US localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "en-US"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("[Critical] Quality below standard"))
                .andExpect(jsonPath("$.data.content[0].content").value(
                        "Quality inspection failed — Batch ID: 16082, pass rate: 50.0%, failed count: 5"))
                .andExpect(jsonPath("$.data.content[1].title").value("Shortage analysis failed"))
                .andExpect(jsonPath("$.data.content[1].content").value(
                        "Shortage analysis for sales order SO-9209 failed, please investigate: No packaging materials are configured for this finished product yet."))
                .andExpect(jsonPath("$.data.content[2].content").value(
                        "Shortage analysis for sales order SO-9210 failed, please investigate: This SKU does not have a valid net content configured, so a BOM cannot be created or activated."));

        // it-IT localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "it-IT"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("[Critico] Qualità non conforme"))
                .andExpect(jsonPath("$.data.content[0].content").value(
                        "Controllo qualità non conforme — ID lotto: 16082, tasso di conformità: 50.0%, non conformi: 5"))
                .andExpect(jsonPath("$.data.content[1].title").value("Analisi della carenza non riuscita"))
                .andExpect(jsonPath("$.data.content[1].content").value(
                        "L'analisi della carenza per l'ordine di vendita SO-9209 è fallita, verificare: Nessun materiale di imballaggio è ancora configurato per questo prodotto finito."))
                .andExpect(jsonPath("$.data.content[2].content").value(
                        "Shortage analysis for sales order SO-9210 failed, please investigate: Questo SKU non ha un contenuto netto valido configurato; impossibile creare o attivare una distinta base."));
    }

    @Test
    void localizesWave5BomActiveRecipeWorkflowBomParameterizedBomAndMetricAlertBodies() throws Exception {
        Notification activeRecipe = notice(9209L,
                "缺料分析失败",
                "销售单 SO-9209 缺料分析异常, 请排查: 产品尚无已激活的新版 BOM 配方: PT-1");
        Notification workflowBom = notice(9211L,
                "缺料分析失败",
                "销售单 SO-9211 缺料分析异常, 请排查: 成品产出 Cell cell-fg-1 尚未配置并激活新版 BOM 配方: SKU-1");
        Notification outputMissing = notice(9212L,
                "缺料分析失败",
                "销售单 SO-9212 缺料分析异常, 请排查: 产出「卤猪蹄」缺少生效配方");
        Notification metricAlert = notice(9220L,
                "[警告] 良率下降",
                "良率当前值 68.50 低于阈值 80.00");
        Notification deviationAlert = notice(9221L,
                "[严重] 成本飙升",
                "单位成本当前值 25.00 高于基线 20.00，偏差 25.0%（阈值 15.0%）");
        Notification anomalyAlert = notice(9222L,
                "[提示] 生产异常",
                "未知指标异常: 当前值 9.00");

        when(notificationRepository.findForUserUnreadFirst(eq(FACTORY), eq(USER_ID), anyString(), any()))
                .thenReturn(new PageImpl<>(List.of(activeRecipe, workflowBom, outputMissing, metricAlert, deviationAlert, anomalyAlert)));

        // zh-CN untouched
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "zh-CN"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].content").value("销售单 SO-9209 缺料分析异常, 请排查: 产品尚无已激活的新版 BOM 配方: PT-1"))
                .andExpect(jsonPath("$.data.content[1].content").value("销售单 SO-9211 缺料分析异常, 请排查: 成品产出 Cell cell-fg-1 尚未配置并激活新版 BOM 配方: SKU-1"))
                .andExpect(jsonPath("$.data.content[2].content").value("销售单 SO-9212 缺料分析异常, 请排查: 产出「卤猪蹄」缺少生效配方"))
                .andExpect(jsonPath("$.data.content[3].content").value("良率当前值 68.50 低于阈值 80.00"))
                .andExpect(jsonPath("$.data.content[4].content").value("单位成本当前值 25.00 高于基线 20.00，偏差 25.0%（阈值 15.0%）"))
                .andExpect(jsonPath("$.data.content[5].content").value("未知指标异常: 当前值 9.00"));

        // en-US localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "en-US"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].content").value(
                        "Shortage analysis for sales order SO-9209 failed, please investigate: No active new-version BOM recipe exists for this product: PT-1"))
                .andExpect(jsonPath("$.data.content[1].content").value(
                        "Shortage analysis for sales order SO-9211 failed, please investigate: Finished output Cell cell-fg-1 does not have an active new-version BOM recipe configured: SKU-1"))
                .andExpect(jsonPath("$.data.content[2].content").value(
                        "Shortage analysis for sales order SO-9212 failed, please investigate: Output “卤猪蹄” has no active recipe."))
                .andExpect(jsonPath("$.data.content[3].content").value(
                        "Yield rate current value 68.50 is below threshold 80.00"))
                .andExpect(jsonPath("$.data.content[4].content").value(
                        "Unit cost current value 25.00 is above baseline 20.00, deviation 25.0% (threshold 15.0%)"))
                .andExpect(jsonPath("$.data.content[5].content").value(
                        "Unknown metric anomaly: current value 9.00"));

        // it-IT localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "it-IT"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].content").value(
                        "L'analisi della carenza per l'ordine di vendita SO-9209 è fallita, verificare: Nessuna distinta base attiva disponibile per questo prodotto: PT-1"))
                .andExpect(jsonPath("$.data.content[1].content").value(
                        "L'analisi della carenza per l'ordine di vendita SO-9211 è fallita, verificare: Il nodo di prodotto finito Cell cell-fg-1 non ha ancora una distinta base attiva configurata: SKU-1"))
                .andExpect(jsonPath("$.data.content[2].content").value(
                        "L'analisi della carenza per l'ordine di vendita SO-9212 è fallita, verificare: Il prodotto in uscita «卤猪蹄» non ha una ricetta attiva."))
                .andExpect(jsonPath("$.data.content[3].content").value(
                        "Tasso di resa: valore attuale 68.50 inferiore alla soglia 80.00"))
                .andExpect(jsonPath("$.data.content[4].content").value(
                        "Costo unitario: valore attuale 25.00 superiore al valore di riferimento 20.00, scostamento 25.0% (soglia 15.0%)"))
                .andExpect(jsonPath("$.data.content[5].content").value(
                        "Anomalia Metrica sconosciuta: valore attuale 9.00"));
    }

    @Test
    void localizesBomExpansionExceptionMessageUnderAcceptLanguageContext() {
        assertThat(ErrorMessages.textIn("zh-CN", "bom.activeRecipeRequired"))
                .isEqualTo("产品尚无已激活的新版 BOM 配方");
        assertThat(ErrorMessages.textIn("en-US", "bom.activeRecipeRequired"))
                .isEqualTo("No active new-version BOM recipe exists for this product");
        assertThat(ErrorMessages.textIn("it-IT", "bom.activeRecipeRequired"))
                .isEqualTo("Nessuna distinta base attiva disponibile per questo prodotto");
        assertThat(ErrorMessages.textIn("en-US", "bom.workflowBomRequired", "node", "cell-fg-1"))
                .isEqualTo("Finished output Cell cell-fg-1 does not have an active new-version BOM recipe configured");
        assertThat(ErrorMessages.textIn("it-IT", "bom.workflowBomRequired", "node", "cell-fg-1"))
                .isEqualTo("Il nodo di prodotto finito Cell cell-fg-1 non ha ancora una distinta base attiva configurata");
    }

    @Test
    void localizesLowCompletionProbabilityUrgentAlert() throws Exception {
        Notification lowProb = notice(9301L,
                "紧急告警 - 完成概率过低",
                "计划 PLAN-20261228-01 完成概率仅 40%，建议调整资源或延期");
        lowProb.setType(NotificationType.ALERT);
        lowProb.setSource("AUTO_SCHEDULING");

        when(notificationRepository.findForUserUnreadFirst(eq(FACTORY), eq(USER_ID), anyString(), any()))
                .thenReturn(new PageImpl<>(List.of(lowProb)));

        // zh-CN unchanged
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "zh-CN"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("紧急告警 - 完成概率过低"))
                .andExpect(jsonPath("$.data.content[0].content").value("计划 PLAN-20261228-01 完成概率仅 40%，建议调整资源或延期"));

        // en-US localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "en-US"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("Urgent alert - low completion probability"))
                .andExpect(jsonPath("$.data.content[0].content").value(
                        "Plan PLAN-20261228-01 completion probability is only 40%; consider adjusting resources or rescheduling"));

        // it-IT localized
        mvc.perform(get("/api/mobile/{factoryId}/notifications", FACTORY)
                        .requestAttr(AuthenticatedActor.REQUEST_ATTRIBUTE, actor)
                        .header(HttpHeaders.ACCEPT_LANGUAGE, "it-IT"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.content[0].title").value("Avviso urgente - bassa probabilità di completamento"))
                .andExpect(jsonPath("$.data.content[0].content").value(
                        "La probabilità di completamento del piano PLAN-20261228-01 è solo del 40%; valutare di adeguare le risorse o riprogrammare"));

        // Stored entity must remain untouched
        assertThat(lowProb.getTitle()).isEqualTo("紧急告警 - 完成概率过低");
        assertThat(lowProb.getContent()).isEqualTo("计划 PLAN-20261228-01 完成概率仅 40%，建议调整资源或延期");
    }
    @Test
    void shortReceipt9125LocalizesEveryUnitWithoutChangingStoredText() {
        for (String lang : List.of("en-US", "it-IT", "zh-CN")) {
            try (var ignored = RequestLocaleContext.bind(lang)) {
                for (String original : List.of("zh-CN", lang)) {
                    String key = "purchase.variance.under";
                    String title = OutputMessages.render("notification", original, key + ".title", "PO", "GR", "Milk");
                    String body = OutputMessages.render("notification", original, key + ".body",
                            "PO", "GR", "Milk", "10", "箱", "7", "-", "3");
                    var stored = notice(9125L, title, body);
                    var result = NotificationReadLocalizer.localize(List.of(stored)).getFirst();
                    assertThat(stored.getContent()).isEqualTo(body);
                    if ("zh-CN".equals(lang)) {
                        assertThat(result).isSameAs(stored);
                    } else {
                        String unit = lang.equals("en-US") ? "cases" : "casse";
                        assertThat(result.getTitle() + result.getContent()).doesNotContainPattern("\\p{IsHan}")
                                .contains("10 " + unit, "7 " + unit, "-3 " + unit);
                    }
                }
                for (String unit : "箱 袋 盒 桶 瓶 件 斤 公斤 吨 克 千克 升 毫升 包 支 个 张 米 套".split(" ")) {
                    String localized = NotificationReadLocalizer.localizeUnit(unit, lang);
                    if ("zh-CN".equals(lang)) assertThat(localized).isEqualTo(unit);
                    else assertThat(localized).isNotBlank().doesNotContainPattern("\\p{IsHan}");
                }
            }
        }
    }
}
