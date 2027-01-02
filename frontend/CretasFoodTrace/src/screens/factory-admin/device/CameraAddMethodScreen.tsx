/**
 * 摄像头添加方式选择页面
 * 选择：自动发现 or AI识别
 */
import React from 'react';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  StatusBar,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useNavigation } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { Icon } from 'react-native-paper';
import { useTranslation } from 'react-i18next';

type DeviceStackParamList = {
  CameraAddMethod: undefined;
  DeviceSetupWizard: undefined;
  UnifiedDeviceDiscovery: undefined;
  AIDeviceInput: { deviceType: 'CAMERA' | 'SCALE' };
};

type NavigationProp = NativeStackNavigationProp<DeviceStackParamList, 'CameraAddMethod'>;

interface AddMethodOption {
  id: 'auto' | 'ai';
  titleKey: string;
  subtitleKey: string;
  descriptionKey: string;
  icon: string;
  color: string;
  bgColor: string;
  recommended?: boolean;
}

const ADD_METHODS: AddMethodOption[] = [
  {
    id: 'auto',
    titleKey: 'cameraAddMethod.autoTitle',
    subtitleKey: 'cameraAddMethod.autoSubtitle',
    descriptionKey: 'cameraAddMethod.autoDesc',
    icon: 'radar',
    color: '#3182ce',
    bgColor: '#ebf8ff',
    recommended: true,
  },
  {
    id: 'ai',
    titleKey: 'cameraAddMethod.aiTitle',
    subtitleKey: 'cameraAddMethod.aiSubtitle',
    descriptionKey: 'cameraAddMethod.aiDesc',
    icon: 'camera-iris',
    color: '#805ad5',
    bgColor: '#faf5ff',
  },
];

