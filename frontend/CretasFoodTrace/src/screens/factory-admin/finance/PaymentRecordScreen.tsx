import React, { useState } from 'react';
import {
  View,
  StyleSheet,
  ScrollView,
  Alert,
  KeyboardAvoidingView,
  Platform,
} from 'react-native';
import {
  Text,
  Appbar,
  TextInput,
  Button,
  SegmentedButtons,
  Surface,
} from 'react-native-paper';
import { useNavigation, useRoute, RouteProp } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { apiClient } from '../../../services/api/apiClient';
import { getCurrentFactoryId } from '../../../utils/factoryIdHelper';
import { formatDate } from '../../../utils/formatters';

type PaymentMethod = 'BANK_TRANSFER' | 'CASH' | 'WECHAT' | 'ALIPAY';

const PAYMENT_METHOD_KEYS: { value: PaymentMethod; labelKey: string }[] = [
  { value: 'BANK_TRANSFER', labelKey: 'paymentRecord.methodBankTransfer' },
  { value: 'CASH', labelKey: 'paymentRecord.methodCash' },
  { value: 'WECHAT', labelKey: 'paymentRecord.methodWechat' },
  { value: 'ALIPAY', labelKey: 'paymentRecord.methodAlipay' },
];

export default function PaymentRecordScreen() {
  const navigation = useNavigation();
  const { t } = useTranslation('management');
  const factoryId = getCurrentFactoryId();

  const [salesOrderId, setSalesOrderId] = useState('');
  const [amount, setAmount] = useState('');
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>('BANK_TRANSFER');
  const [paymentReference, setPaymentReference] = useState('');
  const [remark, setRemark] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit() {
    if (!salesOrderId.trim()) {
      Alert.alert(t('paymentRecord.tip'), t('paymentRecord.enterSalesOrderId'));
      return;
    }
    const amountNum = parseFloat(amount);
    if (isNaN(amountNum) || amountNum <= 0) {
      Alert.alert(t('paymentRecord.tip'), t('paymentRecord.enterValidAmount'));
      return;
    }

    setSubmitting(true);
    try {
      const response = await apiClient.post<{ success: boolean; data?: { paymentNumber?: string }; message?: string }>(`/${factoryId}/finance/payments/record`, {
        salesOrderId: salesOrderId.trim(),
        amount: amountNum,
        paymentMethod,
        paymentDate: formatDate(new Date()),
        paymentReference: paymentReference.trim() || undefined,
        remark: remark.trim() || undefined,
      });

      if (response.success) {
        Alert.alert(
          t('paymentRecord.success'),
          t('paymentRecord.createdMessage', { paymentNumber: response.data?.paymentNumber ?? '' }),
          [{ text: t('paymentRecord.confirm'), onPress: () => navigation.goBack() }],
        );
      } else {
        Alert.alert(t('paymentRecord.failed'), response.message || t('paymentRecord.createFailed'));
      }
    } catch (error: unknown) {
      Alert.alert(t('paymentRecord.error'), t('paymentRecord.networkError'));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('paymentRecord.headerTitle')} />
      </Appbar.Header>

      <KeyboardAvoidingView
        behavior={Platform.OS === 'ios' ? 'padding' : 'height'}
        style={styles.flex}
      >
        <ScrollView style={styles.content} contentContainerStyle={styles.contentContainer}>
          <Surface style={styles.card} elevation={1}>
            <Text variant="titleMedium" style={styles.sectionTitle}>{t('paymentRecord.sectionTitle')}</Text>

            <TextInput
              label={t('paymentRecord.salesOrderIdLabel')}
              value={salesOrderId}
              onChangeText={setSalesOrderId}
              mode="outlined"
              style={styles.input}
            />

            <TextInput
              label={t('paymentRecord.amountLabel')}
              value={amount}
              onChangeText={setAmount}
              mode="outlined"
              keyboardType="decimal-pad"
              right={<TextInput.Affix text={t('paymentRecord.currencyUnit')} />}
              style={styles.input}
            />

            <Text variant="bodyMedium" style={styles.label}>{t('paymentRecord.paymentMethodLabel')}</Text>
            <SegmentedButtons
              value={paymentMethod}
              onValueChange={(v) => setPaymentMethod(v as PaymentMethod)}
              buttons={PAYMENT_METHOD_KEYS.map((m) => ({ value: m.value, label: t(m.labelKey) }))}
              style={styles.segmented}
            />

            <TextInput
              label={t('paymentRecord.referenceLabel')}
              value={paymentReference}
              onChangeText={setPaymentReference}
              mode="outlined"
              style={styles.input}
            />

            <TextInput
              label={t('paymentRecord.remarkLabel')}
              value={remark}
              onChangeText={setRemark}
              mode="outlined"
              multiline
              numberOfLines={3}
              style={styles.input}
            />
          </Surface>

          <Button
            mode="contained"
            onPress={handleSubmit}
            loading={submitting}
            disabled={submitting}
            style={styles.submitButton}
            contentStyle={styles.submitButtonContent}
          >
            {t('paymentRecord.submitButton')}
          </Button>
        </ScrollView>
      </KeyboardAvoidingView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  flex: { flex: 1 },
  content: { flex: 1 },
  contentContainer: { padding: 16 },
  card: { padding: 16, borderRadius: 12, marginBottom: 16 },
  sectionTitle: { marginBottom: 16, fontWeight: '600' },
  input: { marginBottom: 12 },
  label: { marginBottom: 8, color: '#666' },
  segmented: { marginBottom: 16 },
  submitButton: { marginTop: 8, borderRadius: 8 },
  submitButtonContent: { paddingVertical: 8 },
});
