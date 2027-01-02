/**
 * ISAPI 设备配置向导页面
 * 完整的设备配置流程：扫描 -> 选择 -> 激活 -> 网络配置 -> 推送配置 -> 完成
 */
import React, { useState, useCallback, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ActivityIndicator,
  FlatList,
  TextInput,
  Alert,
  ScrollView,
  Platform,
  Animated,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useNavigation } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { Icon, Switch } from 'react-native-paper';
import { useTranslation } from 'react-i18next';
import isapiApiClient, {
  CreateIsapiDeviceRequest,
  getDeviceTypeName,
} from '../../../services/api/isapiApiClient';
import LocalDeviceDiscovery, {
  DiscoveredDevice,
  DiscoveryProgress,
} from '../../../services/network/LocalDeviceDiscoveryService';

// Navigation types
type IsapiStackParamList = {
  IsapiDeviceList: undefined;
  DeviceSetupWizard: undefined;
};

type NavigationProp = NativeStackNavigationProp<IsapiStackParamList, 'DeviceSetupWizard'>;

// Wizard step definitions
type WizardStep = 'scan' | 'activate' | 'network' | 'push' | 'complete';

const WIZARD_STEPS: { key: WizardStep; icon: string }[] = [
  { key: 'scan', icon: 'radar' },
  { key: 'activate', icon: 'key' },
  { key: 'network', icon: 'lan' },
  { key: 'push', icon: 'bell' },
  { key: 'complete', icon: 'check-circle' },
];

// Extended device type with activation status
interface WizardDevice extends DiscoveredDevice {
  activated?: boolean;
  password?: string;
  networkConfig?: {
    ipAddress: string;
    subnetMask: string;
    gateway: string;
    dhcp: boolean;
  };
  pushConfig?: {
    motionDetection: boolean;
    lineCrossing: boolean;
    fieldDetection: boolean;
  };
}

