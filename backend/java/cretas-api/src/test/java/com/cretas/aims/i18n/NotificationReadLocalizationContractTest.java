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
}
