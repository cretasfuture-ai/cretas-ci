import React, { useState } from 'react';
import { View, StyleSheet, ScrollView, Alert, KeyboardAvoidingView, Platform } from 'react-native';
import { Text, Appbar, TextInput, Button, SegmentedButtons, Surface } from 'react-native-paper';
import { useNavigation } from '@react-navigation/native';
import { useTranslation } from 'react-i18next';
import { apiClient } from '../../../services/api/apiClient';
import { getCurrentFactoryId } from '../../../utils/factoryIdHelper';

type Urgency = 'HIGH' | 'MEDIUM' | 'LOW';

export default function RdRequestCreateScreen() {
  const navigation = useNavigation();
  const { t } = useTranslation('home');
  const factoryId = getCurrentFactoryId();

  const [customerName, setCustomerName] = useState('');
  const [customerContact, setCustomerContact] = useState('');
  const [requirements, setRequirements] = useState('');
  const [urgency, setUrgency] = useState<Urgency>('MEDIUM');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit() {
    if (!customerName.trim() || !requirements.trim()) {
      Alert.alert(t('common.tip'), t('rdRequest.requiredFields'));
      return;
    }
    setSubmitting(true);
    try {
      const response = await apiClient.post<{ success: boolean; data?: { requestNumber?: string }; message?: string }>(`/${factoryId}/rd/requests`, {
        customerName: customerName.trim(),
        customerContact: customerContact.trim() || undefined,
        requirements: requirements.trim(),
        urgency,
      });
      if (response.success) {
        const requestNumber = response.data?.requestNumber;
        const message = requestNumber
          ? t('rdRequest.createdWithNumber', { requestNumber })
          : t('rdRequest.created');
        Alert.alert(t('common.success'), message, [
          { text: t('common.confirm'), onPress: () => navigation.goBack() },
        ]);
      } else {
        Alert.alert(t('common.failed'), response.message || t('rdRequest.createFailed'));
      }
    } catch {
      Alert.alert(t('common.error'), t('rdRequest.networkRequestFailed'));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('navigation.newRdRequest')} />
      </Appbar.Header>

      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={{ flex: 1 }}>
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16 }}>
          <Surface style={styles.card} elevation={1}>
            <Text variant="titleMedium" style={{ marginBottom: 16, fontWeight: '600' }}>{t('rdRequest.customerInfo')}</Text>
            <TextInput label={t('rdRequest.customerName')} value={customerName} onChangeText={setCustomerName} mode="outlined" style={styles.input} />
            <TextInput label={t('rdRequest.customerContact')} value={customerContact} onChangeText={setCustomerContact} mode="outlined" style={styles.input} />

            <Text variant="bodyMedium" style={{ marginBottom: 8, color: '#666' }}>{t('dispatcher:urgentInsertUi.urgency')}</Text>
            <SegmentedButtons
              value={urgency}
              onValueChange={(v) => setUrgency(v as Urgency)}
              buttons={[
                { value: 'HIGH', label: t('dispatcher:urgentInsertUi.urgent') },
                { value: 'MEDIUM', label: t('dispatcher:urgentInsertUi.normal') },
                { value: 'LOW', label: t('rdRequest.lowUrgency') },
              ]}
              style={{ marginBottom: 16 }}
            />

            <TextInput
              label={t('rdRequest.requirements')}
              value={requirements}
              onChangeText={setRequirements}
              mode="outlined"
              multiline
              numberOfLines={5}
              style={styles.input}
              placeholder={t('rdRequest.requirementsPlaceholder')}
            />
          </Surface>

          <Button mode="contained" onPress={handleSubmit} loading={submitting} disabled={submitting}
            style={{ marginTop: 8, borderRadius: 8 }} contentStyle={{ paddingVertical: 8 }}>
            {t('rdRequest.submit')}
          </Button>
        </ScrollView>
      </KeyboardAvoidingView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  card: { padding: 16, borderRadius: 12, marginBottom: 16 },
  input: { marginBottom: 12 },
});
