/**
 * ISAPI 摄像头设备详情页面
 * 设备信息查看、编辑、抓拍、订阅管理、高级管理
 */
import React, { useEffect, useState, useCallback } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  ActivityIndicator,
  Alert,
  Image,
  RefreshControl,
  Modal,
  TextInput,
  KeyboardAvoidingView,
  Platform,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRoute, useNavigation, RouteProp } from '@react-navigation/native';
import { Icon } from 'react-native-paper';
import { useTranslation } from 'react-i18next';
import isapiApiClient, {
  IsapiDevice,
  IsapiStream,
  IsapiCapture,
  IsapiEvent,
  getDeviceTypeName,
  getDeviceStatusName,
  getDeviceStatusColor,
  getEventSeverityColor,
} from '../../../services/api/isapiApiClient';
import { IsapiVideoPlayer } from '../../../components/isapi/IsapiVideoPlayer';

// AI分析结果类型
interface AIAnalysisResult {
  threatLevel: 'HIGH' | 'MEDIUM' | 'LOW' | 'NONE';
  detectedObjects: string[];
  riskAssessment: string;
  summary?: string;
}

// 扩展IsapiEvent接口以包含AI分析字段
interface IsapiEventWithAI extends IsapiEvent {
  aiAnalyzed?: boolean;
  aiAnalysisResult?: AIAnalysisResult;
  pictureUrl?: string;
}

// 获取威胁等级颜色
function getThreatLevelColor(level: AIAnalysisResult['threatLevel']): string {
  switch (level) {
    case 'HIGH':
      return '#e53e3e'; // 红色
    case 'MEDIUM':
      return '#ed8936'; // 橙色
    case 'LOW':
      return '#ecc94b'; // 黄色
    case 'NONE':
    default:
      return '#a0aec0'; // 灰色
  }
}

type RouteParams = {
  IsapiDeviceDetail: { deviceId: string };
};

type RouteType = RouteProp<RouteParams, 'IsapiDeviceDetail'>;

