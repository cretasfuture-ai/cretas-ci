/**
 * 编码规则详情/编辑页面
 *
 * 功能:
 * - 显示编码规则基本信息
 * - 编辑规则名称和描述
 * - 配置编码组成部分（前缀、日期格式、序号长度等）
 * - 预览生成的编码样例
 * - 测试编码生成
 * - 启用/禁用规则
 */
import React, { useState, useCallback, useEffect, useMemo } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  RefreshControl,
  Alert,
  KeyboardAvoidingView,
  Platform,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useNavigation, useRoute, RouteProp } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import {
  Icon,
  ActivityIndicator,
  Chip,
  Button,
  Divider,
  TextInput,
  Switch,
  SegmentedButtons,
  Surface,
  Portal,
  Dialog,
  IconButton,
} from 'react-native-paper';
import { useTranslation } from 'react-i18next';

import { FAManagementStackParamList } from '../../../types/navigation';
import {
  encodingRuleApiClient,
  EncodingRule,
  EncodingEntityType,
  ResetCycle,
  UpdateEncodingRuleRequest,
  PlaceholderInfo,
  EntityTypeInfo,
} from '../../../services/api/encodingRuleApiClient';
import { useAuthStore } from '../../../store/authStore';
import { getFactoryId } from '../../../types/auth';
import { logger } from '../../../utils/logger';

const configLogger = logger.createContextLogger('CodeRuleDetail');

type NavigationProp = NativeStackNavigationProp<FAManagementStackParamList, 'CodeRuleDetail'>;
type RouteProps = RouteProp<FAManagementStackParamList, 'CodeRuleDetail'>;

type TabType = 'info' | 'config' | 'test';

// 重置周期选项
const RESET_CYCLE_OPTIONS: ResetCycle[] = ['DAILY', 'MONTHLY', 'YEARLY', 'NEVER'];

