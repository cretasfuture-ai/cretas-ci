import React, { useState, useEffect } from 'react';
import { View, StyleSheet, ScrollView, Alert, TouchableOpacity } from 'react-native';
import { Text, Avatar, List, Divider, Portal, Dialog, TextInput, ActivityIndicator, Chip } from 'react-native-paper';
import { useTranslation } from 'react-i18next';
import { useAuthStore } from '../../store/authStore';
import { useNavigation, CommonActions } from '@react-navigation/native';
import { useLanguageStore, LANGUAGE_NAMES } from '../../store/languageStore';
import { localeOptions } from '../../i18n/locales';
import { userApiClient } from '../../services/api/userApiClient';
import { platformAPI } from '../../services/api/platformApiClient';
import { NeoCard, NeoButton, ScreenWrapper, StatusBadge } from '../../components/ui';
import { appAlert } from '../../components/ui/AppDialog';
import { theme } from '../../theme';
import { logger } from '../../utils/logger';
import { handleError } from '../../utils/errorHandler';
import { useFactoryFeatureStore } from '../../store/factoryFeatureStore';
import { ROLE_METADATA } from '../../types/auth';

// 创建ProfileScreen专用logger
const profileLogger = logger.createContextLogger('ProfileScreen');

export default function ProfileScreen() {
  const { t } = useTranslation('profile');
  const { user, logout, getUserRole } = useAuthStore();
  const navigation = useNavigation();
  const { language, setLanguage } = useLanguageStore();
  const { isScreenEnabled } = useFactoryFeatureStore();

  const [languageDialogVisible, setLanguageDialogVisible] = useState(false);
  const [passwordDialogVisible, setPasswordDialogVisible] = useState(false);
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [changingPassword, setChangingPassword] = useState(false);
  const [showPasswords, setShowPasswords] = useState({ old: false, new: false, confirm: false });

  // 统计数据状态
  const [stats, setStats] = useState({
    totalFactories: 0,
    totalUsers: 0,
    totalBatches: 0,
    completedBatches: 0,
    aiUsageThisWeek: 0,
    todayProduction: 0,
  });
  const [loadingStats, setLoadingStats] = useState(false);

  const isPlatformAdmin = user?.userType === 'platform';

  // 加载统计数据
  useEffect(() => {
    loadStatistics();
  }, []);

  const loadStatistics = async () => {
    if (!isPlatformAdmin) return; // 目前仅为平台管理员加载统计

    setLoadingStats(true);
    try {
      profileLogger.debug('加载个人中心统计数据');
      const response = await platformAPI.getPlatformStatistics();

      if (response.success && response.data) {
        const data = response.data;
        const newStats = {
          totalFactories: data.totalFactories || 0,
          totalUsers: data.totalUsers || 0,
          totalBatches: data.totalBatches || 0,
          completedBatches: 0, // 后端暂未返回此字段
          aiUsageThisWeek: data.totalAIRequests || 0,
          todayProduction: 0, // 后端暂未返回此字段
        };
        setStats(newStats);
        profileLogger.info('个人中心统计数据加载成功', { stats: newStats });
      }
    } catch (error) {
      profileLogger.error('加载统计数据失败', error as Error);
      // 静默失败，不影响个人中心其他功能
    } finally {
      setLoadingStats(false);
    }
  };

  const validatePassword = () => {
    if (!oldPassword || !newPassword || !confirmPassword) return { valid: false, message: t('sharedProfile.fillAllFields') };
    if (newPassword.length < 6) return { valid: false, message: t('sharedProfile.minLength') };
    if (newPassword === oldPassword) return { valid: false, message: t('sharedProfile.samePassword') };
    if (newPassword !== confirmPassword) return { valid: false, message: t('sharedProfile.mismatch') };
    if (!(/[A-Za-z]/.test(newPassword) && /[0-9]/.test(newPassword))) return { valid: false, message: t('sharedProfile.needLetterAndDigit') };
    return { valid: true };
  };

  const handleChangePassword = async () => {
    const validation = validatePassword();
    if (!validation.valid) return Alert.alert(t('sharedProfile.validationFailed'), validation.message);

    try {
      setChangingPassword(true);
      const userId = user?.id;
      if (!userId) throw new Error('用户ID不存在');
      
      await userApiClient.changePassword(typeof userId === 'string' ? parseInt(userId, 10) : userId, { oldPassword, newPassword });

      setOldPassword(''); setNewPassword(''); setConfirmPassword('');
      setPasswordDialogVisible(false);
      Alert.alert(t('sharedProfile.passwordChangedTitle'), t('sharedProfile.passwordChangedMsg'));
    } catch (error) {
      handleError(error, {
        title: t('sharedProfile.passwordChangeFailed'),
        customMessage: t('sharedProfile.checkOldPassword'),
      });
    } finally {
      setChangingPassword(false);
    }
  };

  const handleLogout = () => {
    const doLogout = () => {
      logout();
      navigation.dispatch(
        CommonActions.reset({
          index: 0,
          routes: [{ name: 'Auth' }],
        })
      );
    };

    // Rule 2: 退出弹窗带账号上下文，让用户确认退出的是哪个账号
    const accountLabel = user?.fullName || user?.username
      ? `${displayName}（${getRoleName(roleCode)}）`
      : `@${user?.username ?? ''}`;
    const confirmMessage = t('sharedProfile.logoutConfirm', { account: accountLabel });

    // 2026-10-07: 不再走 Platform.OS === 'web' → window.confirm / Alert.alert。
    // Expo Web 上 Alert.alert 是 no-op, window.confirm 在内置浏览器 / 自动化 / iframe 里会被静默吞掉
    // (点「退出登录」没反应, 2026-10-06 真机); appAlert 用 RN <Modal> 渲染, web 与原生行为一致。
    appAlert(t('sharedProfile.logout'), confirmMessage, [
      { text: t('sharedProfile.cancel'), style: 'cancel' },
      { text: t('sharedProfile.confirmExit'), style: 'destructive', onPress: doLogout }
    ]);
  };

  const displayName = user?.fullName || user?.username || t('sharedProfile.unknownUser');
  // A1 defensive fix: derive roleCode via the established Zustand getter getUserRole()
  // instead of reading user?.factoryUser?.role directly. This is consistent with how
  // other screens (e.g. YieldStepReportScreen) obtain the role, and is robust against
  // persisted-user-shape edge cases (e.g. platform vs factory discriminated union).
  const roleCode = getUserRole();
  // A1: operators see only user-facing items; dev/admin tools are hidden.
  const isOperator = roleCode === 'operator' || roleCode === 'yield_operator';

  const getRoleName = (role: string | undefined | null) => {
    const fallback = ROLE_METADATA[role ?? '']?.displayName || '未知角色';
    if (!role) return fallback;
    return t(`home:roles.${role.replace(/_([a-z])/g, (_m, c: string) => c.toUpperCase())}`, { defaultValue: fallback });
  };

  return (
    <ScreenWrapper edges={['top']} backgroundColor={theme.colors.background}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.header}>
            <Text style={styles.headerTitle}>{t('sharedProfile.title')}</Text>
        </View>

        {/* Profile Card */}
        <NeoCard style={styles.profileCard} padding="l">
            <View style={styles.profileHeader}>
                <Avatar.Text size={72} label={displayName.substring(0, 2)} style={styles.avatar} labelStyle={styles.avatarLabel} />
                <View style={styles.profileInfo}>
                    <Text style={styles.displayName}>{displayName}</Text>
                    <Text style={styles.username}>@{user?.username}</Text>
                    <View style={styles.badges}>
                        <StatusBadge status={isPlatformAdmin ? t('sharedProfile.platformAdmin') : t('sharedProfile.factoryUser')} variant={isPlatformAdmin ? 'info' : 'success'} />
                        <StatusBadge status={getRoleName(roleCode)} variant="warning" />
                    </View>
                </View>
            </View>
        </NeoCard>

        {/* 统计数据卡片（仅平台管理员） */}
        {isPlatformAdmin && (
          <NeoCard style={styles.card} padding="m">
            <View style={styles.statsHeader}>
              <Text style={styles.sectionTitle}>{t('sharedProfile.dataOverview')}</Text>
              {loadingStats && <ActivityIndicator size="small" color={theme.colors.primary} />}
            </View>
            <View style={styles.statsGrid}>
              <View style={styles.statBox}>
                <Text style={[styles.statValue, { color: '#2196F3' }]}>{stats.totalFactories}</Text>
                <Text style={styles.statLabel}>{t('sharedProfile.factories')}</Text>
              </View>
              <View style={styles.statBox}>
                <Text style={[styles.statValue, { color: '#4CAF50' }]}>{stats.totalUsers}</Text>
                <Text style={styles.statLabel}>{t('sharedProfile.users')}</Text>
              </View>
              <View style={styles.statBox}>
                <Text style={[styles.statValue, { color: '#FF9800' }]}>{stats.totalBatches}</Text>
                <Text style={styles.statLabel}>{t('sharedProfile.totalBatches')}</Text>
              </View>
            </View>
            <Divider style={styles.divider} />
            <View style={styles.statsGrid}>
              <View style={styles.statBox}>
                <Text style={[styles.statValue, { color: '#9C27B0' }]}>{stats.aiUsageThisWeek}</Text>
                <Text style={styles.statLabel}>{t('sharedProfile.aiCalls')}</Text>
              </View>
              <View style={styles.statBox}>
                <Text style={[styles.statValue, { color: '#FF6B35' }]}>{stats.todayProduction.toFixed(1)}t</Text>
                <Text style={styles.statLabel}>{t('sharedProfile.todayOutput')}</Text>
              </View>
              <View style={styles.statBox}>
                <Text style={[styles.statValue, { color: '#00BCD4' }]}>
                  {stats.totalBatches > 0
                    ? ((stats.completedBatches / stats.totalBatches) * 100).toFixed(0)
                    : '0'}%
                </Text>
                <Text style={styles.statLabel}>{t('sharedProfile.completionRate')}</Text>
              </View>
            </View>
          </NeoCard>
        )}

        {/* Info Sections */}
        <NeoCard style={styles.card} padding="m">
            <Text style={styles.sectionTitle}>{t('sharedProfile.accountInfo')}</Text>
            <View style={styles.infoRow}>
                <List.Icon icon="account-outline" color={theme.colors.textSecondary} />
                <View style={styles.infoContent}>
                    <Text style={styles.infoLabel}>{t('sharedProfile.username')}</Text>
                    <Text style={styles.infoValue}>{user?.username}</Text>
                </View>
            </View>
            <Divider style={styles.divider} />
            <View style={styles.infoRow}>
                <List.Icon icon="email-outline" color={theme.colors.textSecondary} />
                <View style={styles.infoContent}>
                    <Text style={styles.infoLabel}>{t('sharedProfile.email')}</Text>
                    <Text style={styles.infoValue}>{user?.email || t('sharedProfile.notSet')}</Text>
                </View>
            </View>
            <Divider style={styles.divider} />
            <View style={styles.infoRow}>
                <List.Icon icon="phone-outline" color={theme.colors.textSecondary} />
                <View style={styles.infoContent}>
                    <Text style={styles.infoLabel}>{t('sharedProfile.phone')}</Text>
                    <Text style={styles.infoValue}>{user?.phone || t('sharedProfile.notSet')}</Text>
                </View>
            </View>
        </NeoCard>

        {/*
          我的工资 —— 独立成卡, 不塞进「更多功能」列表。
          对车间工人来说这是个人中心里最该被找到的东西 (竞品把它当成"减少月底跟财务扯皮"
          的主打功能), 埋在设置项里等于没做。
          ⛔ 不按角色隐藏: 后端 /wage/me/* 是 self-scoped 的, 每个人只看得到自己那一份,
             而每个人都该看得到自己的工资。
        */}
        <NeoCard style={styles.card} padding="m">
            <TouchableOpacity
                testID="profile-my-wage-entry"
                style={styles.settingItem}
                accessibilityRole="button"
                accessibilityLabel={t('sharedProfile.myWage')}
                onPress={() => {
                    profileLogger.info('打开我的工资');
                    (navigation as any).navigate('MyWage');
                }}
            >
                <View style={styles.settingLeft}>
                    <List.Icon icon="cash-multiple" color="#137A4B" />
                    <View>
                        <Text style={[styles.settingText, { fontSize: 18, fontWeight: '700' }]}>{t('sharedProfile.myWage')}</Text>
                        <Text style={{ fontSize: 13, color: theme.colors.textSecondary, marginTop: 2 }}>
                            {t('sharedProfile.myWageSubtitle')}
                        </Text>
                    </View>
                </View>
                <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
            </TouchableOpacity>
        </NeoCard>

        {/* Settings */}
        <NeoCard style={styles.card} padding="m">
            <Text style={styles.sectionTitle}>{t('sharedProfile.moreFeatures')}</Text>

            {/* 语言切换 */}
            <TouchableOpacity style={styles.settingItem} onPress={() => setLanguageDialogVisible(true)} testID="profile-language-row">
                <View style={styles.settingLeft}>
                    <List.Icon icon="translate" color="#9C27B0" />
                    <Text style={styles.settingText}>{t('sharedProfile.language')}</Text>
                </View>
                <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                    <Text style={{ fontSize: 14, color: theme.colors.textSecondary, marginRight: 4 }}>{LANGUAGE_NAMES[language]}</Text>
                    <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
                </View>
            </TouchableOpacity>
            <Divider style={styles.divider} />

            {/* 修改密码 */}
            <TouchableOpacity style={styles.settingItem} onPress={() => setPasswordDialogVisible(true)}>
                <View style={styles.settingLeft}>
                    <List.Icon icon="lock-reset" color={theme.colors.primary} />
                    <Text style={styles.settingText}>{t('sharedProfile.changePassword')}</Text>
                </View>
                <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
            </TouchableOpacity>
            <Divider style={styles.divider} />

            {/* 通知设置 */}
            {isScreenEnabled('NotificationSettings') && (
              <>
                <TouchableOpacity
                  style={styles.settingItem}
                  onPress={() => {
                    profileLogger.info('打开通知设置');
                    (navigation as any).navigate('NotificationCenter');
                  }}
                >
                    <View style={styles.settingLeft}>
                        <List.Icon icon="bell-outline" color="#FF9800" />
                        <Text style={styles.settingText}>{t('sharedProfile.notificationSettings')}</Text>
                    </View>
                    <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
                </TouchableOpacity>
                <Divider style={styles.divider} />
              </>
            )}

            {/* 数据导出 — A1: hidden for operators */}
            {!isOperator && (
              <>
                <TouchableOpacity
                  style={styles.settingItem}
                  onPress={() => {
                    profileLogger.info('数据导出');
                    Alert.alert(t('sharedProfile.dataExport'), t('sharedProfile.dataExportMsg'));
                  }}
                >
                    <View style={styles.settingLeft}>
                        <List.Icon icon="download-outline" color="#4CAF50" />
                        <Text style={styles.settingText}>{t('sharedProfile.dataExport')}</Text>
                    </View>
                    <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
                </TouchableOpacity>
                <Divider style={styles.divider} />
              </>
            )}

            {/* 帮助文档 */}
            <TouchableOpacity
              style={styles.settingItem}
              onPress={() => {
                profileLogger.info('查看帮助文档');
                Alert.alert(t('sharedProfile.helpDocs'), t('sharedProfile.helpDocsMsg'));
              }}
            >
                <View style={styles.settingLeft}>
                    <List.Icon icon="help-circle-outline" color="#2196F3" />
                    <Text style={styles.settingText}>{t('sharedProfile.helpDocs')}</Text>
                </View>
                <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
            </TouchableOpacity>
            <Divider style={styles.divider} />

            {/* 隐私设置 */}
            <TouchableOpacity
              style={styles.settingItem}
              onPress={() => {
                profileLogger.info('隐私设置');
                Alert.alert(t('sharedProfile.privacySettings'), t('sharedProfile.privacySettingsMsg'));
              }}
            >
                <View style={styles.settingLeft}>
                    <List.Icon icon="shield-lock-outline" color="#9C27B0" />
                    <Text style={styles.settingText}>{t('sharedProfile.privacySettings')}</Text>
                </View>
                <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
            </TouchableOpacity>
            <Divider style={styles.divider} />

            {/* 意见反馈 */}
            <TouchableOpacity
              style={styles.settingItem}
              onPress={() => {
                profileLogger.info('打开意见反馈');
                Alert.alert(t('sharedProfile.feedback'), t('sharedProfile.feedbackMsg'));
              }}
            >
                <View style={styles.settingLeft}>
                    <List.Icon icon="message-alert-outline" color="#00BCD4" />
                    <Text style={styles.settingText}>{t('sharedProfile.feedback')}</Text>
                </View>
                <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
            </TouchableOpacity>
            <Divider style={styles.divider} />

            {/* 关于应用 */}
            <TouchableOpacity
              style={styles.settingItem}
              onPress={() => {
                profileLogger.info('查看关于应用');
                Alert.alert(
                  t('sharedProfile.aboutTitle'),
                  t('sharedProfile.aboutMsg'),
                  [{ text: t('sharedProfile.ok') }]
                );
              }}
            >
                <View style={styles.settingLeft}>
                    <List.Icon icon="information-outline" color="#607D8B" />
                    <Text style={styles.settingText}>{t('sharedProfile.about')}</Text>
                </View>
                <List.Icon icon="chevron-right" color={theme.colors.textTertiary} />
            </TouchableOpacity>
            <Divider style={styles.divider} />

            {/* 开发者工具 - 服务器连接测试 — A1: hidden for operators */}
            {!isOperator && (
              <TouchableOpacity
                style={styles.settingItem}
                onPress={() => {
                  profileLogger.info('打开服务器连接测试');
                  navigation.dispatch(CommonActions.navigate('ServerConnectivityTest'));
                }}
              >
                  <View style={styles.settingLeft}>
                      <List.Icon icon="server-network" color="#E91E63" />
                      <Text style={styles.settingText}>{t('sharedProfile.serverTest')}</Text>
                  </View>
                  <Chip mode="flat" style={{ backgroundColor: '#FFF3E0' }} textStyle={{ fontSize: 10, color: '#FF9800' }}>{t('sharedProfile.devTag')}</Chip>
              </TouchableOpacity>
            )}

            {/* 开发者工具 - 意图执行测试 — A1: hidden for operators */}
            {!isOperator && (
              <TouchableOpacity
                style={styles.settingItem}
                onPress={() => {
                  profileLogger.info('打开意图执行测试');
                  navigation.dispatch(CommonActions.navigate('IntentExecutionTest'));
                }}
              >
                  <View style={styles.settingLeft}>
                      <List.Icon icon="brain" color="#9C27B0" />
                      <Text style={styles.settingText}>{t('sharedProfile.intentTest')}</Text>
                  </View>
                  <Chip mode="flat" style={{ backgroundColor: '#F3E5F5' }} textStyle={{ fontSize: 10, color: '#9C27B0' }}>AI</Chip>
              </TouchableOpacity>
            )}
        </NeoCard>

        <NeoButton variant="danger" onPress={handleLogout} style={styles.logoutButton} icon="logout">{t('sharedProfile.logout')}</NeoButton>

      </ScrollView>

      {/* Language Picker Dialog */}
      <Portal>
        <Dialog visible={languageDialogVisible} onDismiss={() => setLanguageDialogVisible(false)} style={styles.dialog}>
          <Dialog.Title>{t('sharedProfile.selectLanguage')}</Dialog.Title>
          <Dialog.Content>
            {localeOptions.map((option) => (
              <List.Item
                key={option.code}
                title={option.name}
                testID={`profile-lang-${option.code}`}
                style={{ minHeight: 48, justifyContent: 'center' }}
                onPress={() => {
                  setLanguage(option.code);
                  setLanguageDialogVisible(false);
                }}
                right={(props) => (
                  <List.Icon
                    {...props}
                    icon={language === option.code ? 'radiobox-marked' : 'radiobox-blank'}
                    color={language === option.code ? theme.colors.primary : theme.colors.textTertiary}
                  />
                )}
              />
            ))}
          </Dialog.Content>
          <Dialog.Actions>
            <NeoButton variant="ghost" onPress={() => setLanguageDialogVisible(false)}>{t('sharedProfile.cancel')}</NeoButton>
          </Dialog.Actions>
        </Dialog>
      </Portal>

      {/* Password Dialog */}
      <Portal>
        <Dialog visible={passwordDialogVisible} onDismiss={() => !changingPassword && setPasswordDialogVisible(false)} style={styles.dialog}>
            <Dialog.Title>{t('sharedProfile.changePassword')}</Dialog.Title>
            <Dialog.Content>
                <TextInput label={t('sharedProfile.oldPassword')} value={oldPassword} onChangeText={setOldPassword} secureTextEntry={!showPasswords.old} 
                    right={<TextInput.Icon icon={showPasswords.old ? "eye-off" : "eye"} onPress={() => setShowPasswords({...showPasswords, old: !showPasswords.old})} />} 
                    mode="outlined" style={styles.input} />
                <TextInput label={t('sharedProfile.newPassword')} value={newPassword} onChangeText={setNewPassword} secureTextEntry={!showPasswords.new}
                    right={<TextInput.Icon icon={showPasswords.new ? "eye-off" : "eye"} onPress={() => setShowPasswords({...showPasswords, new: !showPasswords.new})} />}
                    mode="outlined" style={styles.input} />
                <TextInput label={t('sharedProfile.confirmNewPassword')} value={confirmPassword} onChangeText={setConfirmPassword} secureTextEntry={!showPasswords.confirm}
                    right={<TextInput.Icon icon={showPasswords.confirm ? "eye-off" : "eye"} onPress={() => setShowPasswords({...showPasswords, confirm: !showPasswords.confirm})} />}
                    mode="outlined" style={styles.input} />
            </Dialog.Content>
            <Dialog.Actions>
                <NeoButton variant="ghost" onPress={() => setPasswordDialogVisible(false)} disabled={changingPassword}>{t('sharedProfile.cancel')}</NeoButton>
                <NeoButton variant="primary" onPress={handleChangePassword} loading={changingPassword}>{t('sharedProfile.confirmChange')}</NeoButton>
            </Dialog.Actions>
        </Dialog>
      </Portal>
    </ScreenWrapper>
  );
}