export function IsapiDeviceDetailScreen() {
  const { t } = useTranslation('management');
  const route = useRoute<RouteType>();
  const navigation = useNavigation();
  const { deviceId } = route.params;

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [device, setDevice] = useState<IsapiDevice | null>(null);
  const [streams, setStreams] = useState<IsapiStream[]>([]);
  const [recentEvents, setRecentEvents] = useState<IsapiEventWithAI[]>([]);
  const [subscribed, setSubscribed] = useState(false);
  const [capture, setCapture] = useState<IsapiCapture | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [syncing, setSyncing] = useState(false);

  // 高级管理状态
  const [showPassword, setShowPassword] = useState(false);
  const [devicePassword, setDevicePassword] = useState<string | null>(null);
  const [fetchingPassword, setFetchingPassword] = useState(false);
  const [passwordModalVisible, setPasswordModalVisible] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [changingPassword, setChangingPassword] = useState(false);
  const [rebooting, setRebooting] = useState(false);
  const [resetting, setResetting] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [deviceData, streamsData, eventsData, subStatus] = await Promise.all([
        isapiApiClient.getIsapiDevice(deviceId),
        isapiApiClient.getStreamUrls(deviceId).catch(() => []),
        isapiApiClient.getRecentAlerts(5).catch(() => []),
        isapiApiClient.getSubscriptionStatus(),
      ]);

      setDevice(deviceData);
      setStreams(streamsData);
      setRecentEvents(eventsData.filter(e => e.deviceId === deviceId));
      setSubscribed(subStatus.activeDevices.includes(deviceId));
    } catch (err) {
      console.error('加载设备详情失败:', err);
      Alert.alert(t('isapiDeviceDetail.alerts.errorTitle'), t('isapiDeviceDetail.alerts.loadFailed'));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [deviceId, t]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const onRefresh = useCallback(() => {
    setRefreshing(true);
    loadData();
  }, [loadData]);

  const handleTestConnection = async () => {
    setTesting(true);
    try {
      const result = await isapiApiClient.testConnection(deviceId);
      Alert.alert(
        result.connected ? t('isapiDeviceDetail.alerts.connectSuccessTitle') : t('isapiDeviceDetail.alerts.connectFailedTitle'),
        result.connected ? t('isapiDeviceDetail.alerts.connectSuccessMessage') : t('isapiDeviceDetail.alerts.connectFailedMessage')
      );
      loadData();
    } catch (err) {
      Alert.alert(t('isapiDeviceDetail.alerts.testFailedTitle'), t('isapiDeviceDetail.alerts.testFailedMessage'));
    } finally {
      setTesting(false);
    }
  };

  const handleSyncDevice = async () => {
    setSyncing(true);
    try {
      await isapiApiClient.syncDevice(deviceId);
      Alert.alert(t('isapiDeviceDetail.alerts.syncSuccessTitle'), t('isapiDeviceDetail.alerts.syncSuccessMessage'));
      loadData();
    } catch (err) {
      Alert.alert(t('isapiDeviceDetail.alerts.syncFailedTitle'), t('isapiDeviceDetail.alerts.syncFailedMessage'));
    } finally {
      setSyncing(false);
    }
  };

  const handleCapture = async (channelId: number = 1) => {
    setCapturing(true);
    try {
      const result = await isapiApiClient.capturePicture(deviceId, channelId);
      setCapture(result);
      if (!result.success) {
        Alert.alert(t('isapiDeviceDetail.alerts.captureFailedTitle'), result.error || t('isapiDeviceDetail.alerts.unknownError'));
      }
    } catch (err) {
      Alert.alert(t('isapiDeviceDetail.alerts.captureFailedTitle'), t('isapiDeviceDetail.alerts.captureFailedMessage'));
    } finally {
      setCapturing(false);
    }
  };

  const handleToggleSubscription = async () => {
    try {
      if (subscribed) {
        await isapiApiClient.unsubscribeDevice(deviceId);
        setSubscribed(false);
        Alert.alert(t('isapiDeviceDetail.alerts.successTitle'), t('isapiDeviceDetail.alerts.unsubscribed'));
      } else {
        await isapiApiClient.subscribeDevice(deviceId);
        setSubscribed(true);
        Alert.alert(t('isapiDeviceDetail.alerts.successTitle'), t('isapiDeviceDetail.alerts.subscribed'));
      }
    } catch (err) {
      Alert.alert(t('isapiDeviceDetail.alerts.operationFailedTitle'), t('isapiDeviceDetail.alerts.subscriptionFailed'));
    }
  };

  const handleDelete = () => {
    Alert.alert(
      t('isapiDeviceDetail.alerts.confirmDeleteTitle'),
      t('isapiDeviceDetail.alerts.confirmDeleteMessage', { name: device?.deviceName ?? '' }),
      [
        { text: t('isapiDeviceDetail.alerts.cancel'), style: 'cancel' },
        {
          text: t('isapiDeviceDetail.alerts.delete'),
          style: 'destructive',
          onPress: async () => {
            try {
              await isapiApiClient.deleteIsapiDevice(deviceId);
              Alert.alert(t('isapiDeviceDetail.alerts.successTitle'), t('isapiDeviceDetail.alerts.deleteSuccess'));
              navigation.goBack();
            } catch (err) {
              Alert.alert(t('isapiDeviceDetail.alerts.deleteFailedTitle'), t('isapiDeviceDetail.alerts.deleteFailedMessage'));
            }
          },
        },
      ]
    );
  };

  // 高级管理: 切换密码显示
  const handleTogglePasswordVisibility = async () => {
    if (showPassword) {
      // 隐藏密码
      setShowPassword(false);
      return;
    }

    // 显示密码 - 需要从 API 获取
    if (devicePassword) {
      setShowPassword(true);
      return;
    }

    setFetchingPassword(true);
    try {
      const result = await isapiApiClient.getDevicePassword(deviceId);
      setDevicePassword(result.password);
      setShowPassword(true);
    } catch (err) {
      Alert.alert(t('isapiDeviceDetail.alerts.fetchPasswordFailedTitle'), t('isapiDeviceDetail.alerts.fetchPasswordFailedMessage'));
    } finally {
      setFetchingPassword(false);
    }
  };

  // 高级管理: 修改密码
  const handleChangePassword = async () => {
    if (!newPassword || !confirmPassword) {
      Alert.alert(t('isapiDeviceDetail.alerts.errorTitle'), t('isapiDeviceDetail.alerts.passwordRequired'));
      return;
    }
    if (newPassword !== confirmPassword) {
      Alert.alert(t('isapiDeviceDetail.alerts.errorTitle'), t('isapiDeviceDetail.alerts.passwordMismatch'));
      return;
    }
    if (newPassword.length < 6) {
      Alert.alert(t('isapiDeviceDetail.alerts.errorTitle'), t('isapiDeviceDetail.alerts.passwordTooShort'));
      return;
    }

    setChangingPassword(true);
    try {
      await isapiApiClient.changeDevicePassword(deviceId, newPassword);
      Alert.alert(t('isapiDeviceDetail.alerts.successTitle'), t('isapiDeviceDetail.alerts.passwordChanged'));
      setPasswordModalVisible(false);
      setNewPassword('');
      setConfirmPassword('');
      // 清除缓存的密码，下次显示时需要重新获取
      setDevicePassword(null);
      setShowPassword(false);
    } catch (err) {
      Alert.alert(t('isapiDeviceDetail.alerts.changePasswordFailedTitle'), t('isapiDeviceDetail.alerts.changePasswordFailedMessage'));
    } finally {
      setChangingPassword(false);
    }
  };

  // 高级管理: 重启设备
  const handleReboot = () => {
    Alert.alert(
      t('isapiDeviceDetail.alerts.confirmRebootTitle'),
      t('isapiDeviceDetail.alerts.confirmRebootMessage'),
      [
        { text: t('isapiDeviceDetail.alerts.cancel'), style: 'cancel' },
        {
          text: t('isapiDeviceDetail.alerts.reboot'),
          style: 'destructive',
          onPress: async () => {
            setRebooting(true);
            try {
              await isapiApiClient.rebootDevice(deviceId);
              Alert.alert(t('isapiDeviceDetail.alerts.successTitle'), t('isapiDeviceDetail.alerts.rebootSent'));
            } catch (err) {
              Alert.alert(t('isapiDeviceDetail.alerts.rebootFailedTitle'), t('isapiDeviceDetail.alerts.rebootFailedMessage'));
            } finally {
              setRebooting(false);
            }
          },
        },
      ]
    );
  };

  // 高级管理: 恢复出厂设置
  const handleFactoryReset = () => {
    Alert.alert(
      t('isapiDeviceDetail.alerts.dangerTitle'),
      t('isapiDeviceDetail.alerts.factoryResetWarning'),
      [
        { text: t('isapiDeviceDetail.alerts.cancel'), style: 'cancel' },
        {
          text: t('isapiDeviceDetail.alerts.confirmReset'),
          style: 'destructive',
          onPress: () => {
            // 二次确认
            Alert.alert(
              t('isapiDeviceDetail.alerts.finalConfirmTitle'),
              t('isapiDeviceDetail.alerts.finalConfirmMessage'),
              [
                { text: t('isapiDeviceDetail.alerts.cancel'), style: 'cancel' },
                {
                  text: t('isapiDeviceDetail.alerts.factoryResetAction'),
                  style: 'destructive',
                  onPress: async () => {
                    setResetting(true);
                    try {
                      await isapiApiClient.factoryResetDevice(deviceId);
                      Alert.alert(t('isapiDeviceDetail.alerts.successTitle'), t('isapiDeviceDetail.alerts.factoryResetSent'));
                      navigation.goBack();
                    } catch (err) {
                      Alert.alert(t('isapiDeviceDetail.alerts.operationFailedTitle'), t('isapiDeviceDetail.alerts.factoryResetFailedMessage'));
                    } finally {
                      setResetting(false);
                    }
                  },
                },
              ]
            );
          },
        },
      ]
    );
  };

  if (loading) {
    return (
      <SafeAreaView style={styles.container}>
        <View style={styles.loadingContainer}>
          <ActivityIndicator size="large" color="#3182ce" />
          <Text style={styles.loadingText}>{t('isapiDeviceDetail.loading')}</Text>
        </View>
      </SafeAreaView>
    );
  }

  if (!device) {
    return (
      <SafeAreaView style={styles.container}>
        <View style={styles.errorContainer}>
          <Icon source="alert-circle" size={48} color="#e53e3e" />
          <Text style={styles.errorText}>{t('isapiDeviceDetail.notFound')}</Text>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      <ScrollView
        style={styles.scrollView}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={['#3182ce']} />
        }
      >
        {/* 设备状态卡片 */}
        <View style={styles.statusCard}>
          <View style={styles.statusHeader}>
            <Icon source="cctv" size={32} color="#3182ce" />
            <View style={styles.statusInfo}>
              <Text style={styles.deviceName}>{device.deviceName}</Text>
              <Text style={styles.deviceType}>{getDeviceTypeName(device.deviceType)}</Text>
            </View>
            <View style={[styles.statusBadge, { backgroundColor: getDeviceStatusColor(device.status) }]}>
              <Text style={styles.statusText}>{getDeviceStatusName(device.status)}</Text>
            </View>
          </View>

          <View style={styles.actionButtons}>
            <TouchableOpacity
              style={[styles.actionBtn, testing && styles.actionBtnDisabled]}
              onPress={handleTestConnection}
              disabled={testing}
            >
              {testing ? (
                <ActivityIndicator size="small" color="#3182ce" />
              ) : (
                <Icon source="lan-connect" size={20} color="#3182ce" />
              )}
              <Text style={styles.actionBtnText}>{t('isapiDeviceDetail.actions.testConnection')}</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[styles.actionBtn, syncing && styles.actionBtnDisabled]}
              onPress={handleSyncDevice}
              disabled={syncing}
            >
              {syncing ? (
                <ActivityIndicator size="small" color="#3182ce" />
              ) : (
                <Icon source="sync" size={20} color="#3182ce" />
              )}
              <Text style={styles.actionBtnText}>{t('isapiDeviceDetail.actions.syncInfo')}</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[styles.actionBtn, subscribed && styles.actionBtnActive]}
              onPress={handleToggleSubscription}
            >
              <Icon source={subscribed ? 'bell-ring' : 'bell-outline'} size={20} color={subscribed ? '#ffffff' : '#3182ce'} />
              <Text style={[styles.actionBtnText, subscribed && styles.actionBtnTextActive]}>
                {subscribed ? t('isapiDeviceDetail.actions.subscribed') : t('isapiDeviceDetail.actions.subscribeAlert')}
              </Text>
            </TouchableOpacity>
          </View>
        </View>

        {/* 设备信息 */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.deviceInfo')}</Text>
          <View style={styles.infoCard}>
            <InfoRow label={t('isapiDeviceDetail.info.ipAddress')} value={`${device.ipAddress}:${device.port}`} icon="ip-network" />
            <InfoRow label={t('isapiDeviceDetail.info.rtspPort')} value={device.rtspPort?.toString() || '554'} icon="video" />
            <InfoRow label={t('isapiDeviceDetail.info.model')} value={device.deviceModel || '-'} icon="tag" />
            <InfoRow label={t('isapiDeviceDetail.info.serialNumber')} value={device.serialNumber || '-'} icon="barcode" />
            <InfoRow label={t('isapiDeviceDetail.info.firmwareVersion')} value={device.firmwareVersion || '-'} icon="update" />
            <InfoRow label={t('isapiDeviceDetail.info.channelCount')} value={device.channelCount.toString()} icon="view-grid" />
            <InfoRow label={t('isapiDeviceDetail.info.username')} value={device.username} icon="account" />
            {/* 密码行带显示/隐藏按钮 */}
            <View style={styles.infoRow}>
              <View style={styles.infoLabel}>
                <Icon source="lock" size={16} color="#718096" />
                <Text style={styles.infoLabelText}>{t('isapiDeviceDetail.info.password')}</Text>
              </View>
              <View style={styles.passwordContainer}>
                <Text style={styles.infoValue}>
                  {showPassword && devicePassword ? devicePassword : '••••••'}
                </Text>
                <TouchableOpacity
                  onPress={handleTogglePasswordVisibility}
                  style={styles.passwordToggle}
                  disabled={fetchingPassword}
                >
                  {fetchingPassword ? (
                    <ActivityIndicator size="small" color="#718096" />
                  ) : (
                    <Icon
                      source={showPassword ? 'eye-off' : 'eye'}
                      size={18}
                      color="#718096"
                    />
                  )}
                </TouchableOpacity>
              </View>
            </View>
            <InfoRow label={t('isapiDeviceDetail.info.location')} value={device.locationDescription || '-'} icon="map-marker" />
          </View>
        </View>

        {/* 视频预览 */}
        {streams.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.videoPreview')}</Text>
            {streams.slice(0, 1).map((stream) => (
              <IsapiVideoPlayer
                key={stream.channelId}
                channelName={stream.channelName || t('isapiDeviceDetail.channelFallback', { id: stream.channelId })}
                rtspUrl={stream.mainStreamUrl}
                height={180}
                onError={(error) => console.warn('视频加载错误:', error)}
              />
            ))}
          </View>
        )}

        {/* 设备能力 */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.capabilities')}</Text>
          <View style={styles.capabilityRow}>
            <CapabilityBadge label={t('isapiDeviceDetail.capabilities.ptz')} enabled={device.supportsPtz} icon="pan" />
            <CapabilityBadge label={t('isapiDeviceDetail.capabilities.audio')} enabled={device.supportsAudio} icon="microphone" />
            <CapabilityBadge label={t('isapiDeviceDetail.capabilities.smart')} enabled={device.supportsSmart} icon="brain" />
          </View>
        </View>

        {/* 抓拍功能 */}
        <View style={styles.section}>
          <View style={styles.sectionHeader}>
            <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.capture')}</Text>
            <TouchableOpacity
              style={[styles.captureBtn, capturing && styles.captureBtnDisabled]}
              onPress={() => handleCapture(1)}
              disabled={capturing}
            >
              {capturing ? (
                <ActivityIndicator size="small" color="#ffffff" />
              ) : (
                <Icon source="camera" size={18} color="#ffffff" />
              )}
              <Text style={styles.captureBtnText}>{t('isapiDeviceDetail.captureButton')}</Text>
            </TouchableOpacity>
          </View>

          {capture && capture.success && capture.pictureBase64 && (
            <View style={styles.capturePreview}>
              <Image
                source={{ uri: `data:image/jpeg;base64,${capture.pictureBase64}` }}
                style={styles.captureImage}
                resizeMode="contain"
              />
              <Text style={styles.captureTime}>
                {t('isapiDeviceDetail.captureTime', { time: new Date(capture.captureTime).toLocaleString() })}
              </Text>
            </View>
          )}
        </View>

        {/* 流媒体地址 */}
        {streams.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.streams')}</Text>
            {streams.map((stream) => (
              <View key={stream.channelId} style={styles.streamCard}>
                <Text style={styles.streamChannel}>{t('isapiDeviceDetail.channelTitle', { id: stream.channelId, name: stream.channelName })}</Text>
                <View style={styles.streamUrls}>
                  <Text style={styles.streamLabel}>{t('isapiDeviceDetail.mainStream')}</Text>
                  <Text style={styles.streamUrl} numberOfLines={1}>{stream.mainStreamUrl}</Text>
                  <Text style={styles.streamLabel}>{t('isapiDeviceDetail.subStream')}</Text>
                  <Text style={styles.streamUrl} numberOfLines={1}>{stream.subStreamUrl}</Text>
                </View>
              </View>
            ))}
          </View>
        )}

        {/* 最近告警 */}
        {recentEvents.length > 0 && (
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.recentAlerts')}</Text>
            {recentEvents.map((event) => (
              <View key={event.id} style={styles.eventCard}>
                {/* 告警头部信息 */}
                <View style={styles.eventHeader}>
                  <View style={[styles.eventSeverity, { backgroundColor: getEventSeverityColor(event.severity) }]} />
                  <View style={styles.eventContent}>
                    <View style={styles.eventTitleRow}>
                      <Text style={styles.eventType}>{event.eventTypeName}</Text>
                      {/* AI威胁等级徽章 */}
                      {event.aiAnalyzed && event.aiAnalysisResult && (
                        <View style={[
                          styles.threatLevelBadge,
                          { backgroundColor: getThreatLevelColor(event.aiAnalysisResult.threatLevel) }
                        ]}>
                          <Text style={styles.threatLevelText}>
                            {t(`isapiDeviceDetail.threat.${event.aiAnalysisResult.threatLevel}`, { defaultValue: t('isapiDeviceDetail.threat.NONE') })}
                          </Text>
                        </View>
                      )}
                    </View>
                    <Text style={styles.eventTime}>
                      {new Date(event.eventTime).toLocaleString()}
                    </Text>
                  </View>
                  {event.processed && (
                    <Icon source="check-circle" size={18} color="#48bb78" />
                  )}
                </View>

                {/* 告警图片缩略图 */}
                {event.pictureUrl && (
                  <View style={styles.eventImageContainer}>
                    <Image
                      source={{ uri: event.pictureUrl }}
                      style={styles.eventImage}
                      resizeMode="cover"
                    />
                  </View>
                )}

                {/* AI分析结果区域 */}
                {event.aiAnalyzed && event.aiAnalysisResult && (
                  <View style={styles.aiAnalysisSection}>
                    <View style={styles.aiAnalysisHeader}>
                      <Icon source="brain" size={14} color="#3182ce" />
                      <Text style={styles.aiAnalysisTitle}>{t('isapiDeviceDetail.aiAnalysis')}</Text>
                    </View>

                    {/* 检测对象chips */}
                    {event.aiAnalysisResult.detectedObjects.length > 0 && (
                      <View style={styles.detectedObjectsRow}>
                        <Text style={styles.detectedObjectsLabel}>{t('isapiDeviceDetail.detectedObjects')}</Text>
                        <View style={styles.objectChipsContainer}>
                          {event.aiAnalysisResult.detectedObjects.map((obj, index) => (
                            <View key={index} style={styles.objectChip}>
                              <Text style={styles.objectChipText}>{obj}</Text>
                            </View>
                          ))}
                        </View>
                      </View>
                    )}

                    {/* 风险评估描述 */}
                    {event.aiAnalysisResult.riskAssessment && (
                      <View style={styles.riskAssessmentRow}>
                        <Text style={styles.riskAssessmentLabel}>{t('isapiDeviceDetail.riskAssessment')}</Text>
                        <Text style={styles.riskAssessmentText} numberOfLines={2}>
                          {event.aiAnalysisResult.riskAssessment}
                        </Text>
                      </View>
                    )}
                  </View>
                )}
              </View>
            ))}
          </View>
        )}

        {/* 高级管理 */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.advanced')}</Text>
          <View style={styles.advancedCard}>
            {/* 修改密码 */}
            <TouchableOpacity
              style={styles.advancedBtn}
              onPress={() => setPasswordModalVisible(true)}
            >
              <View style={styles.advancedBtnIcon}>
                <Icon source="key-variant" size={20} color="#3182ce" />
              </View>
              <View style={styles.advancedBtnContent}>
                <Text style={styles.advancedBtnTitle}>{t('isapiDeviceDetail.advanced.changePasswordTitle')}</Text>
                <Text style={styles.advancedBtnDesc}>{t('isapiDeviceDetail.advanced.changePasswordDesc')}</Text>
              </View>
              <Icon source="chevron-right" size={20} color="#a0aec0" />
            </TouchableOpacity>

            {/* 重启设备 */}
            <TouchableOpacity
              style={[styles.advancedBtn, rebooting && styles.advancedBtnDisabled]}
              onPress={handleReboot}
              disabled={rebooting}
            >
              <View style={[styles.advancedBtnIcon, { backgroundColor: '#fef3c7' }]}>
                {rebooting ? (
                  <ActivityIndicator size="small" color="#d97706" />
                ) : (
                  <Icon source="restart" size={20} color="#d97706" />
                )}
              </View>
              <View style={styles.advancedBtnContent}>
                <Text style={styles.advancedBtnTitle}>{t('isapiDeviceDetail.advanced.rebootTitle')}</Text>
                <Text style={styles.advancedBtnDesc}>{t('isapiDeviceDetail.advanced.rebootDesc')}</Text>
              </View>
              <Icon source="chevron-right" size={20} color="#a0aec0" />
            </TouchableOpacity>

            {/* 恢复出厂设置 */}
            <TouchableOpacity
              style={[styles.advancedBtn, styles.advancedBtnDanger, resetting && styles.advancedBtnDisabled]}
              onPress={handleFactoryReset}
              disabled={resetting}
            >
              <View style={[styles.advancedBtnIcon, { backgroundColor: '#fee2e2' }]}>
                {resetting ? (
                  <ActivityIndicator size="small" color="#e53e3e" />
                ) : (
                  <Icon source="backup-restore" size={20} color="#e53e3e" />
                )}
              </View>
              <View style={styles.advancedBtnContent}>
                <Text style={[styles.advancedBtnTitle, { color: '#e53e3e' }]}>{t('isapiDeviceDetail.advanced.factoryResetTitle')}</Text>
                <Text style={styles.advancedBtnDesc}>{t('isapiDeviceDetail.advanced.factoryResetDesc')}</Text>
              </View>
              <Icon source="chevron-right" size={20} color="#fca5a5" />
            </TouchableOpacity>
          </View>
        </View>

        {/* 危险操作 */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{t('isapiDeviceDetail.sections.dangerZone')}</Text>
          <TouchableOpacity style={styles.deleteBtn} onPress={handleDelete}>
            <Icon source="delete" size={20} color="#e53e3e" />
            <Text style={styles.deleteBtnText}>{t('isapiDeviceDetail.deleteDevice')}</Text>
          </TouchableOpacity>
        </View>

        <View style={styles.bottomSpacer} />
      </ScrollView>

      {/* 修改密码弹窗 */}
      <Modal
        visible={passwordModalVisible}
        transparent
        animationType="fade"
        onRequestClose={() => setPasswordModalVisible(false)}
      >
        <KeyboardAvoidingView
          behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
          style={styles.modalOverlay}
        >
          <View style={styles.modalContent}>
            <View style={styles.modalHeader}>
              <Text style={styles.modalTitle}>{t('isapiDeviceDetail.passwordModal.title')}</Text>
              <TouchableOpacity
                onPress={() => {
                  setPasswordModalVisible(false);
                  setNewPassword('');
                  setConfirmPassword('');
                }}
                style={styles.modalCloseBtn}
              >
                <Icon source="close" size={24} color="#718096" />
              </TouchableOpacity>
            </View>

            <View style={styles.modalBody}>
              <Text style={styles.inputLabel}>{t('isapiDeviceDetail.passwordModal.newPasswordLabel')}</Text>
              <TextInput
                style={styles.textInput}
                value={newPassword}
                onChangeText={setNewPassword}
                placeholder={t('isapiDeviceDetail.passwordModal.newPasswordPlaceholder')}
                placeholderTextColor="#a0aec0"
                secureTextEntry
                autoCapitalize="none"
              />

              <Text style={[styles.inputLabel, { marginTop: 16 }]}>{t('isapiDeviceDetail.passwordModal.confirmPasswordLabel')}</Text>
              <TextInput
                style={styles.textInput}
                value={confirmPassword}
                onChangeText={setConfirmPassword}
                placeholder={t('isapiDeviceDetail.passwordModal.confirmPasswordPlaceholder')}
                placeholderTextColor="#a0aec0"
                secureTextEntry
                autoCapitalize="none"
              />

              <Text style={styles.passwordHint}>
                {t('isapiDeviceDetail.passwordModal.hint')}
              </Text>
            </View>

            <View style={styles.modalFooter}>
              <TouchableOpacity
                style={styles.modalCancelBtn}
                onPress={() => {
                  setPasswordModalVisible(false);
                  setNewPassword('');
                  setConfirmPassword('');
                }}
              >
                <Text style={styles.modalCancelBtnText}>{t('isapiDeviceDetail.passwordModal.cancel')}</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.modalConfirmBtn, changingPassword && styles.modalConfirmBtnDisabled]}
                onPress={handleChangePassword}
                disabled={changingPassword}
              >
                {changingPassword ? (
                  <ActivityIndicator size="small" color="#ffffff" />
                ) : (
                  <Text style={styles.modalConfirmBtnText}>{t('isapiDeviceDetail.passwordModal.confirm')}</Text>
                )}
              </TouchableOpacity>
            </View>
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </SafeAreaView>
  );
}