export function CodeRuleDetailScreen() {
  const navigation = useNavigation<NavigationProp>();
  const route = useRoute<RouteProps>();
  const { ruleId, isNew } = route.params;
  const { t } = useTranslation('home');
  const user = useAuthStore((state) => state.user);
  const factoryId = getFactoryId(user);

  // 状态
  const [loading, setLoading] = useState(!isNew);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [rule, setRule] = useState<EncodingRule | null>(null);
  const [entityTypes, setEntityTypes] = useState<EntityTypeInfo[]>([]);
  const [placeholders, setPlaceholders] = useState<PlaceholderInfo[]>([]);
  const [activeTab, setActiveTab] = useState<TabType>('info');
  const [hasChanges, setHasChanges] = useState(false);

  // 表单字段
  const [formEntityType, setFormEntityType] = useState<EncodingEntityType>('MATERIAL_BATCH');
  const [formRuleName, setFormRuleName] = useState('');
  const [formDescription, setFormDescription] = useState('');
  const [formPattern, setFormPattern] = useState('{PREFIX}-{FACTORY}-{YYYYMMDD}-{SEQ:4}');
  const [formPrefix, setFormPrefix] = useState('MB');
  const [formResetCycle, setFormResetCycle] = useState<ResetCycle>('DAILY');
  const [formSeqLength, setFormSeqLength] = useState('4');
  const [formSeparator, setFormSeparator] = useState('-');
  const [formIncludeFactory, setFormIncludeFactory] = useState(true);
  const [formEnabled, setFormEnabled] = useState(true);

  // 预览和测试
  const [previewCode, setPreviewCode] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);
  const [generatedCode, setGeneratedCode] = useState('');
  const [generateLoading, setGenerateLoading] = useState(false);

  // 占位符帮助对话框
  const [placeholderHelpVisible, setPlaceholderHelpVisible] = useState(false);

  /**
   * 加载规则数据
   */
  const loadRule = useCallback(async () => {
    if (isNew || !ruleId) return;

    try {
      configLogger.info('加载规则数据', { ruleId });
      const ruleData = await encodingRuleApiClient.getRuleById(ruleId, factoryId ?? undefined);

      if (ruleData) {
        setRule(ruleData);
        setFormEntityType(ruleData.entityType);
        setFormRuleName(ruleData.ruleName);
        setFormDescription(ruleData.ruleDescription ?? '');
        setFormPattern(ruleData.encodingPattern);
        setFormPrefix(ruleData.prefix ?? '');
        setFormResetCycle(ruleData.resetCycle);
        setFormSeqLength(String(ruleData.sequenceLength));
        setFormSeparator(ruleData.separator ?? '-');
        setFormIncludeFactory(ruleData.includeFactoryCode);
        setFormEnabled(ruleData.enabled);
        configLogger.info('规则数据加载完成', { ruleName: ruleData.ruleName });
      } else {
        Alert.alert(t('codeRuleDetail.alerts.errorTitle'), t('codeRuleDetail.alerts.ruleNotFound'));
        navigation.goBack();
      }
    } catch (error: unknown) {
      configLogger.error('加载规则失败', error);
      const errorMessage = error instanceof Error ? error.message : t('codeRuleDetail.alerts.loadFailed');
      Alert.alert(t('codeRuleDetail.alerts.errorTitle'), errorMessage);
    }
  }, [ruleId, isNew, factoryId, t, navigation]);

  /**
   * 加载元数据
   */
  const loadMetadata = useCallback(async () => {
    try {
      const [typesRes, phRes] = await Promise.all([
        encodingRuleApiClient.getEntityTypes(factoryId ?? undefined),
        encodingRuleApiClient.getPlaceholders(factoryId ?? undefined),
      ]);
      setEntityTypes(typesRes);
      setPlaceholders(phRes);
    } catch (error: unknown) {
      configLogger.warn('加载元数据失败', error);
    }
  }, [factoryId]);

  /**
   * 加载全部数据
   */
  const loadData = useCallback(async (showRefreshing = false) => {
    try {
      if (showRefreshing) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }

      await Promise.all([loadRule(), loadMetadata()]);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [loadRule, loadMetadata]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  /**
   * 获取实体类型名称
   */
  const getEntityTypeName = (code: string): string => {
    const found = entityTypes.find((t) => t.code === code);
    return found?.name ?? code;
  };

  /**
   * 获取重置周期名称
   */
  const getResetCycleName = (cycle: ResetCycle): string => {
    return t(`codeRuleDetail.resetCycle.${cycle}`, { defaultValue: cycle });
  };

  /**
   * 预览编码
   */
  const handlePreview = async () => {
    if (!rule?.entityType && !formEntityType) return;

    try {
      setPreviewLoading(true);
      const code = await encodingRuleApiClient.previewCode(
        rule?.entityType ?? formEntityType,
        factoryId ?? undefined
      );
      setPreviewCode(code);
    } catch (error: unknown) {
      const errorMessage = error instanceof Error ? error.message : t('codeRuleDetail.alerts.previewFailed');
      setPreviewCode(t('codeRuleDetail.previewError', { message: errorMessage }));
    } finally {
      setPreviewLoading(false);
    }
  };

  /**
   * 测试生成编码
   */
  const handleGenerateCode = async () => {
    if (!rule?.entityType) {
      Alert.alert(t('codeRuleDetail.alerts.tipTitle'), t('codeRuleDetail.alerts.saveRuleFirst'));
      return;
    }

    Alert.alert(
      t('codeRuleDetail.alerts.confirmGenerateTitle'),
      t('codeRuleDetail.alerts.confirmGenerateMessage'),
      [
        { text: t('codeRuleDetail.alerts.cancel'), style: 'cancel' },
        {
          text: t('codeRuleDetail.alerts.confirm'),
          onPress: async () => {
            try {
              setGenerateLoading(true);
              const code = await encodingRuleApiClient.generateCode(
                rule.entityType,
                {},
                factoryId ?? undefined
              );
              setGeneratedCode(code);
              // 刷新规则数据以更新序列号
              loadRule();
            } catch (error: unknown) {
              const errorMessage = error instanceof Error ? error.message : t('codeRuleDetail.alerts.generateFailed');
              Alert.alert(t('codeRuleDetail.alerts.errorTitle'), errorMessage);
            } finally {
              setGenerateLoading(false);
            }
          },
        },
      ]
    );
  };

  /**
   * 保存规则
   */
  const handleSave = async () => {
    if (!formRuleName.trim()) {
      Alert.alert(t('codeRuleDetail.alerts.tipTitle'), t('codeRuleDetail.alerts.ruleNameRequired'));
      return;
    }
    if (!formPattern.trim()) {
      Alert.alert(t('codeRuleDetail.alerts.tipTitle'), t('codeRuleDetail.alerts.patternRequired'));
      return;
    }

    try {
      setSaving(true);

      if (isNew) {
        // 创建新规则
        await encodingRuleApiClient.createRule(
          {
            entityType: formEntityType,
            ruleName: formRuleName.trim(),
            ruleDescription: formDescription.trim() || undefined,
            encodingPattern: formPattern.trim(),
            prefix: formPrefix.trim() || undefined,
            resetCycle: formResetCycle,
            sequenceLength: parseInt(formSeqLength, 10) || 4,
            separator: formSeparator || '-',
            includeFactoryCode: formIncludeFactory,
          },
          factoryId ?? undefined
        );
        Alert.alert(t('codeRuleDetail.alerts.successTitle'), t('codeRuleDetail.alerts.createSuccess'));
        navigation.goBack();
      } else if (ruleId) {
        // 更新现有规则
        const updateRequest: UpdateEncodingRuleRequest = {
          ruleName: formRuleName.trim(),
          ruleDescription: formDescription.trim() || undefined,
          encodingPattern: formPattern.trim(),
          prefix: formPrefix.trim() || undefined,
          resetCycle: formResetCycle,
          sequenceLength: parseInt(formSeqLength, 10) || 4,
          separator: formSeparator || '-',
          includeFactoryCode: formIncludeFactory,
        };

        await encodingRuleApiClient.updateRule(ruleId, updateRequest, factoryId ?? undefined);
        setHasChanges(false);
        Alert.alert(t('codeRuleDetail.alerts.successTitle'), t('codeRuleDetail.alerts.updateSuccess'));
        loadRule();
      }
    } catch (error: unknown) {
      const errorMessage = error instanceof Error ? error.message : t('codeRuleDetail.alerts.saveFailed');
      Alert.alert(t('codeRuleDetail.alerts.errorTitle'), errorMessage);
    } finally {
      setSaving(false);
    }
  };

  /**
   * 切换启用状态
   */
  const handleToggleEnabled = async (enabled: boolean) => {
    if (!ruleId) return;

    try {
      await encodingRuleApiClient.toggleEnabled(ruleId, enabled, factoryId ?? undefined);
      setFormEnabled(enabled);
      if (rule) {
        setRule({ ...rule, enabled });
      }
    } catch (error: unknown) {
      const errorMessage = error instanceof Error ? error.message : t('codeRuleDetail.alerts.operationFailed');
      Alert.alert(t('codeRuleDetail.alerts.errorTitle'), errorMessage);
    }
  };

  /**
   * 重置序列号
   */
  const handleResetSequence = () => {
    if (!ruleId) return;

    Alert.alert(
      t('codeRuleDetail.alerts.confirmResetTitle'),
      t('codeRuleDetail.alerts.confirmResetMessage'),
      [
        { text: t('codeRuleDetail.alerts.cancel'), style: 'cancel' },
        {
          text: t('codeRuleDetail.alerts.confirmResetAction'),
          style: 'destructive',
          onPress: async () => {
            try {
              await encodingRuleApiClient.resetSequence(ruleId, factoryId ?? undefined);
              Alert.alert(t('codeRuleDetail.alerts.successTitle'), t('codeRuleDetail.alerts.resetSuccess'));
              loadRule();
            } catch (error: unknown) {
              const errorMessage = error instanceof Error ? error.message : t('codeRuleDetail.alerts.resetFailed');
              Alert.alert(t('codeRuleDetail.alerts.errorTitle'), errorMessage);
            }
          },
        },
      ]
    );
  };

  /**
   * 删除规则
   */
  const handleDelete = () => {
    if (!ruleId) return;

    Alert.alert(
      t('codeRuleDetail.alerts.confirmDeleteTitle'),
      t('codeRuleDetail.alerts.confirmDeleteMessage', { name: formRuleName }),
      [
        { text: t('codeRuleDetail.alerts.cancel'), style: 'cancel' },
        {
          text: t('codeRuleDetail.alerts.delete'),
          style: 'destructive',
          onPress: async () => {
            try {
              await encodingRuleApiClient.deleteRule(ruleId, factoryId ?? undefined);
              Alert.alert(t('codeRuleDetail.alerts.successTitle'), t('codeRuleDetail.alerts.deleteSuccess'));
              navigation.goBack();
            } catch (error: unknown) {
              const errorMessage = error instanceof Error ? error.message : t('codeRuleDetail.alerts.deleteFailed');
              Alert.alert(t('codeRuleDetail.alerts.errorTitle'), errorMessage);
            }
          },
        },
      ]
    );
  };

  /**
   * 处理返回
   */
  const handleGoBack = () => {
    if (hasChanges) {
      Alert.alert(
        t('codeRuleDetail.alerts.unsavedTitle'),
        t('codeRuleDetail.alerts.unsavedMessage'),
        [
          { text: t('codeRuleDetail.alerts.cancel'), style: 'cancel' },
          { text: t('codeRuleDetail.alerts.leave'), style: 'destructive', onPress: () => navigation.goBack() },
        ]
      );
    } else {
      navigation.goBack();
    }
  };

  /**
   * 插入占位符
   */
  const insertPlaceholder = (placeholder: string) => {
    setFormPattern((prev) => prev + placeholder);
    setPlaceholderHelpVisible(false);
    setHasChanges(true);
  };

  // 计算预览编码
  const computedPreview = useMemo(() => {
    let preview = formPattern;
    const now = new Date();
    const year = now.getFullYear();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    const seq = String(1).padStart(parseInt(formSeqLength, 10) || 4, '0');

    preview = preview
      .replace('{PREFIX}', formPrefix || 'XX')
      .replace('{FACTORY}', factoryId ?? 'F001')
      .replace('{YYYYMMDD}', `${year}${month}${day}`)
      .replace('{YYYY}', String(year))
      .replace('{YY}', String(year).slice(-2))
      .replace('{MM}', month)
      .replace('{DD}', day)
      .replace(/\{SEQ:\d+\}/, seq)
      .replace('{SEQ}', seq);

    return preview;
  }, [formPattern, formPrefix, formSeqLength, factoryId]);

  if (loading) {
    return (
      <SafeAreaView style={styles.container}>
        <View style={styles.loadingContainer}>
          <ActivityIndicator size="large" color="#667eea" />
          <Text style={styles.loadingText}>{t('codeRuleDetail.loading')}</Text>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      {/* Header */}
      <View style={styles.header}>
        <TouchableOpacity style={styles.backButton} onPress={handleGoBack}>
          <Icon source="arrow-left" size={24} color="#333" />
        </TouchableOpacity>
        <View style={styles.headerContent}>
          <Text style={styles.headerTitle}>
            {isNew ? t('codeRuleDetail.titleNew') : t('codeRuleDetail.titleDetail')}
          </Text>
          {!isNew && rule && (
            <View style={styles.headerMeta}>
              <Chip
                style={[styles.statusChip, { backgroundColor: formEnabled ? '#f6ffed' : '#fff2e8' }]}
                textStyle={{ fontSize: 11, color: formEnabled ? '#52c41a' : '#fa8c16' }}
              >
                {formEnabled ? t('codeRuleDetail.statusEnabled') : t('codeRuleDetail.statusDisabled')}
              </Chip>
              <Text style={styles.versionBadge}>v{rule.version}</Text>
            </View>
          )}
        </View>
        {!isNew && (
          <View style={styles.headerActions}>
            <Switch
              value={formEnabled}
              onValueChange={handleToggleEnabled}
              color="#52c41a"
            />
          </View>
        )}
      </View>

      {/* Tab */}
      <View style={styles.tabContainer}>
        <TouchableOpacity
          style={[styles.tabItem, activeTab === 'info' && styles.tabItemActive]}
          onPress={() => setActiveTab('info')}
        >
          <Text style={[styles.tabText, activeTab === 'info' && styles.tabTextActive]}>
            {t('codeRuleDetail.tabs.info')}
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[styles.tabItem, activeTab === 'config' && styles.tabItemActive]}
          onPress={() => setActiveTab('config')}
        >
          <Text style={[styles.tabText, activeTab === 'config' && styles.tabTextActive]}>
            {t('codeRuleDetail.tabs.config')}
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[styles.tabItem, activeTab === 'test' && styles.tabItemActive]}
          onPress={() => setActiveTab('test')}
          disabled={isNew}
        >
          <Text
            style={[
              styles.tabText,
              activeTab === 'test' && styles.tabTextActive,
              isNew && styles.tabTextDisabled,
            ]}
          >
            {t('codeRuleDetail.tabs.test')}
          </Text>
        </TouchableOpacity>
      </View>

      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
        style={styles.keyboardView}
      >
        <ScrollView
          style={styles.scrollView}
          refreshControl={
            <RefreshControl refreshing={refreshing} onRefresh={() => loadData(true)} />
          }
          keyboardShouldPersistTaps="handled"
        >
          {/* 基本信息 Tab */}
          {activeTab === 'info' && (
            <View style={styles.tabContent}>
              {/* 实体类型 (仅新建时可选) */}
              {isNew && (
                <View style={styles.formSection}>
                  <Text style={styles.sectionTitle}>{t('codeRuleDetail.entityType')} *</Text>
                  <ScrollView horizontal showsHorizontalScrollIndicator={false}>
                    <View style={styles.entityTypeGrid}>
                      {entityTypes.map((type) => (
                        <TouchableOpacity
                          key={type.code}
                          style={[
                            styles.entityTypeItem,
                            formEntityType === type.code && styles.entityTypeItemActive,
                          ]}
                          onPress={() => {
                            setFormEntityType(type.code);
                            setFormPrefix(type.defaultPrefix);
                            setHasChanges(true);
                          }}
                        >
                          <Text
                            style={[
                              styles.entityTypeText,
                              formEntityType === type.code && styles.entityTypeTextActive,
                            ]}
                          >
                            {type.name}
                          </Text>
                          <Text style={styles.entityTypePrefixHint}>{type.defaultPrefix}</Text>
                        </TouchableOpacity>
                      ))}
                    </View>
                  </ScrollView>
                </View>
              )}

              {/* 规则名称 */}
              <View style={styles.formSection}>
                <Text style={styles.sectionTitle}>{t('codeRuleDetail.ruleName')} *</Text>
                <TextInput
                  value={formRuleName}
                  onChangeText={(text) => {
                    setFormRuleName(text);
                    setHasChanges(true);
                  }}
                  mode="outlined"
                  style={styles.textInput}
                  placeholder={t('codeRuleDetail.ruleNamePlaceholder')}
                  outlineColor="#e0e0e0"
                  activeOutlineColor="#667eea"
                />
              </View>

              {/* 规则描述 */}
              <View style={styles.formSection}>
                <Text style={styles.sectionTitle}>{t('codeRuleDetail.description')}</Text>
                <TextInput
                  value={formDescription}
                  onChangeText={(text) => {
                    setFormDescription(text);
                    setHasChanges(true);
                  }}
                  mode="outlined"
                  style={styles.textInput}
                  placeholder={t('codeRuleDetail.descriptionPlaceholder')}
                  multiline
                  numberOfLines={3}
                  outlineColor="#e0e0e0"
                  activeOutlineColor="#667eea"
                />
              </View>

              {/* 当前状态 (仅查看模式) */}
              {!isNew && rule && (
                <Surface style={styles.statusCard} elevation={1}>
                  <Text style={styles.statusCardTitle}>{t('codeRuleDetail.currentStatus')}</Text>
                  <View style={styles.statusGrid}>
                    <View style={styles.statusItem}>
                      <Text style={styles.statusValue}>{rule.currentSequence}</Text>
                      <Text style={styles.statusLabel}>{t('codeRuleDetail.currentSeq')}</Text>
                    </View>
                    <View style={styles.statusItem}>
                      <Text style={styles.statusValue}>{getResetCycleName(rule.resetCycle)}</Text>
                      <Text style={styles.statusLabel}>{t('codeRuleDetail.resetCycleLabel')}</Text>
                    </View>
                    <View style={styles.statusItem}>
                      <Text style={styles.statusValue}>{t('codeRuleDetail.seqLengthValue', { length: rule.sequenceLength })}</Text>
                      <Text style={styles.statusLabel}>{t('codeRuleDetail.seqLength')}</Text>
                    </View>
                    <View style={styles.statusItem}>
                      <Text style={styles.statusValue}>v{rule.version}</Text>
                      <Text style={styles.statusLabel}>{t('codeRuleDetail.version')}</Text>
                    </View>
                  </View>
                  {rule.lastResetDate && (
                    <Text style={styles.lastResetText}>
                      {t('codeRuleDetail.lastReset', { time: new Date(rule.lastResetDate).toLocaleString() })}
                    </Text>
                  )}
                </Surface>
              )}
            </View>
          )}

          {/* 编码配置 Tab */}
          {activeTab === 'config' && (
            <View style={styles.tabContent}>
              {/* 编码模板 */}
              <View style={styles.formSection}>
                <View style={styles.sectionHeader}>
                  <Text style={styles.sectionTitle}>{t('codeRuleDetail.pattern')} *</Text>
                  <TouchableOpacity
                    style={styles.helpButton}
                    onPress={() => setPlaceholderHelpVisible(true)}
                  >
                    <Icon source="help-circle" size={20} color="#667eea" />
                    <Text style={styles.helpButtonText}>{t('codeRuleDetail.placeholders')}</Text>
                  </TouchableOpacity>
                </View>
                <TextInput
                  value={formPattern}
                  onChangeText={(text) => {
                    setFormPattern(text);
                    setHasChanges(true);
                  }}
                  mode="outlined"
                  style={[styles.textInput, styles.patternInput]}
                  placeholder="{PREFIX}-{FACTORY}-{YYYYMMDD}-{SEQ:4}"
                  outlineColor="#e0e0e0"
                  activeOutlineColor="#667eea"
                />
                <Surface style={styles.previewBox} elevation={1}>
                  <Text style={styles.previewLabel}>{t('codeRuleDetail.previewLabel')}</Text>
                  <Text style={styles.previewValue}>{computedPreview}</Text>
                </Surface>
              </View>

              {/* 前缀和序号长度 */}
              <View style={styles.formRow}>
                <View style={[styles.formSection, styles.halfSection]}>
                  <Text style={styles.sectionTitle}>{t('codeRuleDetail.prefix')}</Text>
                  <TextInput
                    value={formPrefix}
                    onChangeText={(text) => {
                      setFormPrefix(text.toUpperCase());
                      setHasChanges(true);
                    }}
                    mode="outlined"
                    style={styles.textInput}
                    placeholder="MB"
                    maxLength={10}
                    outlineColor="#e0e0e0"
                    activeOutlineColor="#667eea"
                  />
                </View>
                <View style={[styles.formSection, styles.halfSection]}>
                  <Text style={styles.sectionTitle}>{t('codeRuleDetail.seqLength')}</Text>
                  <TextInput
                    value={formSeqLength}
                    onChangeText={(text) => {
                      setFormSeqLength(text.replace(/[^0-9]/g, ''));
                      setHasChanges(true);
                    }}
                    mode="outlined"
                    style={styles.textInput}
                    placeholder="4"
                    keyboardType="numeric"
                    maxLength={2}
                    outlineColor="#e0e0e0"
                    activeOutlineColor="#667eea"
                  />
                </View>
              </View>

              {/* 分隔符 */}
              <View style={styles.formSection}>
                <Text style={styles.sectionTitle}>{t('codeRuleDetail.separator')}</Text>
                <SegmentedButtons
                  value={formSeparator}
                  onValueChange={(value) => {
                    setFormSeparator(value);
                    setHasChanges(true);
                  }}
                  buttons={[
                    { value: '-', label: t('codeRuleDetail.separatorDash') },
                    { value: '_', label: t('codeRuleDetail.separatorUnderscore') },
                    { value: '', label: t('codeRuleDetail.separatorNone') },
                  ]}
                  style={styles.segmentedButtons}
                />
              </View>

              {/* 重置周期 */}
              <View style={styles.formSection}>
                <Text style={styles.sectionTitle}>{t('codeRuleDetail.resetCycleTitle')}</Text>
                <SegmentedButtons
                  value={formResetCycle}
                  onValueChange={(value) => {
                    setFormResetCycle(value as ResetCycle);
                    setHasChanges(true);
                  }}
                  buttons={RESET_CYCLE_OPTIONS.map((value) => ({
                    value,
                    label: t(`codeRuleDetail.resetCycle.${value}`),
                  }))}
                  style={styles.segmentedButtons}
                />
              </View>

              {/* 包含工厂代码 */}
              <View style={styles.switchRow}>
                <View style={styles.switchInfo}>
                  <Text style={styles.switchLabel}>{t('codeRuleDetail.includeFactoryCode')}</Text>
                  <Text style={styles.switchHint}>
                    {t('codeRuleDetail.includeFactoryCodeHint')}
                  </Text>
                </View>
                <Switch
                  value={formIncludeFactory}
                  onValueChange={(value) => {
                    setFormIncludeFactory(value);
                    setHasChanges(true);
                  }}
                  color="#667eea"
                />
              </View>
            </View>
          )}

          {/* 测试生成 Tab */}
          {activeTab === 'test' && !isNew && (
            <View style={styles.tabContent}>
              {/* 预览编码 */}
              <Surface style={styles.testCard} elevation={1}>
                <View style={styles.testCardHeader}>
                  <Icon source="eye" size={20} color="#667eea" />
                  <Text style={styles.testCardTitle}>{t('codeRuleDetail.previewCodeTitle')}</Text>
                </View>
                <Text style={styles.testCardHint}>
                  {t('codeRuleDetail.previewCodeHint')}
                </Text>
                <Button
                  mode="outlined"
                  onPress={handlePreview}
                  loading={previewLoading}
                  disabled={previewLoading}
                  style={styles.testButton}
                  icon="eye"
                >
                  {t('codeRuleDetail.previewButton')}
                </Button>
                {previewCode && (
                  <View style={styles.resultBox}>
                    <Text style={styles.resultLabel}>{t('codeRuleDetail.previewResult')}</Text>
                    <Text style={styles.resultCode}>{previewCode}</Text>
                  </View>
                )}
              </Surface>

              {/* 生成编码 */}
              <Surface style={styles.testCard} elevation={1}>
                <View style={styles.testCardHeader}>
                  <Icon source="plus-circle" size={20} color="#fa8c16" />
                  <Text style={styles.testCardTitle}>{t('codeRuleDetail.generateCodeTitle')}</Text>
                </View>
                <Text style={styles.testCardHint}>
                  {t('codeRuleDetail.generateCodeHint')}
                </Text>
                <Button
                  mode="contained"
                  onPress={handleGenerateCode}
                  loading={generateLoading}
                  disabled={generateLoading}
                  style={styles.testButton}
                  buttonColor="#fa8c16"
                  icon="plus"
                >
                  {t('codeRuleDetail.generateButton')}
                </Button>
                {generatedCode && (
                  <View style={styles.resultBox}>
                    <Text style={styles.resultLabel}>{t('codeRuleDetail.generatedResult')}</Text>
                    <Text style={[styles.resultCode, styles.generatedCode]}>{generatedCode}</Text>
                  </View>
                )}
              </Surface>

              {/* 序号管理 */}
              <Surface style={styles.testCard} elevation={1}>
                <View style={styles.testCardHeader}>
                  <Icon source="restore" size={20} color="#f5222d" />
                  <Text style={styles.testCardTitle}>{t('codeRuleDetail.sequenceManagement')}</Text>
                </View>
                <View style={styles.sequenceInfo}>
                  <Text style={styles.sequenceLabel}>{t('codeRuleDetail.currentSequenceLabel')}</Text>
                  <Text style={styles.sequenceValue}>{rule?.currentSequence ?? 0}</Text>
                </View>
                <Button
                  mode="outlined"
                  onPress={handleResetSequence}
                  style={styles.testButton}
                  textColor="#f5222d"
                  icon="restore"
                >
                  {t('codeRuleDetail.resetSequenceButton')}
                </Button>
              </Surface>
            </View>
          )}

          <View style={{ height: 100 }} />
        </ScrollView>
      </KeyboardAvoidingView>

      {/* 底部操作栏 */}
      <View style={styles.bottomBar}>
        {!isNew && (
          <Button
            mode="outlined"
            onPress={handleDelete}
            style={styles.deleteButton}
            textColor="#f5222d"
            icon="delete"
          >
            {t('codeRuleDetail.deleteButton')}
          </Button>
        )}
        <Button
          mode="contained"
          onPress={handleSave}
          loading={saving}
          disabled={saving}
          style={styles.saveButton}
          buttonColor="#667eea"
          icon="content-save"
        >
          {t('codeRuleDetail.saveButton')}
        </Button>
      </View>

      {/* 占位符帮助对话框 */}
      <Portal>
        <Dialog
          visible={placeholderHelpVisible}
          onDismiss={() => setPlaceholderHelpVisible(false)}
          style={styles.dialog}
        >
          <Dialog.Title>{t('codeRuleDetail.supportedPlaceholders')}</Dialog.Title>
          <Dialog.ScrollArea style={styles.dialogScrollArea}>
            <ScrollView>
              {placeholders.map((ph, index) => (
                <TouchableOpacity
                  key={index}
                  style={styles.placeholderItem}
                  onPress={() => insertPlaceholder(ph.placeholder)}
                >
                  <View style={styles.placeholderMain}>
                    <Text style={styles.placeholderCode}>{ph.placeholder}</Text>
                    <IconButton
                      icon="plus-circle"
                      size={18}
                      iconColor="#667eea"
                      onPress={() => insertPlaceholder(ph.placeholder)}
                    />
                  </View>
                  <Text style={styles.placeholderDesc}>{ph.description}</Text>
                  <Text style={styles.placeholderExample}>
                    {t('codeRuleDetail.examplePrefix', { example: ph.example })}
                  </Text>
                </TouchableOpacity>
              ))}
            </ScrollView>
          </Dialog.ScrollArea>
          <Dialog.Actions>
            <Button onPress={() => setPlaceholderHelpVisible(false)}>
              {t('codeRuleDetail.close')}
            </Button>
          </Dialog.Actions>
        </Dialog>
      </Portal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  loadingContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  loadingText: {
    marginTop: 12,
    fontSize: 14,
    color: '#666',
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 12,
    paddingHorizontal: 16,
    backgroundColor: '#fff',
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: '#e0e0e0',
  },
  backButton: {
    padding: 8,
    marginRight: 8,
  },
  headerContent: {
    flex: 1,
  },
  headerTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    color: '#333',
  },
  headerMeta: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 4,
  },
  statusChip: {
    height: 22,
    marginRight: 8,
  },
  versionBadge: {
    fontSize: 12,
    color: '#999',
  },
  headerActions: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  tabContainer: {
    flexDirection: 'row',
    backgroundColor: '#fff',
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: '#e0e0e0',
  },
  tabItem: {
    flex: 1,
    paddingVertical: 12,
    alignItems: 'center',
    borderBottomWidth: 2,
    borderBottomColor: 'transparent',
  },
  tabItemActive: {
    borderBottomColor: '#667eea',
  },
  tabText: {
    fontSize: 14,
    color: '#666',
  },
  tabTextActive: {
    color: '#667eea',
    fontWeight: '600',
  },
  tabTextDisabled: {
    color: '#ccc',
  },
  keyboardView: {
    flex: 1,
  },
  scrollView: {
    flex: 1,
  },
  tabContent: {
    padding: 16,
  },
  formSection: {
    marginBottom: 20,
  },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  sectionTitle: {
    fontSize: 14,
    fontWeight: '600',
    color: '#333',
    marginBottom: 8,
  },
  helpButton: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 4,
  },
  helpButtonText: {
    fontSize: 12,
    color: '#667eea',
    marginLeft: 4,
  },
  textInput: {
    backgroundColor: '#fff',
  },
  patternInput: {
    fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace',
  },
  previewBox: {
    marginTop: 8,
    padding: 12,
    backgroundColor: '#f0f5ff',
    borderRadius: 8,
    flexDirection: 'row',
    alignItems: 'center',
  },
  previewLabel: {
    fontSize: 13,
    color: '#666',
    marginRight: 8,
  },
  previewValue: {
    flex: 1,
    fontSize: 15,
    fontWeight: '600',
    color: '#1d39c4',
    fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace',
  },
  formRow: {
    flexDirection: 'row',
    gap: 12,
  },
  halfSection: {
    flex: 1,
  },
  segmentedButtons: {
    marginTop: 4,
  },
  switchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: '#fff',
    padding: 16,
    borderRadius: 12,
    marginBottom: 20,
  },
  switchInfo: {
    flex: 1,
  },
  switchLabel: {
    fontSize: 15,
    fontWeight: '500',
    color: '#333',
  },
  switchHint: {
    fontSize: 12,
    color: '#999',
    marginTop: 2,
  },
  entityTypeGrid: {
    flexDirection: 'row',
    gap: 8,
    paddingVertical: 4,
  },
  entityTypeItem: {
    paddingHorizontal: 16,
    paddingVertical: 10,
    backgroundColor: '#fff',
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#e0e0e0',
    alignItems: 'center',
  },
  entityTypeItemActive: {
    borderColor: '#667eea',
    backgroundColor: '#f0f5ff',
  },
  entityTypeText: {
    fontSize: 13,
    color: '#333',
    fontWeight: '500',
  },
  entityTypeTextActive: {
    color: '#667eea',
  },
  entityTypePrefixHint: {
    fontSize: 11,
    color: '#999',
    marginTop: 2,
  },
  statusCard: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 16,
    marginTop: 8,
  },
  statusCardTitle: {
    fontSize: 14,
    fontWeight: '600',
    color: '#333',
    marginBottom: 12,
  },
  statusGrid: {
    flexDirection: 'row',
    justifyContent: 'space-around',
  },
  statusItem: {
    alignItems: 'center',
  },
  statusValue: {
    fontSize: 18,
    fontWeight: 'bold',
    color: '#667eea',
  },
  statusLabel: {
    fontSize: 11,
    color: '#999',
    marginTop: 4,
  },
  lastResetText: {
    fontSize: 12,
    color: '#999',
    marginTop: 12,
    textAlign: 'center',
  },
  testCard: {
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 16,
    marginBottom: 16,
  },
  testCardHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 8,
  },
  testCardTitle: {
    fontSize: 16,
    fontWeight: '600',
    color: '#333',
    marginLeft: 8,
  },
  testCardHint: {
    fontSize: 13,
    color: '#666',
    marginBottom: 12,
  },
  testButton: {
    alignSelf: 'flex-start',
  },
  resultBox: {
    marginTop: 16,
    padding: 12,
    backgroundColor: '#f6ffed',
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#b7eb8f',
  },
  resultLabel: {
    fontSize: 12,
    color: '#666',
    marginBottom: 4,
  },
  resultCode: {
    fontSize: 18,
    fontWeight: 'bold',
    color: '#52c41a',
    fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace',
  },
  generatedCode: {
    color: '#fa8c16',
  },
  sequenceInfo: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 12,
  },
  sequenceLabel: {
    fontSize: 14,
    color: '#666',
    marginRight: 8,
  },
  sequenceValue: {
    fontSize: 24,
    fontWeight: 'bold',
    color: '#333',
  },
  bottomBar: {
    flexDirection: 'row',
    justifyContent: 'flex-end',
    alignItems: 'center',
    padding: 16,
    backgroundColor: '#fff',
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: '#e0e0e0',
    gap: 12,
  },
  deleteButton: {
    borderColor: '#f5222d',
  },
  saveButton: {
    minWidth: 120,
  },
  dialog: {
    maxHeight: '80%',
  },
  dialogScrollArea: {
    maxHeight: 400,
    paddingHorizontal: 0,
  },
  placeholderItem: {
    paddingVertical: 12,
    paddingHorizontal: 24,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: '#f0f0f0',
  },
  placeholderMain: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  placeholderCode: {
    fontSize: 16,
    fontWeight: '600',
    color: '#667eea',
    fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace',
  },
  placeholderDesc: {
    fontSize: 13,
    color: '#333',
    marginTop: 4,
  },
  placeholderExample: {
    fontSize: 12,
    color: '#999',
    marginTop: 2,
  },
});

export default CodeRuleDetailScreen;