export function CameraAddMethodScreen() {
  const navigation = useNavigation<NavigationProp>();
  const { t } = useTranslation('management');

  const handleSelectMethod = (method: 'auto' | 'ai') => {
    if (method === 'auto') {
      // 自动发现 -> 统一多品牌设备发现 (海康+大华并行)
      navigation.navigate('UnifiedDeviceDiscovery');
    } else {
      // AI 识别 -> 进入 AI 输入页面
      navigation.navigate('AIDeviceInput', { deviceType: 'CAMERA' });
    }
  };

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar barStyle="dark-content" backgroundColor="#f5f7fa" />

      {/* Header */}
      <View style={styles.header}>
        <TouchableOpacity
          style={styles.backButton}
          onPress={() => navigation.goBack()}
        >
          <Icon source="arrow-left" size={24} color="#2d3748" />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>{t('cameraAddMethod.headerTitle')}</Text>
        <View style={styles.headerRight} />
      </View>

      {/* Content */}
      <View style={styles.content}>
        <Text style={styles.title}>{t('cameraAddMethod.title')}</Text>
        <Text style={styles.subtitle}>
          {t('cameraAddMethod.subtitle')}
        </Text>

        {/* Method Options */}
        <View style={styles.optionsContainer}>
          {ADD_METHODS.map((method) => (
            <TouchableOpacity
              key={method.id}
              style={[
                styles.optionCard,
                method.recommended && styles.optionCardRecommended,
              ]}
              onPress={() => handleSelectMethod(method.id)}
              activeOpacity={0.7}
            >
              {method.recommended && (
                <View style={styles.recommendedBadge}>
                  <Icon source="star" size={12} color="#ffffff" />
                  <Text style={styles.recommendedText}>{t('cameraAddMethod.recommended')}</Text>
                </View>
              )}

              <View style={styles.optionHeader}>
                <View style={[styles.iconContainer, { backgroundColor: method.bgColor }]}>
                  <Icon source={method.icon} size={32} color={method.color} />
                </View>
                <View style={styles.optionTitleContainer}>
                  <Text style={styles.optionTitle}>{t(method.titleKey)}</Text>
                  <Text style={styles.optionSubtitle}>{t(method.subtitleKey)}</Text>
                </View>
              </View>

              <Text style={styles.optionDescription}>{t(method.descriptionKey)}</Text>

              <View style={styles.optionFooter}>
                <Text style={[styles.selectText, { color: method.color }]}>
                  {t('cameraAddMethod.selectMethod')}
                </Text>
                <Icon source="arrow-right" size={18} color={method.color} />
              </View>
            </TouchableOpacity>
          ))}
        </View>

        {/* Comparison */}
        <View style={styles.comparisonContainer}>
          <Text style={styles.comparisonTitle}>{t('cameraAddMethod.comparisonTitle')}</Text>
          <View style={styles.comparisonTable}>
            <View style={styles.comparisonRow}>
              <Text style={styles.comparisonLabel}>{t('cameraAddMethod.comparisonScenario')}</Text>
              <Text style={styles.comparisonValue}>{t('cameraAddMethod.comparisonSameLan')}</Text>
              <Text style={styles.comparisonValue}>{t('cameraAddMethod.comparisonAnyLocation')}</Text>
            </View>
            <View style={styles.comparisonRow}>
              <Text style={styles.comparisonLabel}>{t('cameraAddMethod.comparisonRequiredInfo')}</Text>
              <Text style={styles.comparisonValue}>{t('cameraAddMethod.comparisonNoInput')}</Text>
              <Text style={styles.comparisonValue}>{t('cameraAddMethod.comparisonIpPassword')}</Text>
            </View>
            <View style={styles.comparisonRow}>
              <Text style={styles.comparisonLabel}>{t('cameraAddMethod.comparisonCanActivate')}</Text>
              <Text style={styles.comparisonValue}>✓</Text>
              <Text style={styles.comparisonValue}>✗</Text>
            </View>
          </View>
        </View>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f7fa',
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: 16,
    paddingVertical: 12,
    backgroundColor: '#ffffff',
    borderBottomWidth: 1,
    borderBottomColor: '#e2e8f0',
  },
  backButton: {
    padding: 4,
  },
  headerTitle: {
    fontSize: 17,
    fontWeight: '600',
    color: '#2d3748',
  },
  headerRight: {
    width: 32,
  },
  content: {
    flex: 1,
    padding: 20,
  },
  title: {
    fontSize: 24,
    fontWeight: '700',
    color: '#1a202c',
    marginBottom: 8,
  },
  subtitle: {
    fontSize: 15,
    color: '#718096',
    lineHeight: 22,
    marginBottom: 24,
  },
  optionsContainer: {
    gap: 16,
  },
  optionCard: {
    backgroundColor: '#ffffff',
    borderRadius: 16,
    padding: 20,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.05,
    shadowRadius: 8,
    elevation: 2,
  },
  optionCardRecommended: {
    borderWidth: 2,
    borderColor: '#3182ce',
  },
  recommendedBadge: {
    position: 'absolute',
    top: -1,
    right: 16,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#3182ce',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderBottomLeftRadius: 8,
    borderBottomRightRadius: 8,
    gap: 4,
  },
  recommendedText: {
    fontSize: 11,
    fontWeight: '600',
    color: '#ffffff',
  },
  optionHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 12,
  },
  iconContainer: {
    width: 56,
    height: 56,
    borderRadius: 14,
    justifyContent: 'center',
    alignItems: 'center',
  },
  optionTitleContainer: {
    marginLeft: 14,
  },
  optionTitle: {
    fontSize: 18,
    fontWeight: '600',
    color: '#2d3748',
  },
  optionSubtitle: {
    fontSize: 13,
    color: '#718096',
    marginTop: 2,
  },
  optionDescription: {
    fontSize: 14,
    color: '#4a5568',
    lineHeight: 21,
    marginBottom: 16,
  },
  optionFooter: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'flex-end',
    gap: 4,
  },
  selectText: {
    fontSize: 14,
    fontWeight: '500',
  },
  comparisonContainer: {
    marginTop: 32,
    backgroundColor: '#ffffff',
    borderRadius: 12,
    padding: 16,
  },
  comparisonTitle: {
    fontSize: 14,
    fontWeight: '600',
    color: '#4a5568',
    marginBottom: 12,
  },
  comparisonTable: {
    gap: 8,
  },
  comparisonRow: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  comparisonLabel: {
    flex: 1,
    fontSize: 13,
    color: '#718096',
  },
  comparisonValue: {
    flex: 1,
    fontSize: 13,
    color: '#2d3748',
    textAlign: 'center',
  },
});

export default CameraAddMethodScreen;