// 信息行组件
function InfoRow({ label, value, icon }: { label: string; value: string; icon: string }) {
  return (
    <View style={styles.infoRow}>
      <View style={styles.infoLabel}>
        <Icon source={icon} size={16} color="#718096" />
        <Text style={styles.infoLabelText}>{label}</Text>
      </View>
      <Text style={styles.infoValue}>{value}</Text>
    </View>
  );
}

// 能力徽章组件
function CapabilityBadge({ label, enabled, icon }: { label: string; enabled?: boolean; icon: string }) {
  return (
    <View style={[styles.capabilityBadge, enabled && styles.capabilityBadgeEnabled]}>
      <Icon source={icon} size={18} color={enabled ? '#48bb78' : '#a0aec0'} />
      <Text style={[styles.capabilityText, enabled && styles.capabilityTextEnabled]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f7fa',
  },
  scrollView: {
    flex: 1,
  },
  loadingContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  loadingText: {
    marginTop: 12,
    fontSize: 14,
    color: '#718096',
  },
  errorContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  errorText: {
    marginTop: 12,
    fontSize: 16,
    color: '#e53e3e',
  },
  statusCard: {
    backgroundColor: '#ffffff',
    margin: 16,
    padding: 16,
    borderRadius: 12,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.06,
    shadowRadius: 4,
    elevation: 2,
  },
  statusHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 16,
  },
  statusInfo: {
    flex: 1,
    marginLeft: 12,
  },
  deviceName: {
    fontSize: 18,
    fontWeight: '600',
    color: '#2d3748',
  },
  deviceType: {
    fontSize: 14,
    color: '#718096',
    marginTop: 2,
  },
  statusBadge: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 16,
  },
  statusText: {
    fontSize: 12,
    color: '#ffffff',
    fontWeight: '600',
  },
  actionButtons: {
    flexDirection: 'row',
    gap: 8,
  },
  actionBtn: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#ebf8ff',
    paddingVertical: 10,
    borderRadius: 8,
    gap: 6,
  },
  actionBtnDisabled: {
    opacity: 0.6,
  },
  actionBtnActive: {
    backgroundColor: '#3182ce',
  },
  actionBtnText: {
    fontSize: 13,
    color: '#3182ce',
    fontWeight: '500',
  },
  actionBtnTextActive: {
    color: '#ffffff',
  },
  section: {
    marginHorizontal: 16,
    marginBottom: 16,
  },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 12,
  },
  sectionTitle: {
    fontSize: 16,
    fontWeight: '600',
    color: '#2d3748',
    marginBottom: 12,
  },
  infoCard: {
    backgroundColor: '#ffffff',
    borderRadius: 12,
    padding: 16,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.05,
    shadowRadius: 2,
    elevation: 1,
  },
  infoRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 10,
    borderBottomWidth: 1,
    borderBottomColor: '#f0f0f0',
  },
  infoLabel: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  infoLabelText: {
    marginLeft: 8,
    fontSize: 14,
    color: '#718096',
  },
  infoValue: {
    fontSize: 14,
    color: '#2d3748',
    fontWeight: '500',
    maxWidth: '50%',
    textAlign: 'right',
  },
  capabilityRow: {
    flexDirection: 'row',
    gap: 12,
  },
  capabilityBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#ffffff',
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
    gap: 6,
  },
  capabilityBadgeEnabled: {
    backgroundColor: '#c6f6d5',
  },
  capabilityText: {
    fontSize: 13,
    color: '#a0aec0',
  },
  capabilityTextEnabled: {
    color: '#276749',
  },
  captureBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#3182ce',
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 6,
    gap: 6,
  },
  captureBtnDisabled: {
    opacity: 0.6,
  },
  captureBtnText: {
    fontSize: 13,
    color: '#ffffff',
    fontWeight: '500',
  },
  capturePreview: {
    backgroundColor: '#000000',
    borderRadius: 8,
    overflow: 'hidden',
  },
  captureImage: {
    width: '100%',
    height: 200,
  },
  captureTime: {
    fontSize: 12,
    color: '#a0aec0',
    textAlign: 'center',
    padding: 8,
    backgroundColor: '#1a202c',
  },
  streamCard: {
    backgroundColor: '#ffffff',
    borderRadius: 8,
    padding: 12,
    marginBottom: 8,
  },
  streamChannel: {
    fontSize: 14,
    fontWeight: '600',
    color: '#2d3748',
    marginBottom: 8,
  },
  streamUrls: {
    gap: 4,
  },
  streamLabel: {
    fontSize: 12,
    color: '#718096',
  },
  streamUrl: {
    fontSize: 11,
    color: '#4a5568',
    fontFamily: 'monospace',
    marginBottom: 4,
  },
  eventCard: {
    backgroundColor: '#ffffff',
    borderRadius: 8,
    padding: 12,
    marginBottom: 8,
    overflow: 'hidden',
  },
  eventHeader: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  eventSeverity: {
    width: 4,
    height: 32,
    borderRadius: 2,
    marginRight: 12,
  },
  eventContent: {
    flex: 1,
  },
  eventTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  eventType: {
    fontSize: 14,
    fontWeight: '500',
    color: '#2d3748',
  },
  eventTime: {
    fontSize: 12,
    color: '#718096',
    marginTop: 2,
  },
  // AI威胁等级徽章
  threatLevelBadge: {
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 4,
  },
  threatLevelText: {
    fontSize: 10,
    fontWeight: '600',
    color: '#ffffff',
  },
  // 告警图片
  eventImageContainer: {
    marginTop: 10,
    borderRadius: 6,
    overflow: 'hidden',
    backgroundColor: '#f7fafc',
  },
  eventImage: {
    width: '100%',
    height: 120,
  },
  // AI分析区域
  aiAnalysisSection: {
    marginTop: 10,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: '#e2e8f0',
  },
  aiAnalysisHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    marginBottom: 8,
  },
  aiAnalysisTitle: {
    fontSize: 12,
    fontWeight: '600',
    color: '#3182ce',
  },
  detectedObjectsRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    marginBottom: 6,
  },
  detectedObjectsLabel: {
    fontSize: 12,
    color: '#718096',
    marginRight: 8,
    marginTop: 2,
  },
  objectChipsContainer: {
    flex: 1,
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 6,
  },
  objectChip: {
    backgroundColor: '#ebf8ff',
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 4,
  },
  objectChipText: {
    fontSize: 11,
    color: '#2b6cb0',
    fontWeight: '500',
  },
  riskAssessmentRow: {
    marginTop: 4,
  },
  riskAssessmentLabel: {
    fontSize: 12,
    color: '#718096',
    marginBottom: 2,
  },
  riskAssessmentText: {
    fontSize: 12,
    color: '#4a5568',
    lineHeight: 18,
  },
  deleteBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#fff5f5',
    padding: 14,
    borderRadius: 8,
    gap: 8,
  },
  deleteBtnText: {
    fontSize: 14,
    color: '#e53e3e',
    fontWeight: '500',
  },
  bottomSpacer: {
    height: 40,
  },
  // 密码显示/隐藏
  passwordContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  passwordToggle: {
    padding: 4,
  },
  // 高级管理样式
  advancedCard: {
    backgroundColor: '#ffffff',
    borderRadius: 12,
    overflow: 'hidden',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.05,
    shadowRadius: 2,
    elevation: 1,
  },
  advancedBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 16,
    borderBottomWidth: 1,
    borderBottomColor: '#f0f0f0',
  },
  advancedBtnDisabled: {
    opacity: 0.6,
  },
  advancedBtnDanger: {
    borderBottomWidth: 0,
  },
  advancedBtnIcon: {
    width: 40,
    height: 40,
    borderRadius: 10,
    backgroundColor: '#ebf8ff',
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 12,
  },
  advancedBtnContent: {
    flex: 1,
  },
  advancedBtnTitle: {
    fontSize: 15,
    fontWeight: '500',
    color: '#2d3748',
  },
  advancedBtnDesc: {
    fontSize: 12,
    color: '#718096',
    marginTop: 2,
  },
  // 弹窗样式
  modalOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0, 0, 0, 0.5)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
  },
  modalContent: {
    backgroundColor: '#ffffff',
    borderRadius: 16,
    width: '100%',
    maxWidth: 400,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.15,
    shadowRadius: 12,
    elevation: 8,
  },
  modalHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: 20,
    borderBottomWidth: 1,
    borderBottomColor: '#f0f0f0',
  },
  modalTitle: {
    fontSize: 18,
    fontWeight: '600',
    color: '#2d3748',
  },
  modalCloseBtn: {
    padding: 4,
  },
  modalBody: {
    padding: 20,
  },
  inputLabel: {
    fontSize: 14,
    fontWeight: '500',
    color: '#4a5568',
    marginBottom: 8,
  },
  textInput: {
    backgroundColor: '#f7fafc',
    borderWidth: 1,
    borderColor: '#e2e8f0',
    borderRadius: 8,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 15,
    color: '#2d3748',
  },
  passwordHint: {
    fontSize: 12,
    color: '#718096',
    marginTop: 12,
  },
  modalFooter: {
    flexDirection: 'row',
    padding: 20,
    paddingTop: 0,
    gap: 12,
  },
  modalCancelBtn: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 8,
    backgroundColor: '#f7fafc',
    alignItems: 'center',
  },
  modalCancelBtnText: {
    fontSize: 15,
    fontWeight: '500',
    color: '#718096',
  },
  modalConfirmBtn: {
    flex: 1,
    paddingVertical: 12,
    borderRadius: 8,
    backgroundColor: '#3182ce',
    alignItems: 'center',
  },
  modalConfirmBtnDisabled: {
    opacity: 0.6,
  },
  modalConfirmBtnText: {
    fontSize: 15,
    fontWeight: '600',
    color: '#ffffff',
  },
});

export default IsapiDeviceDetailScreen;
