import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { View, StyleSheet, FlatList, Alert, RefreshControl } from 'react-native';
import { Text, Appbar, Card, Chip, Button, ActivityIndicator, SegmentedButtons } from 'react-native-paper';
import { useNavigation, CommonActions } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { FAManagementStackParamList } from '../../../types/navigation';
import { returnOrderApiClient, ReturnOrder, ReturnType } from '../../../services/api/returnOrderApiClient';
import { formatNumberWithCommas } from '../../../utils/formatters';
import { RowActionBottomSheet, StickyFooterSummary } from '../../../components/list';
import { useRowActions, type RowContext } from '../../../hooks/useRowActions';
import { useListSummary } from '../../../hooks/useListSummary';
import { formatSummaryForAI } from '../../../utils/aiSummaryContext';
import { safePrint } from '../../../services/api/printApiClient';

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;

const STATUS_MAP: Record<string, { labelKey: string; color: string }> = {
  DRAFT: { labelKey: 'returnOrderList.status.DRAFT', color: '#909399' },
  SUBMITTED: { labelKey: 'returnOrderList.status.SUBMITTED', color: '#e6a23c' },
  APPROVED: { labelKey: 'returnOrderList.status.APPROVED', color: '#409eff' },
  REJECTED: { labelKey: 'returnOrderList.status.REJECTED', color: '#f56c6c' },
  PROCESSING: { labelKey: 'returnOrderList.status.PROCESSING', color: '#e6a23c' },
  COMPLETED: { labelKey: 'returnOrderList.status.COMPLETED', color: '#67c23a' },
};

const TYPE_TAB_KEYS: { value: ReturnType; labelKey: string }[] = [
  { value: 'PURCHASE_RETURN', labelKey: 'returnOrderList.typePurchaseReturn' },
  { value: 'SALES_RETURN', labelKey: 'returnOrderList.typeSalesReturn' },
];