const styles = StyleSheet.create({
  content: { padding: 16, paddingBottom: 40 },
  header: { paddingVertical: 16 },
  headerTitle: { fontSize: 28, fontWeight: '700', color: theme.colors.text },
  profileCard: { marginBottom: 16 },
  profileHeader: { flexDirection: 'row', alignItems: 'center' },
  avatar: { backgroundColor: theme.colors.primary },
  avatarLabel: { fontSize: 24, color: 'white' },
  profileInfo: { marginLeft: 16, flex: 1 },
  displayName: { fontSize: 20, fontWeight: '600', color: theme.colors.text },
  username: { fontSize: 14, color: theme.colors.textSecondary, marginBottom: 8 },
  badges: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
  card: { marginBottom: 16 },
  sectionTitle: { fontSize: 16, fontWeight: '600', marginBottom: 12, color: theme.colors.text },
  infoRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 4 },
  infoContent: { marginLeft: 8 },
  infoLabel: { fontSize: 12, color: theme.colors.textSecondary },
  infoValue: { fontSize: 16, color: theme.colors.text },
  divider: { marginVertical: 8 },
  settingItem: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 8 },
  settingLeft: { flexDirection: 'row', alignItems: 'center' },
  settingText: { fontSize: 16, color: theme.colors.text, marginLeft: 8 },
  logoutButton: { marginTop: 16 },
  dialog: { backgroundColor: 'white', borderRadius: 12 },
  input: { marginBottom: 12, backgroundColor: 'white' },
  // 统计数据样式
  statsHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 12,
  },
  statsGrid: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    gap: 12,
  },
  statBox: {
    flex: 1,
    alignItems: 'center',
    padding: 12,
    backgroundColor: '#F5F5F5',
    borderRadius: 8,
  },
  statValue: {
    fontSize: 24,
    fontWeight: '700',
    marginBottom: 4,
  },
  statLabel: {
    fontSize: 12,
    color: theme.colors.textSecondary,
  },
});
