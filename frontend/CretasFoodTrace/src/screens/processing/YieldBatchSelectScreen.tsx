import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, StyleSheet, ActivityIndicator, TouchableOpacity } from 'react-native';
import { appAlert } from '../../components/ui/AppDialog';
import { useNavigation, useFocusEffect } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { ScreenWrapper } from '../../components/ui/ScreenWrapper';
import { NeoCard } from '../../components/ui/NeoCard';
import EmptyStateCard from '../../components/common/EmptyStateCard';
import { BarcodeScannerModal } from '../../components/processing/BarcodeScannerModal';
import { processingApiClient, ProcessingBatch } from '../../services/api/processingApiClient';
import { handleError } from '../../utils/errorHandler';

type NavT = NativeStackNavigationProp<Record<string, object | undefined>>;

const YieldBatchSelectScreen: React.FC = () => {
  const { t } = useTranslation('processing');
  const navigation = useNavigation<NavT>();
  const [loading, setLoading] = useState(true);
  const [batches, setBatches] = useState<ProcessingBatch[]>([]);
  const [scannerVisible, setScannerVisible] = useState(false);

  const loadBatches = useCallback(async () => {
    setLoading(true);
    try {
      const res = await processingApiClient.getBatches({ status: 'IN_PROGRESS', page: 1, size: 50 });
      if (res.success && res.data) {
        setBatches(res.data.content ?? []);
      } else {
        setBatches([]);
      }
    } catch (error) {
      handleError(error, { showAlert: false, logError: true });
      const msg = error instanceof Error ? error.message : t('yieldBatchSelect.loadFailedMessage');
      appAlert(t('yieldBatchSelect.loadFailedTitle'), msg);
      setBatches([]);
    } finally {
      setLoading(false);
    }
  }, [t]);

  useFocusEffect(
    useCallback(() => {
      loadBatches();
    }, [loadBatches]),
  );

  const goReport = useCallback(
    (batch: ProcessingBatch) => {
      navigation.navigate('YieldStepReport', { batchId: batch.id, batchNumber: batch.batchNumber });
    },
    [navigation],
  );

  const handleScan = useCallback(
    async (code: string) => {
      setScannerVisible(false);
      try {
        const res = await processingApiClient.scanBatchByCode(code);
        if (res.success && res.data) {
          goReport(res.data);
        } else {
          appAlert(t('yieldBatchSelect.notFoundTitle'), res.message || t('yieldBatchSelect.notFoundMessage'));
        }
      } catch (error) {
        handleError(error, { showAlert: false, logError: true });
        const msg = error instanceof Error ? error.message : t('yieldBatchSelect.queryFailedMessage');
        appAlert(t('yieldBatchSelect.queryFailedTitle'), msg);
      }
    },
    [goReport, t],
  );

  return (
    <ScreenWrapper>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={styles.title}>{t('yieldBatchSelect.title')}</Text>

        <TouchableOpacity style={styles.scanBtn} onPress={() => setScannerVisible(true)} testID="yield-scan-batch-btn">
          <Text style={styles.scanBtnText}>{t('yieldBatchSelect.scanButton')}</Text>
        </TouchableOpacity>

        {loading ? (
          <View style={styles.centered}>
            <ActivityIndicator size="large" color="#E8732E" />
            <Text style={styles.loadingText}>{t('yieldBatchSelect.loading')}</Text>
          </View>
        ) : batches.length === 0 ? (
          <EmptyStateCard
            icon="clipboard-list-outline"
            title={t('yieldBatchSelect.emptyTitle')}
            description={t('yieldBatchSelect.emptyDescription')}
            actionLabel={t('yieldBatchSelect.refresh')}
            onAction={loadBatches}
          />
        ) : (
          batches.map((b) => (
            <NeoCard key={b.id} variant="elevated" onPress={() => goReport(b)} style={styles.batchCard}>
              <Text style={styles.batchNo}>{b.batchNumber}</Text>
              <Text style={styles.batchProduct}>{b.productType || '—'}</Text>
              <Text style={styles.batchMeta}>
                {t('yieldBatchSelect.batchMeta', { target: b.targetQuantity ?? '—', status: b.status })}
              </Text>
            </NeoCard>
          ))
        )}
      </ScrollView>

      <BarcodeScannerModal
        visible={scannerVisible}
        onClose={() => setScannerVisible(false)}
        onScan={handleScan}
      />
    </ScreenWrapper>
  );
};

const styles = StyleSheet.create({
  content: { padding: 16 },
  title: { fontSize: 22, fontWeight: '700', color: '#1A1A1A', marginBottom: 16 },
  scanBtn: { backgroundColor: '#E8732E', borderRadius: 10, paddingVertical: 16, alignItems: 'center', marginBottom: 16 },
  scanBtnText: { color: '#FFFFFF', fontSize: 17, fontWeight: '600' },
  centered: { alignItems: 'center', paddingVertical: 48 },
  loadingText: { marginTop: 12, fontSize: 15, color: '#909399' },
  batchCard: { marginBottom: 12 },
  batchNo: { fontSize: 17, fontWeight: '600', color: '#1A1A1A' },
  batchProduct: { fontSize: 15, color: '#606266', marginTop: 4 },
  batchMeta: { fontSize: 13, color: '#909399', marginTop: 6 },
});

export default YieldBatchSelectScreen;