export default function ReturnOrderListScreen() {
  const navigation = useNavigation<Nav>();
  const { t } = useTranslation('management');
  const [orders, setOrders] = useState<ReturnOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [returnType, setReturnType] = useState<ReturnType>('PURCHASE_RETURN');
  const [selectedOrder, setSelectedOrder] = useState<ReturnOrder | null>(null);
  const [actionSheetVisible, setActionSheetVisible] = useState(false);

  const loadOrders = useCallback(async () => {
    try {
      const res = await returnOrderApiClient.getReturnOrders({
        returnType,
        page: 1,
        size: 50,
      });
      if (res.success && res.data) {
        setOrders(res.data.content || []);
      }
    } catch {
      Alert.alert(t('returnOrderList.error'), t('returnOrderList.loadFailed'));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [returnType, t]);

  useEffect(() => { setLoading(true); loadOrders(); }, [loadOrders]);

  const onRefresh = () => { setRefreshing(true); loadOrders(); };

  // U-FOOTER-1
  const summaryRequest = useMemo(() => ({ filterConditions: {} }), []);
  const { summary, refresh: refreshSummary } = useListSummary('returnOrder', summaryRequest);
  useEffect(() => { refreshSummary(); }, [refreshSummary, refreshing, returnType]);

  const handleAction = async (id: string, action: string) => {
    try {
      let res;
      switch (action) {
        case 'submit': res = await returnOrderApiClient.submitReturnOrder(id); break;
        case 'approve': res = await returnOrderApiClient.approveReturnOrder(id); break;
        case 'reject': res = await returnOrderApiClient.rejectReturnOrder(id); break;
        case 'complete': res = await returnOrderApiClient.completeReturnOrder(id); break;
      }
      if (res?.success) {
        Alert.alert(t('returnOrderList.success'), t('returnOrderList.actionSuccess'));
        loadOrders();
      }
    } catch { Alert.alert(t('returnOrderList.error'), t('returnOrderList.actionFailed')); }
  };

  const handlers = useMemo(() => ({
    'view-detail': (e: RowContext) => navigation.navigate('ReturnOrderDetail', { returnId: e.id }),
    submit: (e: RowContext) => handleAction(e.id, 'submit'),
    approve: (e: RowContext) => handleAction(e.id, 'approve'),
    reject: (e: RowContext) => handleAction(e.id, 'reject'),
    // 退货单复用上游单据模板 (sales-return → sales-order, purchase-return → purchase-order);
    // 后端 RBAC 仍按 sales:read / procurement:read 校验
    'print-pdf': (e: RowContext) => {
      const docType = returnType === 'SALES_RETURN' ? 'sales-order' : 'purchase-order';
      void safePrint(docType, e.id);
    },
  }), [navigation]);

  const sheetCtx: RowContext = selectedOrder
    ? { status: selectedOrder.status, id: selectedOrder.id }
    : { status: '', id: '' };
  const rowActions = useRowActions('returnOrder', sheetCtx, { handlers });

  const openSheet = (order: ReturnOrder) => { setSelectedOrder(order); setActionSheetVisible(true); };

  const renderOrder = ({ item }: { item: ReturnOrder }) => {
    const statusEntry = STATUS_MAP[item.status];
    const statusLabel = statusEntry ? String(t(statusEntry.labelKey)) : item.status;
    const statusColor = statusEntry?.color ?? '#909399';
    return (
      <Card style={styles.card}
        onPress={() => navigation.navigate('ReturnOrderDetail', { returnId: item.id })}
        onLongPress={() => openSheet(item)}>
        <Card.Content>
          <View style={styles.cardHeader}>
            <Text variant="titleMedium" style={styles.orderNumber}>{item.returnNumber}</Text>
            <Chip style={[styles.chip, { backgroundColor: statusColor + '20' }]} textStyle={{ color: statusColor, fontSize: 12 }}>{statusLabel}</Chip>
          </View>
          <View style={styles.cardRow}>
            <Text style={styles.label}>{t('returnOrderList.counterparty')}</Text>
            <Text style={styles.value}>{item.counterpartyId}</Text>
          </View>
          <View style={styles.cardRow}>
            <Text style={styles.label}>{t('returnOrderList.amount')}</Text>
            <Text style={[styles.value, styles.amount]}>¥{formatNumberWithCommas(item.totalAmount)}</Text>
          </View>
          <View style={styles.cardRow}>
            <Text style={styles.label}>{t('returnOrderList.returnDate')}</Text>
            <Text style={styles.value}>{item.returnDate}</Text>
          </View>
          {item.reason ? (
            <View style={styles.cardRow}>
              <Text style={styles.label}>{t('returnOrderList.reason')}</Text>
              <Text style={styles.value} numberOfLines={1}>{item.reason}</Text>
            </View>
          ) : null}
          {item.status === 'DRAFT' && (
            <View style={styles.actions}>
              <Button mode="contained" compact onPress={() => handleAction(item.id, 'submit')} style={styles.actionBtn}>{t('returnOrderList.submit')}</Button>
            </View>
          )}
          {item.status === 'SUBMITTED' && (
            <View style={styles.actions}>
              <Button mode="contained" compact onPress={() => handleAction(item.id, 'approve')} style={styles.actionBtn}>{t('returnOrderList.approve')}</Button>
              <Button mode="outlined" compact textColor="#f56c6c" onPress={() => handleAction(item.id, 'reject')} style={styles.actionBtn}>{t('returnOrderList.reject')}</Button>
            </View>
          )}
          {item.status === 'APPROVED' && (
            <View style={styles.actions}>
              <Button mode="contained" compact onPress={() => handleAction(item.id, 'complete')} style={styles.actionBtn}>{t('returnOrderList.complete')}</Button>
            </View>
          )}
        </Card.Content>
      </Card>
    );
  };

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('returnOrderList.headerTitle')} />
        <Appbar.Action icon="refresh" onPress={onRefresh} />
      </Appbar.Header>

      <View style={styles.filterRow}>
        <SegmentedButtons
          value={returnType}
          onValueChange={(v) => setReturnType(v as ReturnType)}
          buttons={TYPE_TAB_KEYS.map((tab) => ({ value: tab.value, label: t(tab.labelKey) }))}
          style={styles.segmented}
        />
      </View>

      <View style={styles.listWrap}>
        {loading ? (
          <ActivityIndicator style={styles.loader} size="large" />
        ) : (
          <FlatList
            data={orders}
            keyExtractor={item => item.id}
            renderItem={renderOrder}
            contentContainerStyle={styles.list}
            refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
            ListEmptyComponent={<Text style={styles.empty}>{t('returnOrderList.empty')}</Text>}
          />
        )}
      </View>

      <StickyFooterSummary
        stats={summary?.stats ?? []}
        loading={summary == null && !loading}
        onAIAnalyze={() =>
          navigation.dispatch(CommonActions.navigate('FAAITab', {
            screen: 'AIChat',
            params: {
              entityType: 'RETURN_ORDER',
              initialMessage: t('returnOrderList.aiAnalyzePrompt', {
                type: returnType === 'PURCHASE_RETURN' ? t('returnOrderList.typePurchaseReturn') : t('returnOrderList.typeSalesReturn'),
                summary: formatSummaryForAI(summary),
              }),
            },
          }))
        }
      />

      <RowActionBottomSheet
        visible={actionSheetVisible}
        onClose={() => setActionSheetVisible(false)}
        actions={rowActions}
        title={selectedOrder ? t('returnOrderList.sheetTitle', { returnNumber: selectedOrder.returnNumber }) : ''}
        aiTriggerEnabled
        onAITrigger={() => {
          if (!selectedOrder) return;
          navigation.dispatch(CommonActions.navigate('FAAITab', {
            screen: 'AIChat',
            params: { entityType: 'RETURN_ORDER', initialMessage: `${selectedOrder.returnNumber}: ` },
          }));
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  filterRow: { paddingHorizontal: 12, paddingVertical: 8, backgroundColor: '#fff' },
  segmented: {},
  listWrap: { flex: 1 },
  loader: { flex: 1, justifyContent: 'center' },
  list: { padding: 12, paddingBottom: 80 },
  card: { marginBottom: 10, borderRadius: 10 },
  cardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  orderNumber: { fontWeight: '700' },
  chip: { height: 26 },
  cardRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 3 },
  label: { color: '#909399', fontSize: 13 },
  value: { fontSize: 13, color: '#333', flex: 1, textAlign: 'right' },
  amount: { fontWeight: '600', color: '#e6a23c' },
  actions: { flexDirection: 'row', gap: 8, marginTop: 10, paddingTop: 10, borderTopWidth: 1, borderTopColor: '#f0f0f0' },
  actionBtn: { flex: 1 },
  empty: { textAlign: 'center', marginTop: 60, color: '#999' },
});
