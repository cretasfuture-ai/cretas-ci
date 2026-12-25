import React, { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { Appbar, Button, Card, Dialog, Icon, List, Portal, Text, TouchableRipple } from 'react-native-paper';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useTranslation } from 'react-i18next';
import { useAuthStore } from '../../store/authStore';
import { useLanguageStore, LANGUAGE_NAMES } from '../../store/languageStore';
import { localeOptions } from '../../i18n/locales';
import { getUserRole, ROLE_METADATA } from '../../types/auth';

export default function MobileAccountScreen() {
  const { t } = useTranslation('home');
  const insets = useSafeAreaInsets();
  const user = useAuthStore((state) => state.user);
  const logout = useAuthStore((state) => state.logout);
  const { language, setLanguage } = useLanguageStore();
  const [languageDialogVisible, setLanguageDialogVisible] = useState(false);
  const role = getUserRole(user);
  const roleKey = role ? `roles.${role.replace(/_([a-z])/g, (_m, c: string) => c.toUpperCase())}` : '';
  const roleLabel = roleKey
    ? t(roleKey, { defaultValue: ROLE_METADATA[role]?.displayName || role })
    : t('mobileAccount.roleNotConfigured', { defaultValue: '角色未配置' });

  return (
    <View style={[styles.container, { paddingBottom: insets.bottom }]}>
      <Appbar.Header>
        <Appbar.Content title={t('mobileAccount.title', { defaultValue: '我的' })} />
      </Appbar.Header>
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleLarge">
            {user?.fullName || user?.username || t('mobileAccount.currentAccount', { defaultValue: '当前账号' })}
          </Text>
          <Text style={styles.role}>{roleLabel}</Text>
          <Text style={styles.hint}>
            {t('mobileAccount.hint', { defaultValue: '移动端只展示与当前岗位匹配的工作入口。' })}
          </Text>
          <TouchableRipple
            onPress={() => setLanguageDialogVisible(true)}
            style={styles.languageRow}
            testID="mobile-account-language-row"
            accessibilityRole="button"
            accessibilityLabel={t('mobileAccount.language', { defaultValue: '语言 / Language' })}
          >
            <View style={styles.languageInner}>
              <View style={styles.languageLeft}>
                <Icon source="translate" size={22} color="#1565C0" />
                <Text variant="bodyLarge">{t('mobileAccount.language', { defaultValue: '语言 / Language' })}</Text>
              </View>
              <View style={styles.languageRight}>
                <Text style={styles.languageValue}>{LANGUAGE_NAMES[language] ?? language}</Text>
                <Icon source="chevron-right" size={20} color="#667085" />
              </View>
            </View>
          </TouchableRipple>
          <Button mode="outlined" onPress={logout} style={styles.logout}>
            {t('mobileAccount.logout', { defaultValue: '退出登录' })}
          </Button>
        </Card.Content>
      </Card>

      <Portal>
        <Dialog visible={languageDialogVisible} onDismiss={() => setLanguageDialogVisible(false)}>
          <Dialog.Title>{t('mobileAccount.selectLanguage', { defaultValue: '选择语言' })}</Dialog.Title>
          <Dialog.Content>
            {localeOptions.map((option) => (
              <List.Item
                key={option.code}
                title={option.name}
                testID={`mobile-account-lang-${option.code}`}
                style={styles.optionItem}
                onPress={() => {
                  setLanguage(option.code);
                  setLanguageDialogVisible(false);
                }}
                right={(props) => (
                  <List.Icon
                    {...props}
                    icon={language === option.code ? 'radiobox-marked' : 'radiobox-blank'}
                    color={language === option.code ? '#1565C0' : '#98A2B3'}
                  />
                )}
              />
            ))}
          </Dialog.Content>
          <Dialog.Actions>
            <Button onPress={() => setLanguageDialogVisible(false)}>
              {t('mobileAccount.cancel', { defaultValue: '取消' })}
            </Button>
          </Dialog.Actions>
        </Dialog>
      </Portal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#F5F5F5' },
  card: { margin: 16 },
  role: { color: '#475467', marginTop: 6 },
  hint: { color: '#667085', lineHeight: 20, marginTop: 18 },
  languageRow: {
    marginTop: 18,
    minHeight: 48,
    justifyContent: 'center',
    borderRadius: 8,
    paddingHorizontal: 8,
    backgroundColor: '#F2F4F7',
  },
  languageInner: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  languageLeft: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  languageRight: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  languageValue: { color: '#475467', fontSize: 14 },
  optionItem: { minHeight: 48, justifyContent: 'center' },
  logout: { marginTop: 24, minHeight: 48, justifyContent: 'center' },
});
