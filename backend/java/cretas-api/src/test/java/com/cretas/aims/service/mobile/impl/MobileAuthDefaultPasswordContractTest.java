package com.cretas.aims.service.mobile.impl;

import com.cretas.aims.dto.MobileDTO;
import com.cretas.aims.entity.Factory;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.enums.FactoryType;
import com.cretas.aims.mapper.UserMapper;
import com.cretas.aims.repository.PlatformAdminRepository;
import com.cretas.aims.repository.SessionRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.WhitelistRepository;
import com.cretas.aims.service.PermissionService;
import com.cretas.aims.service.TempTokenService;
import com.cretas.aims.service.TokenBlacklistService;
import com.cretas.aims.service.mobile.MobileDeviceService;
import com.cretas.aims.utils.JwtUtil;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.mockito.junit.jupiter.MockitoSettings;
import org.mockito.quality.Strictness;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
@MockitoSettings(strictness = Strictness.LENIENT)
class MobileAuthDefaultPasswordContractTest {

    @Mock private UserRepository userRepository;
    @Mock private SessionRepository sessionRepository;
    @Mock private PlatformAdminRepository platformAdminRepository;
    @Mock private WhitelistRepository whitelistRepository;
    @Mock private PasswordEncoder passwordEncoder;
    @Mock private JwtUtil jwtUtil;
    @Mock private UserMapper userMapper;
    @Mock private TempTokenService tempTokenService;
    @Mock private TokenBlacklistService tokenBlacklistService;
    @Mock private MobileDeviceService mobileDeviceService;
    @Mock private PermissionService permissionService;

    private MobileAuthServiceImpl service;

    @BeforeEach
    void setUp() {
        service = new MobileAuthServiceImpl(
                userRepository, sessionRepository, platformAdminRepository, whitelistRepository,
                passwordEncoder, jwtUtil, userMapper, tempTokenService, tokenBlacklistService,
                mobileDeviceService, permissionService);
        when(platformAdminRepository.findByUsername(anyString())).thenReturn(Optional.empty());
        when(jwtUtil.generateToken(anyLong(), anyString(), anyString(), anyString(), any())).thenReturn("jwt-token");
        when(jwtUtil.generateRefreshToken(anyString(), any())).thenReturn("refresh-token");
        when(permissionService.resolveModuleLevels(any(User.class))).thenReturn(Map.of("dashboard", "r"));
    }

    private User buildUser(String username, String hash) {
        Factory factory = new Factory();
        factory.setId("F006");
        factory.setName("六膳门");
        factory.setType(FactoryType.FACTORY);
        factory.setIsActive(true);

        User user = new User();
        user.setId(1821L);
        user.setFactoryId("F006");
        user.setUsername(username);
        user.setPasswordHash(hash);
        user.setFullName("测试员工");
        user.setRoleCode("viewer");
        user.setIsActive(true);
        user.setFactory(factory);
        return user;
    }

    @Test
    void unifiedLoginMarksUsingDefaultPasswordWhenInitialPasswordMatches() {
        User user = buildUser("qa_def", "$2a$default");
        when(userRepository.findAllByUsername("qa_def")).thenReturn(List.of(user));
        when(userRepository.findByFactoryIdAndUsername("F006", "qa_def")).thenReturn(Optional.of(user));
        when(passwordEncoder.matches("123456", "$2a$default")).thenReturn(true);

        MobileDTO.LoginRequest req = new MobileDTO.LoginRequest();
        req.setUsername("qa_def");
        req.setPassword("123456");

        MobileDTO.LoginResponse resp = service.unifiedLogin(req);
        assertThat(resp.getUsingDefaultPassword()).isTrue();
    }

    @Test
    void unifiedLoginDoesNotMarkUsingDefaultPasswordForCustomPassword() {
        User user = buildUser("qa_cst", "$2a$custom");
        when(userRepository.findAllByUsername("qa_cst")).thenReturn(List.of(user));
        when(userRepository.findByFactoryIdAndUsername("F006", "qa_cst")).thenReturn(Optional.of(user));
        when(passwordEncoder.matches("CustomPass@2026", "$2a$custom")).thenReturn(true);

        MobileDTO.LoginRequest req = new MobileDTO.LoginRequest();
        req.setUsername("qa_cst");
        req.setPassword("CustomPass@2026");

        MobileDTO.LoginResponse resp = service.unifiedLogin(req);
        assertThat(resp.getUsingDefaultPassword()).isFalse();
    }
}
