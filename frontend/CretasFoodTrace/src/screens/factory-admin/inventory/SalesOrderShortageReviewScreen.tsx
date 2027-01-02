/**
 * Sprint 2 Track E (S-MRP-1 / N31) — 销售单缺料审核屏幕.
 *
 * 路径: factory-admin/inventory/SalesOrderShortageReviewScreen.tsx (Day 4 接入路由).
 * 数据: salesApiClient.getShortageReport(orderId) (异步生成, 可能返回 NOT_AVAILABLE).
 */

import React, { useCallback, useEffect, useState } from 'react';
import { Alert, ScrollView, StyleSheet, View } from 'react-native';
import { ActivityIndicator, Appbar, Banner, Button, Text } from 'react-native-paper';
import { RouteProp, useNavigation, useRoute } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { FAManagementStackParamList } from '../../../types/navigation';
import {
  salesApiClient,
  SalesOrder,
  ShortageProcurementSuggestion,
  ShortageProductionSuggestion,
  ShortageReport,
} from '../../../services/api/salesApiClient';
import { ShortageChainCard } from '../../../components/chain/ShortageChainCard';

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;
type ScreenRoute = RouteProp<FAManagementStackParamList, 'SalesOrderShortageReview'>;

export default function SalesOrderShortageReviewScreen() {
  const navigation = useNavigation<Nav>();
  const route = useRoute<ScreenRoute>();
  const { t } = useTranslation('management');
  const { orderId } = route.params;

  const [report, setReport] = useState<ShortageReport | null>(null);
  const [salesOrder, setSalesOrder] = useState<SalesOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      // 并行 — report (异步生成, 可能 NOT_AVAILABLE) + order (用于 chain-card header 摘要)
      const [reportRes, orderRes] = await Promise.all([
        salesApiClient.getShortageReport(orderId),
        salesApiClient.getOrder(orderId),
      ]);
      if (reportRes.success) setReport(reportRes.data);
      if (orderRes.success) setSalesOrder(orderRes.data);
    } catch (e) {
      const msg = e instanceof Error ? e.message : t('salesOrderShortageReview.loadFailed');
      setError(msg);
    } finally {
      setLoading(false);
    }
  }, [orderId, t]);

  useEffect(() => { load(); }, [load]);

  const handleConfirmProcurement = (suggestions: ShortageProcurementSuggestion[]) => {
    Alert.alert(
      t('salesOrderShortageReview.confirmProcurementTitle'),
      t('salesOrderShortageReview.confirmProcurementMessage', { count: suggestions.length }),
      [
        { text: t('salesOrderShortageReview.cancel'), style: 'cancel' },
        {
          text: t('salesOrderShortageReview.open'),
          onPress: () => {
            // PurchaseOrderCreate 路由当前签名 = undefined, 暂不支持 prefill suggestions。
            // 跨 Chat 跟 Chat J (PurchaseOrderApprovalFlow) 协调后再扩 ParamList。
            navigation.navigate('PurchaseOrderCreate' as never);
          },
        },
      ],
    );
  };

  const handleConfirmProduction = (suggestions: ShortageProductionSuggestion[]) => {
    // ProductionPlanCreate 路由当前不在 FAManagementStack — 由 dispatcher / workshop-supervisor 拥有,
    // 跨 Chat 接线待后续 PR。Sprint 2 Track E 范围仅占位提示。
    Alert.alert(
      t('salesOrderShortageReview.productionSuggestionTitle'),
      t('salesOrderShortageReview.productionSuggestionMessage', { count: suggestions.length }),
    );
  };

  const handleDingTalkPush = () => {
    // 后端 SalesOrderShortageReportListener 在财务审核通过事件中已自动调
    // NotificationService.notifyRole(factoryId, "FACTORY_ADMIN", ...)。
    // 当前 impl=LoggingNotificationServiceImpl (只 log);
    // Track B1 钉钉 PoC merge 后通过 @Primary 自动转钉钉, 业务代码 0 改动。
    Alert.alert(
      t('salesOrderShortageReview.notificationSentTitle'),
      t('salesOrderShortageReview.notificationSentMessage'),
    );
  };

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('salesOrderShortageReview.headerTitle')} subtitle={salesOrder?.orderNumber ?? orderId} />
        <Appbar.Action icon="refresh" onPress={load} disabled={loading} />
      </Appbar.Header>

      {loading && <ActivityIndicator size="large" style={styles.loader} />}

      {!loading && error && (
        <Banner visible icon="alert-circle">
          {t('salesOrderShortageReview.loadErrorBanner', { error })}
        </Banner>
      )}

      {!loading && !error && report?.analysisStatus === 'NOT_AVAILABLE' && (
        <View style={styles.empty}>
          <Text style={styles.emptyTitle}>{t('salesOrderShortageReview.notAvailableTitle')}</Text>
          <Text style={styles.emptyHint}>
            {report.analysisSummary ?? t('salesOrderShortageReview.notAvailableHint')}
          </Text>
          <Button mode="outlined" onPress={load} style={styles.retryBtn}>{t('salesOrderShortageReview.retry')}</Button>
        </View>
      )}

      {!loading && !error && report?.analysisStatus === 'PENDING' && (
        <View style={styles.empty}>
          <Text style={styles.emptyTitle}>{t('salesOrderShortageReview.pendingTitle')}</Text>
          <Text style={styles.emptyHint}>{t('salesOrderShortageReview.pendingHint')}</Text>
          <Button mode="outlined" onPress={load} style={styles.retryBtn}>{t('salesOrderShortageReview.refresh')}</Button>
        </View>
      )}

      {!loading && !error && report?.analysisStatus === 'FAILED' && (
        <View style={styles.empty}>
          <Text style={styles.emptyTitle}>{t('salesOrderShortageReview.failedTitle')}</Text>
          <Text style={styles.emptyHint}>{report.analysisSummary ?? t('salesOrderShortageReview.failedHint')}</Text>
          <Button mode="outlined" onPress={load} style={styles.retryBtn}>{t('salesOrderShortageReview.retry')}</Button>
        </View>
      )}

      {!loading && !error && report?.analysisStatus === 'COMPLETED' && (
        <ScrollView>
          <ShortageChainCard
            report={report}
            salesOrder={salesOrder ?? undefined}
            onConfirmProcurement={handleConfirmProcurement}
            onConfirmProduction={handleConfirmProduction}
            onDingTalkPush={handleDingTalkPush}
          />
        </ScrollView>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  loader: { marginTop: 80 },
  empty: { padding: 32, alignItems: 'center' },
  emptyTitle: { fontSize: 16, fontWeight: '500', color: '#606266', marginTop: 24, marginBottom: 8 },
  emptyHint: { fontSize: 14, color: '#909399', textAlign: 'center', lineHeight: 22 },
  retryBtn: { marginTop: 16 },
});