export function DeviceSetupWizardScreen() {
  const { t } = useTranslation('management');
  const navigation = useNavigation<NavigationProp>();

  // Wizard state
  const [currentStep, setCurrentStep] = useState<WizardStep>('scan');
  const [stepAnimation] = useState(new Animated.Value(0));

  // Step 1: Scan state
  const [scanning, setScanning] = useState(false);
  const [networkCIDR, setNetworkCIDR] = useState('');
  const [discoveredDevices, setDiscoveredDevices] = useState<WizardDevice[]>([]);
  const [selectedDevice, setSelectedDevice] = useState<WizardDevice | null>(null);
  const [scanProgress, setScanProgress] = useState<DiscoveryProgress | null>(null);
  const [scanError, setScanError] = useState<string | null>(null);

  // Step 2: Activation state
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [activating, setActivating] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  // Step 3: Network state
  const [useDhcp, setUseDhcp] = useState(true);
  const [ipAddress, setIpAddress] = useState('');
  const [subnetMask, setSubnetMask] = useState('255.255.255.0');
  const [gateway, setGateway] = useState('');
  const [configuringNetwork, setConfiguringNetwork] = useState(false);

  // Step 4: Push state
  const [enableMotionDetection, setEnableMotionDetection] = useState(true);
  const [enableLineCrossing, setEnableLineCrossing] = useState(false);
  const [enableFieldDetection, setEnableFieldDetection] = useState(false);
  const [configuringPush, setConfiguringPush] = useState(false);

  // Step 5: Complete state
  const [registering, setRegistering] = useState(false);
  const [registerError, setRegisterError] = useState<string | null>(null);
  const [registerSuccess, setRegisterSuccess] = useState(false);

  // Initialize network CIDR
  useEffect(() => {
    LocalDeviceDiscovery.getCurrentNetworkCIDR().then((cidr) => {
      if (cidr) {
        setNetworkCIDR(cidr);
      } else {
        setNetworkCIDR('192.168.1.0/24');
      }
    });
  }, []);

  // Animate step transition
  const animateStepTransition = useCallback(() => {
    stepAnimation.setValue(0);
    Animated.timing(stepAnimation, {
      toValue: 1,
      duration: 300,
      useNativeDriver: true,
    }).start();
  }, [stepAnimation]);

  // Navigate to next step
  const goToNextStep = useCallback(() => {
    const currentIndex = WIZARD_STEPS.findIndex(s => s.key === currentStep);
    const nextStep = WIZARD_STEPS[currentIndex + 1];
    if (currentIndex < WIZARD_STEPS.length - 1 && nextStep) {
      setCurrentStep(nextStep.key);
      animateStepTransition();
    }
  }, [currentStep, animateStepTransition]);

  // Navigate to previous step
  const goToPreviousStep = useCallback(() => {
    const currentIndex = WIZARD_STEPS.findIndex(s => s.key === currentStep);
    const prevStep = WIZARD_STEPS[currentIndex - 1];
    if (currentIndex > 0 && prevStep) {
      setCurrentStep(prevStep.key);
      animateStepTransition();
    }
  }, [currentStep, animateStepTransition]);

  // Get current step index
  const getCurrentStepIndex = () => WIZARD_STEPS.findIndex(s => s.key === currentStep);

  // ==================== Step 1: Scan Devices ====================

  const handleScan = useCallback(async () => {
    if (!networkCIDR.trim()) {
      Alert.alert(t('deviceSetupWizard.alerts.tipTitle'), t('deviceSetupWizard.alerts.cidrRequired'));
      return;
    }

    const validation = LocalDeviceDiscovery.validateCIDR(networkCIDR);
    if (!validation.valid) {
      Alert.alert(t('deviceSetupWizard.alerts.formatErrorTitle'), validation.error || t('deviceSetupWizard.alerts.cidrInvalid'));
      return;
    }

    try {
      setScanning(true);
      setScanError(null);
      setDiscoveredDevices([]);
      setSelectedDevice(null);
      setScanProgress(null);

      const devices = await LocalDeviceDiscovery.discoverDevices({
        networkCIDR: networkCIDR.trim(),
        timeout: 3000,
        ports: [80, 443, 8000, 8080],
        maxConcurrent: 25,
        onProgress: (progress) => {
          setScanProgress(progress);
        },
      });

      // Convert to WizardDevice with mock activation status
      const wizardDevices: WizardDevice[] = devices.map(d => ({
        ...d,
        // In real implementation, this would be determined by the device
        activated: d.authRequired,
      }));

      setDiscoveredDevices(wizardDevices);

      if (devices.length === 0) {
        Alert.alert(
          t('deviceSetupWizard.alerts.scanCompleteTitle'),
          t('deviceSetupWizard.alerts.scanNoDevices')
        );
      }
    } catch (err) {
      console.error('设备扫描失败:', err);
      setScanError(t('deviceSetupWizard.alerts.scanFailed'));
    } finally {
      setScanning(false);
      setScanProgress(null);
    }
  }, [networkCIDR, t]);

  const handleSelectDevice = (device: WizardDevice) => {
    setSelectedDevice(device);
    // Pre-fill IP address for network config
    setIpAddress(device.ipAddress);
    // Extract gateway from IP (assume .1)
    const ipParts = device.ipAddress.split('.');
    if (ipParts.length === 4) {
      setGateway(`${ipParts[0]}.${ipParts[1]}.${ipParts[2]}.1`);
    }
  };

  const handleConfirmDeviceSelection = () => {
    if (!selectedDevice) {
      Alert.alert(t('deviceSetupWizard.alerts.tipTitle'), t('deviceSetupWizard.alerts.selectDeviceRequired'));
      return;
    }

    // If device is not activated, go to activation step
    // Otherwise, skip to network config
    if (!selectedDevice.activated) {
      goToNextStep(); // Go to activate
    } else {
      // Skip activation, go to network
      setCurrentStep('network');
      animateStepTransition();
    }
  };

  // ==================== Step 2: Activate Device ====================

  const validatePassword = (password: string): { valid: boolean; errors: string[] } => {
    const errors: string[] = [];

    if (password.length < 8) {
      errors.push(t('deviceSetupWizard.validation.minLen'));
    }
    if (password.length > 16) {
      errors.push(t('deviceSetupWizard.validation.maxLen'));
    }
    if (!/[A-Z]/.test(password)) {
      errors.push(t('deviceSetupWizard.validation.needUpper'));
    }
    if (!/[a-z]/.test(password)) {
      errors.push(t('deviceSetupWizard.validation.needLower'));
    }
    if (!/[0-9]/.test(password)) {
      errors.push(t('deviceSetupWizard.validation.needDigit'));
    }

    return { valid: errors.length === 0, errors };
  };

  const handleActivateDevice = async () => {
    if (!newPassword) {
      Alert.alert(t('deviceSetupWizard.alerts.tipTitle'), t('deviceSetupWizard.alerts.passwordRequired'));
      return;
    }

    if (newPassword !== confirmPassword) {
      Alert.alert(t('deviceSetupWizard.alerts.tipTitle'), t('deviceSetupWizard.alerts.passwordMismatch'));
      return;
    }

    const validation = validatePassword(newPassword);
    if (!validation.valid) {
      Alert.alert(t('deviceSetupWizard.alerts.passwordInvalidTitle'), validation.errors.join('\n'));
      return;
    }

    try {
      setActivating(true);

      // In real implementation, this would call SADP activation API
      // For now, simulate activation
      await new Promise(resolve => setTimeout(resolve, 2000));

      // Update selected device
      if (selectedDevice) {
        setSelectedDevice({
          ...selectedDevice,
          activated: true,
          password: newPassword,
        });
      }

      Alert.alert(t('deviceSetupWizard.alerts.activateSuccessTitle'), t('deviceSetupWizard.alerts.activateSuccessMessage'), [
        { text: t('deviceSetupWizard.alerts.continueConfig'), onPress: goToNextStep },
      ]);
    } catch (err) {
      console.error('激活设备失败:', err);
      Alert.alert(t('deviceSetupWizard.alerts.activateFailedTitle'), t('deviceSetupWizard.alerts.activateFailedMessage'));
    } finally {
      setActivating(false);
    }
  };

  const handleSkipActivation = () => {
    Alert.alert(
      t('deviceSetupWizard.alerts.skipActivateTitle'),
      t('deviceSetupWizard.alerts.skipActivateMessage'),
      [
        { text: t('deviceSetupWizard.alerts.cancel'), style: 'cancel' },
        {
          text: t('deviceSetupWizard.alerts.skip'),
          onPress: () => {
            if (selectedDevice) {
              setSelectedDevice({ ...selectedDevice, activated: true });
            }
            goToNextStep();
          },
        },
      ]
    );
  };

  // ==================== Step 3: Network Configuration ====================

  const validateIpAddress = (ip: string): boolean => {
    const parts = ip.split('.');
    if (parts.length !== 4) return false;
    return parts.every(part => {
      const num = parseInt(part, 10);
      return !isNaN(num) && num >= 0 && num <= 255;
    });
  };

  const handleConfigureNetwork = async () => {
    if (!useDhcp) {
      if (!validateIpAddress(ipAddress)) {
        Alert.alert(t('deviceSetupWizard.alerts.tipTitle'), t('deviceSetupWizard.alerts.ipInvalid'));
        return;
      }
      if (!validateIpAddress(subnetMask)) {
        Alert.alert(t('deviceSetupWizard.alerts.tipTitle'), t('deviceSetupWizard.alerts.subnetInvalid'));
        return;
      }
      if (!validateIpAddress(gateway)) {
        Alert.alert(t('deviceSetupWizard.alerts.tipTitle'), t('deviceSetupWizard.alerts.gatewayInvalid'));
        return;
      }
    }

    try {
      setConfiguringNetwork(true);

      // In real implementation, this would configure device network via ISAPI
      // For now, simulate configuration
      await new Promise(resolve => setTimeout(resolve, 1500));

      // Update selected device
      if (selectedDevice) {
        setSelectedDevice({
          ...selectedDevice,
          networkConfig: {
            ipAddress: useDhcp ? selectedDevice.ipAddress : ipAddress,
            subnetMask,
            gateway,
            dhcp: useDhcp,
          },
        });
      }

      goToNextStep();
    } catch (err) {
      console.error('网络配置失败:', err);
      Alert.alert(t('deviceSetupWizard.alerts.configFailedTitle'), t('deviceSetupWizard.alerts.networkConfigFailed'));
    } finally {
      setConfiguringNetwork(false);
    }
  };

  const handleSkipNetworkConfig = () => {
    // Update with current values
    if (selectedDevice) {
      setSelectedDevice({
        ...selectedDevice,
        networkConfig: {
          ipAddress: selectedDevice.ipAddress,
          subnetMask: '255.255.255.0',
          gateway: '',
          dhcp: true,
        },
      });
    }
    goToNextStep();
  };

  // ==================== Step 4: Push Configuration ====================

  const handleConfigurePush = async () => {
    try {
      setConfiguringPush(true);

      // In real implementation, this would configure push settings via ISAPI
      // For now, simulate configuration
      await new Promise(resolve => setTimeout(resolve, 1500));

      // Update selected device
      if (selectedDevice) {
        setSelectedDevice({
          ...selectedDevice,
          pushConfig: {
            motionDetection: enableMotionDetection,
            lineCrossing: enableLineCrossing,
            fieldDetection: enableFieldDetection,
          },
        });
      }

      goToNextStep();
    } catch (err) {
      console.error('推送配置失败:', err);
      Alert.alert(t('deviceSetupWizard.alerts.configFailedTitle'), t('deviceSetupWizard.alerts.pushConfigFailed'));
    } finally {
      setConfiguringPush(false);
    }
  };

  const handleSkipPushConfig = () => {
    if (selectedDevice) {
      setSelectedDevice({
        ...selectedDevice,
        pushConfig: {
          motionDetection: false,
          lineCrossing: false,
          fieldDetection: false,
        },
      });
    }
    goToNextStep();
  };

  // ==================== Step 5: Register Device ====================

  const handleRegisterDevice = async () => {
    if (!selectedDevice) {
      Alert.alert(t('deviceSetupWizard.alerts.errorTitle'), t('deviceSetupWizard.alerts.noDeviceSelected'));
      return;
    }

    try {
      setRegistering(true);
      setRegisterError(null);

      const request: CreateIsapiDeviceRequest = {
        deviceName: selectedDevice.deviceName || `${selectedDevice.manufacturer}_${selectedDevice.ipAddress}`,
        deviceType: (selectedDevice.deviceType as 'IPC' | 'NVR' | 'DVR' | 'ENCODER') || 'IPC',
        deviceModel: selectedDevice.deviceModel,
        serialNumber: selectedDevice.serialNumber,
        ipAddress: selectedDevice.networkConfig?.ipAddress || selectedDevice.ipAddress,
        port: selectedDevice.port,
        protocol: 'HTTP',
        username: 'admin',
        password: selectedDevice.password || newPassword || 'admin123',
        locationDescription: '',
      };

      await isapiApiClient.createIsapiDevice(request);
      setRegisterSuccess(true);
    } catch (err) {
      console.error('注册设备失败:', err);
      setRegisterError(t('deviceSetupWizard.alerts.registerFailed'));
    } finally {
      setRegistering(false);
    }
  };

  const handleFinish = () => {
    navigation.navigate('IsapiDeviceList');
  };

  // ==================== Render Functions ====================

  const renderStepIndicator = () => {
    const currentIndex = getCurrentStepIndex();

    return (
      <View style={styles.stepIndicator}>
        {WIZARD_STEPS.map((step, index) => {
          const isCompleted = index < currentIndex;
          const isCurrent = index === currentIndex;

          return (
            <React.Fragment key={step.key}>
              <View style={styles.stepItem}>
                <View
                  style={[
                    styles.stepCircle,
                    isCompleted && styles.stepCircleCompleted,
                    isCurrent && styles.stepCircleCurrent,
                  ]}
                >
                  {isCompleted ? (
                    <Icon source="check" size={16} color="#ffffff" />
                  ) : (
                    <Icon
                      source={step.icon}
                      size={16}
                      color={isCurrent ? '#ffffff' : '#a0aec0'}
                    />
                  )}
                </View>
                <Text
                  style={[
                    styles.stepLabel,
                    (isCompleted || isCurrent) && styles.stepLabelActive,
                  ]}
                  numberOfLines={1}
                >
                  {t(`deviceSetupWizard.steps.${step.key}`)}
                </Text>
              </View>
              {index < WIZARD_STEPS.length - 1 && (
                <View
                  style={[
                    styles.stepConnector,
                    isCompleted && styles.stepConnectorCompleted,
                  ]}
                />
              )}
            </React.Fragment>
          );
        })}
      </View>
    );
  };

  const renderScanStep = () => {
    const getDeviceIcon = (type: string): string => {
      const icons: Record<string, string> = {
        IPC: 'cctv',
        NVR: 'server',
        DVR: 'harddisk',
        ENCODER: 'video-box',
      };
      return icons[type] || 'camera';
    };

    return (
      <View style={styles.stepContent}>
        <Text style={styles.stepTitle}>{t('deviceSetupWizard.scan.title')}</Text>
        <Text style={styles.stepDescription}>
          {t('deviceSetupWizard.scan.description')}
        </Text>

        {/* Scan input */}
        <View style={styles.scanInputContainer}>
          <View style={styles.inputWrapper}>
            <Icon source="lan" size={20} color="#718096" />
            <TextInput
              style={styles.input}
              value={networkCIDR}
              onChangeText={setNetworkCIDR}
              placeholder={t('deviceSetupWizard.scan.placeholder')}
              keyboardType="default"
              autoCapitalize="none"
              editable={!scanning}
            />
          </View>
          <TouchableOpacity
            style={[styles.scanButton, scanning && styles.scanButtonDisabled]}
            onPress={handleScan}
            disabled={scanning}
          >
            {scanning ? (
              <ActivityIndicator size="small" color="#ffffff" />
            ) : (
              <>
                <Icon source="radar" size={18} color="#ffffff" />
                <Text style={styles.scanButtonText}>{t('deviceSetupWizard.scan.button')}</Text>
              </>
            )}
          </TouchableOpacity>
        </View>

        {/* Scan progress */}
        {scanning && scanProgress && (
          <View style={styles.progressContainer}>
            <View style={styles.progressBar}>
              <View
                style={[styles.progressFill, { width: `${scanProgress.percentage}%` }]}
              />
            </View>
            <Text style={styles.progressText}>
              {t('deviceSetupWizard.scan.progress', { scanned: scanProgress.scannedCount, total: scanProgress.totalCount })}
              {scanProgress.foundCount > 0 && t('deviceSetupWizard.scan.foundCount', { count: scanProgress.foundCount })}
            </Text>
          </View>
        )}

        {/* Error */}
        {scanError && (
          <View style={styles.errorBanner}>
            <Icon source="alert-circle" size={18} color="#e53e3e" />
            <Text style={styles.errorBannerText}>{scanError}</Text>
          </View>
        )}

        {/* Device list */}
        <FlatList
          data={discoveredDevices}
          keyExtractor={(item) => `${item.ipAddress}:${item.port}`}
          style={styles.deviceList}
          renderItem={({ item }) => {
            const isSelected = selectedDevice?.ipAddress === item.ipAddress;
            return (
              <TouchableOpacity
                style={[styles.deviceCard, isSelected && styles.deviceCardSelected]}
                onPress={() => handleSelectDevice(item)}
              >
                <View style={styles.deviceCardHeader}>
                  <View style={styles.radioContainer}>
                    <View style={[styles.radio, isSelected && styles.radioSelected]}>
                      {isSelected && <View style={styles.radioInner} />}
                    </View>
                  </View>
                  <Icon source={getDeviceIcon(item.deviceType)} size={24} color="#3182ce" />
                  <View style={styles.deviceCardInfo}>
                    <Text style={styles.deviceCardName}>
                      {item.deviceName || t('deviceSetupWizard.scan.deviceFallback', { manufacturer: item.manufacturer })}
                    </Text>
                    <Text style={styles.deviceCardIp}>{item.ipAddress}</Text>
                  </View>
                  <View
                    style={[
                      styles.activationBadge,
                      item.activated ? styles.activatedBadge : styles.inactiveBadge,
                    ]}
                  >
                    <Text
                      style={[
                        styles.activationBadgeText,
                        item.activated ? styles.activatedText : styles.inactiveText,
                      ]}
                    >
                      {item.activated ? t('deviceSetupWizard.scan.activated') : t('deviceSetupWizard.scan.inactive')}
                    </Text>
                  </View>
                </View>
                <View style={styles.deviceCardDetails}>
                  <Text style={styles.deviceCardDetail}>
                    MAC: {item.serialNumber || '-'}
                  </Text>
                  <Text style={styles.deviceCardDetail}>
                    {t('deviceSetupWizard.scan.modelLabel', { model: item.deviceModel || item.deviceType })}
                  </Text>
                </View>
              </TouchableOpacity>
            );
          }}
          ListEmptyComponent={
            !scanning ? (
              <View style={styles.emptyContainer}>
                <Icon source="radar" size={48} color="#a0aec0" />
                <Text style={styles.emptyText}>
                  {discoveredDevices.length === 0 ? t('deviceSetupWizard.scan.emptyHint') : t('deviceSetupWizard.scan.emptyNone')}
                </Text>
              </View>
            ) : null
          }
        />

        {/* Continue button */}
        {discoveredDevices.length > 0 && (
          <TouchableOpacity
            style={[styles.primaryButton, !selectedDevice && styles.primaryButtonDisabled]}
            onPress={handleConfirmDeviceSelection}
            disabled={!selectedDevice}
          >
            <Text style={styles.primaryButtonText}>
              {selectedDevice ? t('deviceSetupWizard.scan.nextSelected') : t('deviceSetupWizard.scan.nextSelectPrompt')}
            </Text>
            <Icon source="arrow-right" size={20} color="#ffffff" />
          </TouchableOpacity>
        )}
      </View>
    );
  };

  const renderActivateStep = () => {
    const passwordValidation = validatePassword(newPassword);
    const passwordsMatch = newPassword === confirmPassword;

    return (
      <ScrollView style={styles.stepContent}>
        <Text style={styles.stepTitle}>{t('deviceSetupWizard.activate.title')}</Text>
        <Text style={styles.stepDescription}>
          {t('deviceSetupWizard.activate.description')}
        </Text>

        {selectedDevice && (
          <View style={styles.deviceInfoCard}>
            <Icon source="cctv" size={24} color="#3182ce" />
            <View style={styles.deviceInfoText}>
              <Text style={styles.deviceInfoName}>
                {selectedDevice.deviceName || selectedDevice.ipAddress}
              </Text>
              <Text style={styles.deviceInfoIp}>{selectedDevice.ipAddress}</Text>
            </View>
          </View>
        )}

        {/* Password requirements */}
        <View style={styles.requirementsCard}>
          <Text style={styles.requirementsTitle}>{t('deviceSetupWizard.activate.requirementsTitle')}</Text>
          <View style={styles.requirementsList}>
            {[
              { text: t('deviceSetupWizard.activate.reqLength'), valid: newPassword.length >= 8 && newPassword.length <= 16 },
              { text: t('deviceSetupWizard.activate.reqUpper'), valid: /[A-Z]/.test(newPassword) },
              { text: t('deviceSetupWizard.activate.reqLower'), valid: /[a-z]/.test(newPassword) },
              { text: t('deviceSetupWizard.activate.reqDigit'), valid: /[0-9]/.test(newPassword) },
            ].map((req, index) => (
              <View key={index} style={styles.requirementItem}>
                <Icon
                  source={req.valid ? 'check-circle' : 'circle-outline'}
                  size={16}
                  color={req.valid ? '#48bb78' : '#a0aec0'}
                />
                <Text
                  style={[styles.requirementText, req.valid && styles.requirementTextValid]}
                >
                  {req.text}
                </Text>
              </View>
            ))}
          </View>
        </View>

        {/* Password input */}
        <View style={styles.formGroup}>
          <Text style={styles.formLabel}>{t('deviceSetupWizard.activate.newPasswordLabel')}</Text>
          <View style={styles.passwordInputWrapper}>
            <Icon source="lock" size={20} color="#718096" />
            <TextInput
              style={styles.formInput}
              value={newPassword}
              onChangeText={setNewPassword}
              placeholder={t('deviceSetupWizard.activate.newPasswordPlaceholder')}
              secureTextEntry={!showPassword}
              editable={!activating}
            />
            <TouchableOpacity onPress={() => setShowPassword(!showPassword)}>
              <Icon
                source={showPassword ? 'eye-off' : 'eye'}
                size={20}
                color="#718096"
              />
            </TouchableOpacity>
          </View>
        </View>

        <View style={styles.formGroup}>
          <Text style={styles.formLabel}>{t('deviceSetupWizard.activate.confirmPasswordLabel')}</Text>
          <View style={styles.passwordInputWrapper}>
            <Icon source="lock-check" size={20} color="#718096" />
            <TextInput
              style={styles.formInput}
              value={confirmPassword}
              onChangeText={setConfirmPassword}
              placeholder={t('deviceSetupWizard.activate.confirmPasswordPlaceholder')}
              secureTextEntry={!showPassword}
              editable={!activating}
            />
            {confirmPassword.length > 0 && (
              <Icon
                source={passwordsMatch ? 'check-circle' : 'close-circle'}
                size={20}
                color={passwordsMatch ? '#48bb78' : '#e53e3e'}
              />
            )}
          </View>
        </View>

        {/* Action buttons */}
        <View style={styles.buttonGroup}>
          <TouchableOpacity style={styles.secondaryButton} onPress={goToPreviousStep}>
            <Icon source="arrow-left" size={18} color="#3182ce" />
            <Text style={styles.secondaryButtonText}>{t('deviceSetupWizard.activate.back')}</Text>
          </TouchableOpacity>

          <TouchableOpacity
            style={[
              styles.primaryButton,
              (!passwordValidation.valid || !passwordsMatch || activating) &&
                styles.primaryButtonDisabled,
            ]}
            onPress={handleActivateDevice}
            disabled={!passwordValidation.valid || !passwordsMatch || activating}
          >
            {activating ? (
              <ActivityIndicator size="small" color="#ffffff" />
            ) : (
              <>
                <Text style={styles.primaryButtonText}>{t('deviceSetupWizard.activate.submit')}</Text>
                <Icon source="key" size={18} color="#ffffff" />
              </>
            )}
          </TouchableOpacity>
        </View>

        <TouchableOpacity style={styles.skipButton} onPress={handleSkipActivation}>
          <Text style={styles.skipButtonText}>{t('deviceSetupWizard.activate.skip')}</Text>
        </TouchableOpacity>
      </ScrollView>
    );
  };

  const renderNetworkStep = () => {
    return (
      <ScrollView style={styles.stepContent}>
        <Text style={styles.stepTitle}>{t('deviceSetupWizard.network.title')}</Text>
        <Text style={styles.stepDescription}>
          {t('deviceSetupWizard.network.description')}
        </Text>

        {selectedDevice && (
          <View style={styles.currentIpCard}>
            <Icon source="ip-network" size={20} color="#3182ce" />
            <Text style={styles.currentIpText}>
              {t('deviceSetupWizard.network.currentIp', { ip: selectedDevice.ipAddress })}
            </Text>
          </View>
        )}

        {/* DHCP toggle */}
        <View style={styles.switchRow}>
          <View style={styles.switchInfo}>
            <Text style={styles.switchLabel}>{t('deviceSetupWizard.network.dhcpLabel')}</Text>
            <Text style={styles.switchDescription}>{t('deviceSetupWizard.network.dhcpDesc')}</Text>
          </View>
          <Switch value={useDhcp} onValueChange={setUseDhcp} />
        </View>

        {/* Static IP config */}
        {!useDhcp && (
          <View style={styles.staticIpConfig}>
            <View style={styles.formGroup}>
              <Text style={styles.formLabel}>{t('deviceSetupWizard.network.ipLabel')}</Text>
              <View style={styles.formInputWrapper}>
                <TextInput
                  style={styles.formInput}
                  value={ipAddress}
                  onChangeText={setIpAddress}
                  placeholder={t('deviceSetupWizard.network.ipPlaceholder')}
                  keyboardType="numeric"
                  editable={!configuringNetwork}
                />
              </View>
            </View>

            <View style={styles.formGroup}>
              <Text style={styles.formLabel}>{t('deviceSetupWizard.network.subnetLabel')}</Text>
              <View style={styles.formInputWrapper}>
                <TextInput
                  style={styles.formInput}
                  value={subnetMask}
                  onChangeText={setSubnetMask}
                  placeholder={t('deviceSetupWizard.network.subnetPlaceholder')}
                  keyboardType="numeric"
                  editable={!configuringNetwork}
                />
              </View>
            </View>

            <View style={styles.formGroup}>
              <Text style={styles.formLabel}>{t('deviceSetupWizard.network.gatewayLabel')}</Text>
              <View style={styles.formInputWrapper}>
                <TextInput
                  style={styles.formInput}
                  value={gateway}
                  onChangeText={setGateway}
                  placeholder={t('deviceSetupWizard.network.gatewayPlaceholder')}
                  keyboardType="numeric"
                  editable={!configuringNetwork}
                />
              </View>
            </View>
          </View>
        )}

        {/* Action buttons */}
        <View style={styles.buttonGroup}>
          <TouchableOpacity style={styles.secondaryButton} onPress={goToPreviousStep}>
            <Icon source="arrow-left" size={18} color="#3182ce" />
            <Text style={styles.secondaryButtonText}>{t('deviceSetupWizard.network.back')}</Text>
          </TouchableOpacity>

          <TouchableOpacity
            style={[styles.primaryButton, configuringNetwork && styles.primaryButtonDisabled]}
            onPress={handleConfigureNetwork}
            disabled={configuringNetwork}
          >
            {configuringNetwork ? (
              <ActivityIndicator size="small" color="#ffffff" />
            ) : (
              <>
                <Text style={styles.primaryButtonText}>{t('deviceSetupWizard.network.saveAndContinue')}</Text>
                <Icon source="arrow-right" size={18} color="#ffffff" />
              </>
            )}
          </TouchableOpacity>
        </View>

        <TouchableOpacity style={styles.skipButton} onPress={handleSkipNetworkConfig}>
          <Text style={styles.skipButtonText}>{t('deviceSetupWizard.network.skip')}</Text>
        </TouchableOpacity>
      </ScrollView>
    );
  };

  const renderPushStep = () => {
    return (
      <ScrollView style={styles.stepContent}>
        <Text style={styles.stepTitle}>{t('deviceSetupWizard.push.title')}</Text>
        <Text style={styles.stepDescription}>
          {t('deviceSetupWizard.push.description')}
        </Text>

        {/* Server info */}
        <View style={styles.serverInfoCard}>
          <Icon source="cloud-check" size={20} color="#48bb78" />
          <Text style={styles.serverInfoText}>
            {t('deviceSetupWizard.push.serverInfo')}
          </Text>
        </View>

        {/* Push options */}
        <View style={styles.pushOptionsContainer}>
          <View style={styles.switchRow}>
            <View style={styles.switchInfo}>
              <View style={styles.switchTitleRow}>
                <Icon source="motion-sensor" size={20} color="#ed8936" />
                <Text style={styles.switchLabel}>{t('deviceSetupWizard.push.motionTitle')}</Text>
              </View>
              <Text style={styles.switchDescription}>
                {t('deviceSetupWizard.push.motionDesc')}
              </Text>
            </View>
            <Switch
              value={enableMotionDetection}
              onValueChange={setEnableMotionDetection}
            />
          </View>

          <View style={styles.optionDivider} />

          <View style={styles.switchRow}>
            <View style={styles.switchInfo}>
              <View style={styles.switchTitleRow}>
                <Icon source="border-horizontal" size={20} color="#3182ce" />
                <Text style={styles.switchLabel}>{t('deviceSetupWizard.push.lineTitle')}</Text>
              </View>
              <Text style={styles.switchDescription}>
                {t('deviceSetupWizard.push.lineDesc')}
              </Text>
            </View>
            <Switch value={enableLineCrossing} onValueChange={setEnableLineCrossing} />
          </View>

          <View style={styles.optionDivider} />

          <View style={styles.switchRow}>
            <View style={styles.switchInfo}>
              <View style={styles.switchTitleRow}>
                <Icon source="shape-polygon-plus" size={20} color="#805ad5" />
                <Text style={styles.switchLabel}>{t('deviceSetupWizard.push.fieldTitle')}</Text>
              </View>
              <Text style={styles.switchDescription}>
                {t('deviceSetupWizard.push.fieldDesc')}
              </Text>
            </View>
            <Switch
              value={enableFieldDetection}
              onValueChange={setEnableFieldDetection}
            />
          </View>
        </View>

        {/* Action buttons */}
        <View style={styles.buttonGroup}>
          <TouchableOpacity style={styles.secondaryButton} onPress={goToPreviousStep}>
            <Icon source="arrow-left" size={18} color="#3182ce" />
            <Text style={styles.secondaryButtonText}>{t('deviceSetupWizard.push.back')}</Text>
          </TouchableOpacity>

          <TouchableOpacity
            style={[styles.primaryButton, configuringPush && styles.primaryButtonDisabled]}
            onPress={handleConfigurePush}
            disabled={configuringPush}
          >
            {configuringPush ? (
              <ActivityIndicator size="small" color="#ffffff" />
            ) : (
              <>
                <Text style={styles.primaryButtonText}>{t('deviceSetupWizard.push.saveAndContinue')}</Text>
                <Icon source="arrow-right" size={18} color="#ffffff" />
              </>
            )}
          </TouchableOpacity>
        </View>

        <TouchableOpacity style={styles.skipButton} onPress={handleSkipPushConfig}>
          <Text style={styles.skipButtonText}>{t('deviceSetupWizard.push.skip')}</Text>
        </TouchableOpacity>
      </ScrollView>
    );
  };

  const renderCompleteStep = () => {
    return (
      <ScrollView style={styles.stepContent}>
        <Text style={styles.stepTitle}>{t('deviceSetupWizard.complete.title')}</Text>
        <Text style={styles.stepDescription}>
          {t('deviceSetupWizard.complete.description')}
        </Text>

        {/* Configuration summary */}
        <View style={styles.summaryCard}>
          <Text style={styles.summaryTitle}>{t('deviceSetupWizard.complete.deviceInfoTitle')}</Text>
          <View style={styles.summaryRow}>
            <Text style={styles.summaryLabel}>{t('deviceSetupWizard.complete.deviceName')}</Text>
            <Text style={styles.summaryValue}>
              {selectedDevice?.deviceName || selectedDevice?.manufacturer || '-'}
            </Text>
          </View>
          <View style={styles.summaryRow}>
            <Text style={styles.summaryLabel}>{t('deviceSetupWizard.complete.deviceType')}</Text>
            <Text style={styles.summaryValue}>
              {getDeviceTypeName((selectedDevice?.deviceType as 'IPC' | 'NVR') || 'IPC')}
            </Text>
          </View>
          <View style={styles.summaryRow}>
            <Text style={styles.summaryLabel}>{t('deviceSetupWizard.complete.ipAddress')}</Text>
            <Text style={styles.summaryValue}>
              {selectedDevice?.networkConfig?.ipAddress || selectedDevice?.ipAddress || '-'}
            </Text>
          </View>
          <View style={styles.summaryRow}>
            <Text style={styles.summaryLabel}>{t('deviceSetupWizard.complete.networkMode')}</Text>
            <Text style={styles.summaryValue}>
              {selectedDevice?.networkConfig?.dhcp ? t('deviceSetupWizard.complete.modeDhcp') : t('deviceSetupWizard.complete.modeStatic')}
            </Text>
          </View>
        </View>

        <View style={styles.summaryCard}>
          <Text style={styles.summaryTitle}>{t('deviceSetupWizard.complete.pushConfigTitle')}</Text>
          <View style={styles.pushSummaryRow}>
            <Icon
              source={enableMotionDetection ? 'check-circle' : 'close-circle'}
              size={18}
              color={enableMotionDetection ? '#48bb78' : '#a0aec0'}
            />
            <Text style={styles.pushSummaryText}>{t('deviceSetupWizard.complete.motionLabel')}</Text>
          </View>
          <View style={styles.pushSummaryRow}>
            <Icon
              source={enableLineCrossing ? 'check-circle' : 'close-circle'}
              size={18}
              color={enableLineCrossing ? '#48bb78' : '#a0aec0'}
            />
            <Text style={styles.pushSummaryText}>{t('deviceSetupWizard.complete.lineLabel')}</Text>
          </View>
          <View style={styles.pushSummaryRow}>
            <Icon
              source={enableFieldDetection ? 'check-circle' : 'close-circle'}
              size={18}
              color={enableFieldDetection ? '#48bb78' : '#a0aec0'}
            />
            <Text style={styles.pushSummaryText}>{t('deviceSetupWizard.complete.fieldLabel')}</Text>
          </View>
        </View>

        {/* Success/Error state */}
        {registerSuccess && (
          <View style={styles.successBanner}>
            <Icon source="check-circle" size={24} color="#48bb78" />
            <Text style={styles.successText}>{t('deviceSetupWizard.complete.success')}</Text>
          </View>
        )}

        {registerError && (
          <View style={styles.errorBanner}>
            <Icon source="alert-circle" size={20} color="#e53e3e" />
            <Text style={styles.errorBannerText}>{registerError}</Text>
          </View>
        )}

        {/* Action buttons */}
        {!registerSuccess ? (
          <View style={styles.buttonGroup}>
            <TouchableOpacity style={styles.secondaryButton} onPress={goToPreviousStep}>
              <Icon source="arrow-left" size={18} color="#3182ce" />
              <Text style={styles.secondaryButtonText}>{t('deviceSetupWizard.complete.back')}</Text>
            </TouchableOpacity>

            <TouchableOpacity
              style={[styles.primaryButton, registering && styles.primaryButtonDisabled]}
              onPress={handleRegisterDevice}
              disabled={registering}
            >
              {registering ? (
                <ActivityIndicator size="small" color="#ffffff" />
              ) : (
                <>
                  <Icon source="check" size={18} color="#ffffff" />
                  <Text style={styles.primaryButtonText}>{t('deviceSetupWizard.complete.register')}</Text>
                </>
              )}
            </TouchableOpacity>
          </View>
        ) : (
          <TouchableOpacity style={styles.finishButton} onPress={handleFinish}>
            <Icon source="check-all" size={20} color="#ffffff" />
            <Text style={styles.finishButtonText}>{t('deviceSetupWizard.complete.finish')}</Text>
          </TouchableOpacity>
        )}
      </ScrollView>
    );
  };

  const renderCurrentStep = () => {
    switch (currentStep) {
      case 'scan':
        return renderScanStep();
      case 'activate':
        return renderActivateStep();
      case 'network':
        return renderNetworkStep();
      case 'push':
        return renderPushStep();
      case 'complete':
        return renderCompleteStep();
      default:
        return null;
    }
  };

  return (
    <SafeAreaView style={styles.container}>
      {/* Step indicator */}
      {renderStepIndicator()}

      {/* Current step content */}
      <Animated.View
        style={[
          styles.contentContainer,
          {
            opacity: stepAnimation.interpolate({
              inputRange: [0, 1],
              outputRange: [0.5, 1],
            }),
            transform: [
              {
                translateX: stepAnimation.interpolate({
                  inputRange: [0, 1],
                  outputRange: [20, 0],
                }),
              },
            ],
          },
        ]}
      >
        {renderCurrentStep()}
      </Animated.View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f7fa',
  },
  stepIndicator: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#ffffff',
    paddingVertical: 16,
    paddingHorizontal: 12,
    borderBottomWidth: 1,
    borderBottomColor: '#e2e8f0',
  },
  stepItem: {
    alignItems: 'center',
    width: 56,
  },
  stepCircle: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: '#e2e8f0',
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 4,
  },
  stepCircleCompleted: {
    backgroundColor: '#48bb78',
  },
  stepCircleCurrent: {
    backgroundColor: '#3182ce',
  },
  stepLabel: {
    fontSize: 10,
    color: '#a0aec0',
    textAlign: 'center',
  },
  stepLabelActive: {
    color: '#2d3748',
    fontWeight: '500',
  },
  stepConnector: {
    width: 20,
    height: 2,
    backgroundColor: '#e2e8f0',
    marginBottom: 16,
  },
  stepConnectorCompleted: {
    backgroundColor: '#48bb78',
  },
  contentContainer: {
    flex: 1,
  },
  stepContent: {
    flex: 1,
    padding: 16,
  },
  stepTitle: {
    fontSize: 20,
    fontWeight: '600',
    color: '#2d3748',
    marginBottom: 8,
  },
  stepDescription: {
    fontSize: 14,
    color: '#718096',
    lineHeight: 20,
    marginBottom: 20,
  },

  // Scan step styles
  scanInputContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginBottom: 16,
  },
  inputWrapper: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#ffffff',
    borderRadius: 8,
    paddingHorizontal: 12,
    height: 48,
    borderWidth: 1,
    borderColor: '#e2e8f0',
  },
  input: {
    flex: 1,
    marginLeft: 8,
    fontSize: 15,
    color: '#2d3748',
  },
  scanButton: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#3182ce',
    paddingHorizontal: 16,
    height: 48,
    borderRadius: 8,
    gap: 6,
  },
  scanButtonDisabled: {
    backgroundColor: '#a0aec0',
  },
  scanButtonText: {
    fontSize: 15,
    fontWeight: '500',
    color: '#ffffff',
  },
  progressContainer: {
    backgroundColor: '#ebf8ff',
    padding: 12,
    borderRadius: 8,
    marginBottom: 16,
  },
  progressBar: {
    height: 4,
    backgroundColor: '#bee3f8',
    borderRadius: 2,
    marginBottom: 8,
    overflow: 'hidden',
  },
  progressFill: {
    height: '100%',
    backgroundColor: '#3182ce',
  },
  progressText: {
    fontSize: 13,
    color: '#2b6cb0',
    textAlign: 'center',
  },
  deviceList: {
    flex: 1,
    marginBottom: 16,
  },
  deviceCard: {
    backgroundColor: '#ffffff',
    borderRadius: 10,
    padding: 14,
    marginBottom: 10,
    borderWidth: 2,
    borderColor: 'transparent',
  },
  deviceCardSelected: {
    borderColor: '#3182ce',
    backgroundColor: '#f7fafc',
  },
  deviceCardHeader: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  radioContainer: {
    marginRight: 10,
  },
  radio: {
    width: 22,
    height: 22,
    borderRadius: 11,
    borderWidth: 2,
    borderColor: '#cbd5e0',
    justifyContent: 'center',
    alignItems: 'center',
  },
  radioSelected: {
    borderColor: '#3182ce',
  },
  radioInner: {
    width: 12,
    height: 12,
    borderRadius: 6,
    backgroundColor: '#3182ce',
  },
  deviceCardInfo: {
    flex: 1,
    marginLeft: 10,
  },
  deviceCardName: {
    fontSize: 15,
    fontWeight: '600',
    color: '#2d3748',
  },
  deviceCardIp: {
    fontSize: 13,
    color: '#718096',
    marginTop: 2,
  },
  activationBadge: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 10,
  },
  activatedBadge: {
    backgroundColor: '#c6f6d5',
  },
  inactiveBadge: {
    backgroundColor: '#fed7d7',
  },
  activationBadgeText: {
    fontSize: 11,
    fontWeight: '500',
  },
  activatedText: {
    color: '#276749',
  },
  inactiveText: {
    color: '#c53030',
  },
  deviceCardDetails: {
    flexDirection: 'row',
    marginTop: 10,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: '#f0f0f0',
    gap: 16,
  },
  deviceCardDetail: {
    fontSize: 12,
    color: '#a0aec0',
  },
  emptyContainer: {
    alignItems: 'center',
    paddingVertical: 40,
  },
  emptyText: {
    marginTop: 12,
    fontSize: 14,
    color: '#a0aec0',
  },

  // Activation step styles
  deviceInfoCard: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#ebf8ff',
    padding: 14,
    borderRadius: 10,
    marginBottom: 20,
    gap: 12,
  },
  deviceInfoText: {
    flex: 1,
  },
  deviceInfoName: {
    fontSize: 15,
    fontWeight: '600',
    color: '#2d3748',
  },
  deviceInfoIp: {
    fontSize: 13,
    color: '#718096',
    marginTop: 2,
  },
  requirementsCard: {
    backgroundColor: '#ffffff',
    padding: 14,
    borderRadius: 10,
    marginBottom: 20,
  },
  requirementsTitle: {
    fontSize: 14,
    fontWeight: '600',
    color: '#4a5568',
    marginBottom: 12,
  },
  requirementsList: {
    gap: 8,
  },
  requirementItem: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  requirementText: {
    fontSize: 13,
    color: '#a0aec0',
  },
  requirementTextValid: {
    color: '#48bb78',
  },
  formGroup: {
    marginBottom: 16,
  },
  formLabel: {
    fontSize: 14,
    fontWeight: '500',
    color: '#4a5568',
    marginBottom: 8,
  },
  formInputWrapper: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#ffffff',
    borderRadius: 8,
    paddingHorizontal: 12,
    height: 48,
    borderWidth: 1,
    borderColor: '#e2e8f0',
  },
  passwordInputWrapper: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#ffffff',
    borderRadius: 8,
    paddingHorizontal: 12,
    height: 48,
    borderWidth: 1,
    borderColor: '#e2e8f0',
  },
  formInput: {
    flex: 1,
    marginLeft: 8,
    fontSize: 15,
    color: '#2d3748',
  },

  // Network step styles
  currentIpCard: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#ebf8ff',
    padding: 12,
    borderRadius: 8,
    marginBottom: 20,
    gap: 8,
  },
  currentIpText: {
    fontSize: 14,
    color: '#2b6cb0',
    fontWeight: '500',
  },
  switchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: '#ffffff',
    padding: 14,
    borderRadius: 10,
    marginBottom: 12,
  },
  switchInfo: {
    flex: 1,
    marginRight: 12,
  },
  switchTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginBottom: 4,
  },
  switchLabel: {
    fontSize: 15,
    fontWeight: '500',
    color: '#2d3748',
  },
  switchDescription: {
    fontSize: 12,
    color: '#a0aec0',
    marginTop: 2,
  },
  staticIpConfig: {
    backgroundColor: '#ffffff',
    padding: 14,
    borderRadius: 10,
    marginBottom: 20,
  },

  // Push step styles
  serverInfoCard: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#c6f6d5',
    padding: 12,
    borderRadius: 8,
    marginBottom: 20,
    gap: 8,
  },
  serverInfoText: {
    fontSize: 13,
    color: '#276749',
  },
  pushOptionsContainer: {
    backgroundColor: '#ffffff',
    borderRadius: 10,
    marginBottom: 20,
  },
  optionDivider: {
    height: 1,
    backgroundColor: '#f0f0f0',
    marginHorizontal: 14,
  },

  // Complete step styles
  summaryCard: {
    backgroundColor: '#ffffff',
    padding: 16,
    borderRadius: 10,
    marginBottom: 16,
  },
  summaryTitle: {
    fontSize: 15,
    fontWeight: '600',
    color: '#2d3748',
    marginBottom: 12,
    paddingBottom: 8,
    borderBottomWidth: 1,
    borderBottomColor: '#f0f0f0',
  },
  summaryRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  summaryLabel: {
    fontSize: 14,
    color: '#718096',
  },
  summaryValue: {
    fontSize: 14,
    color: '#2d3748',
    fontWeight: '500',
  },
  pushSummaryRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 8,
    gap: 10,
  },
  pushSummaryText: {
    fontSize: 14,
    color: '#4a5568',
  },
  successBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#c6f6d5',
    padding: 16,
    borderRadius: 10,
    marginBottom: 20,
    gap: 10,
  },
  successText: {
    fontSize: 16,
    fontWeight: '600',
    color: '#276749',
  },
  errorBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#fed7d7',
    padding: 12,
    borderRadius: 8,
    marginBottom: 16,
    gap: 8,
  },
  errorBannerText: {
    flex: 1,
    fontSize: 14,
    color: '#c53030',
  },

  // Button styles
  buttonGroup: {
    flexDirection: 'row',
    gap: 12,
    marginTop: 8,
  },
  primaryButton: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#3182ce',
    paddingVertical: 14,
    borderRadius: 10,
    gap: 8,
  },
  primaryButtonDisabled: {
    backgroundColor: '#a0aec0',
  },
  primaryButtonText: {
    fontSize: 16,
    fontWeight: '600',
    color: '#ffffff',
  },
  secondaryButton: {
    flex: 0.4,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#ffffff',
    paddingVertical: 14,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: '#3182ce',
    gap: 6,
  },
  secondaryButtonText: {
    fontSize: 15,
    fontWeight: '500',
    color: '#3182ce',
  },
  skipButton: {
    alignItems: 'center',
    paddingVertical: 12,
    marginTop: 8,
  },
  skipButtonText: {
    fontSize: 14,
    color: '#718096',
    textDecorationLine: 'underline',
  },
  finishButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#48bb78',
    paddingVertical: 16,
    borderRadius: 10,
    gap: 10,
  },
  finishButtonText: {
    fontSize: 16,
    fontWeight: '600',
    color: '#ffffff',
  },
});

export default DeviceSetupWizardScreen;
