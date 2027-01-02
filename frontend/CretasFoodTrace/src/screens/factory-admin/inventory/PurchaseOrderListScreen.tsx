import React, { useState, useCallback, useMemo, useRef } from 'react';
import { View, StyleSheet, FlatList, Alert, RefreshControl, TouchableOpacity, ScrollView } from 'react-native';
import { Text, Appbar, Card, Chip, FAB, Portal, Modal, TextInput, Button, ActivityIndicator, SegmentedButtons, Icon } from 'react-native-paper';
import { useNavigation, useFocusEffect, CommonActions } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { FAManagementStackParamList } from '../../../types/navigation';
import { purchaseApiClient, PurchaseOrder } from '../../../services/api/purchaseApiClient';
import { useAuthStore } from '../../../store/authStore';
import { getFactoryId } from '../../../types/auth';
import { formatVisibleOrderAmount } from '../../../utils/visibleOrderAmount';
import { RowActionBottomSheet, StickyFooterSummary } from '../../../components/list';
import { useRowActions, type RowContext } from '../../../hooks/useRowActions';
import { useListSummary } from '../../../hooks/useListSummary';
import { formatSummaryForAI } from '../../../utils/aiSummaryContext';
import { safePrint } from '../../../services/api/printApiClient';
import { isMobileBusinessObserver } from '../../../utils/mobileRoleBoundaries';
import { resolvePurchaseOrderStatus } from '../../../utils/purchaseOrderStatus';

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;

// 状态文案取自 utils/purchaseOrderStatus —— App 侧单一来源。
// ⛔ 不要在这里再抄一份 STATUS_MAP: 上一版就是因为这里少了 FINANCE_APPROVED,
// 兜底把原始枚举串显示给了用户 (测试反馈 2026-08-12)。

export default function PurchaseOrderListScreen() {
  const { user } = useAuthStore();
  const owner = useRef({ user, generation: 0 });
  if (owner.current.user !== user) {
    owner.current = { user, generation: owner.current.generation + 1 };
  }
  // Remount before rendering data belonging to a different authenticated actor.
  return <PurchaseOrderListForActor key={owner.current.generation} />;
}

function PurchaseOrderListForActor() {
  const navigation = useNavigation<Nav>();
  const { t } = useTranslation('management');
  const { user } = useAuthStore();
  const isOperationsReadOnly = isMobileBusinessObserver(user);
  const canOpenAIWorkspace = Boolean(navigation.getParent?.()?.getState().routeNames.includes('FAAITab'));
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [statusFilter, setStatusFilter] = useState('all');
  const [selectedOrder, setSelectedOrder] = useState<PurchaseOrder | null>(null);
  const [actionSheetVisible, setActionSheetVisible] = useState(false);
  const [footerHeight, setFooterHeight] = useState(0);
  const requestSequence = useRef(0);
  const focused = useRef(false);

  const loadOrders = useCallback(async () => {
    const sequence = ++requestSequence.current;
    const actor = useAuthStore.getState().user;
    const isCurrent = () => focused.current && sequence === requestSequence.current
      && actor === user && actor === useAuthStore.getState().user;
    if (!actor || actor !== user) return;
    try {
      const params = { page: 1, size: 50 };
      let res;
      if (statusFilter !== 'all') {
        res = await purchaseApiClient.getOrdersByStatus(
          statusFilter as PurchaseOrder['status'],
          params
        );
      } else {
        res = await purchaseApiClient.getOrders(params);
      }
      if (isCurrent() && res.success && res.data) {
        setOrders(res.data.content || []);
      }
    } catch (error) {
      if (isCurrent()) Alert.alert(t('purchaseOrderList.error'), t('purchaseOrderList.loadFailed'));
    } finally {
      if (isCurrent()) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [statusFilter, user, t]);

  // U-FOOTER-1: sticky footer summary, filter mirrors list filter
  const summaryRequest = useMemo(
    () => ({ filterConditions: statusFilter !== 'all' ? { status: statusFilter } : {} }),
    [statusFilter, user],
  );
  const factoryId = user?.userType === 'factory' ? user.factoryUser.factoryId : undefined;
  const { summary, refresh: refreshSummary } = useListSummary('purchaseOrder', summaryRequest, factoryId);
  const latestRefresh = useRef({ loadOrders, refreshSummary });
  latestRefresh.current = { loadOrders, refreshSummary };
  const hasFocused = useRef(false);
  useFocusEffect(useCallback(() => {
    focused.current = true;
    void latestRefresh.current.loadOrders();
    // The summary hook owns the initial request and filter changes.
    if (hasFocused.current) void latestRefresh.current.refreshSummary();
    hasFocused.current = true;
    return () => {
      focused.current = false;
      ++requestSequence.current;
      setActionSheetVisible(false);
    };
  }, []));
  const previousQuery = useRef({ statusFilter, user });
  React.useEffect(() => {
    const previous = previousQuery.current;
    previousQuery.current = { statusFilter, user };
    if (previous.statusFilter === statusFilter && previous.user === user) return;
    ++requestSequence.current;
    setOrders([]);
    setSelectedOrder(null);
    setActionSheetVisible(false);
    setLoading(true);
    if (focused.current) void loadOrders();
  }, [loadOrders, statusFilter, user]);

  const onRefresh = () => {
    if (!focused.current || useAuthStore.getState().user !== user) return;
    setRefreshing(true);
    void loadOrders();
    void refreshSummary();
  };

  const handleAction = useCallback(async (orderId: string, action: 'submit' | 'cancel') => {
    const currentUser = useAuthStore.getState().user;
    if (!focused.current || !currentUser || currentUser !== user || isMobileBusinessObserver(currentUser)) return;
    try {
      let res;
      switch (action) {
        case 'submit': res = await purchaseApiClient.submitOrder(orderId, getFactoryId(currentUser) || undefined); break;
        case 'cancel': res = await purchaseApiClient.cancelOrder(orderId, getFactoryId(currentUser) || undefined); break;
      }
      if (res?.success && focused.current && currentUser === useAuthStore.getState().user) {
        Alert.alert(t('purchaseOrderList.success'), t('purchaseOrderList.actionSuccess'));
        void latestRefresh.current.loadOrders();
        void latestRefresh.current.refreshSummary();
      }
    } catch {
      if (focused.current && currentUser === useAuthStore.getState().user) Alert.alert(t('purchaseOrderList.error'), t('purchaseOrderList.actionFailed'));
    }
  }, [user, t]);

  const confirmAction = useCallback((entity: RowContext, action: 'submit' | 'cancel') => {
    const actor = useAuthStore.getState().user;
    if (!focused.current || !actor || actor !== user || isMobileBusinessObserver(actor)) return;
    const order = orders.find(row => row.id === entity.id && row.factoryId === getFactoryId(actor));
    if (!order) return;
    Alert.alert(
      action === 'submit' ? t('purchaseOrderList.confirmSubmitTitle') : t('purchaseOrderList.confirmCancelTitle'),
      action === 'submit'
        ? t('purchaseOrderList.confirmSubmitMessage', { orderNumber: order.orderNumber })
        : t('purchaseOrderList.confirmCancelMessage', { orderNumber: order.orderNumber }),
      [
        { text: t('purchaseOrderList.back'), style: 'cancel' },
        {
          text: action === 'submit' ? t('purchaseOrderList.confirmSubmit') : t('purchaseOrderList.confirmCancel'),
          style: action === 'cancel' ? 'destructive' : 'default',
          onPress: () => { void handleAction(entity.id, action); },
        },
      ],
    );
  }, [user, orders, handleAction, t]);

  const handlers = useMemo(() => ({
    'view-detail': (e: RowContext) => navigation.navigate('PurchaseOrderDetail', { orderId: e.id }),
    submit: (e: RowContext) => confirmAction(e, 'submit'),
    cancel: (e: RowContext) => confirmAction(e, 'cancel'),
    'print-pdf': (e: RowContext) => { void safePrint('purchase-order', e.id); },
  }), [navigation, confirmAction]);

  const sheetCtx: RowContext = selectedOrder
    ? { status: selectedOrder.status, id: selectedOrder.id, canEdit: !isOperationsReadOnly }
    : { status: '', id: '', canEdit: !isOperationsReadOnly };
  // Shared configuration also describes desktop actions. Only expose wired
  // mobile actions; missing edit/delete handlers must never look executable.
  const rowActions = useRowActions('purchaseOrder', sheetCtx, { handlers })
    .filter(action => Boolean(action.onPress));

  const openSheet = (order: PurchaseOrder) => { setSelectedOrder(order); setActionSheetVisible(true); };

  const renderOrder = ({ item }: { item: PurchaseOrder }) => {
    const status = resolvePurchaseOrderStatus(item);
    return (
      <Card style={styles.card}
        onPress={() => navigation.navigate('PurchaseOrderDetail', { orderId: item.id })}
        onLongPress={isOperationsReadOnly ? undefined : () => openSheet(item)}>
        <Card.Content>
          <View style={styles.cardHeader}>
            <Text variant="titleMedium" style={styles.orderNumber}>{item.orderNumber}</Text>
            <Chip style={[styles.chip, { backgroundColor: status.color + '20' }]} textStyle={{ color: status.color, fontSize: 12 }}>{status.label}</Chip>
          </View>
          <View style={styles.cardRow}>
            <Text style={styles.label}>{t('purchaseOrderList.supplier')}</Text>
            <Text style={styles.value}>{item.supplierName || item.supplierId}</Text>
          </View>
          <View style={styles.cardRow}>
            <Text style={styles.label}>{t('purchaseOrderList.amount')}</Text>
            <Text style={[styles.value, styles.amount]}>{formatVisibleOrderAmount(item.totalAmount)}</Text>
          </View>
          <View style={styles.cardRow}>
            <Text style={styles.label}>{t('purchaseOrderList.orderDate')}</Text>
            <Text style={styles.value}>{item.orderDate}</Text>
          </View>
          {!isOperationsReadOnly && item.status === 'DRAFT' && (
            <View style={styles.actions}>
              <Button mode="contained" compact onPress={() => confirmAction(item, 'submit')} style={styles.actionBtn}>{t('purchaseOrderList.submit')}</Button>
              <Button mode="outlined" compact onPress={() => confirmAction(item, 'cancel')} style={styles.actionBtn}>{t('purchaseOrderList.cancel')}</Button>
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
        <Appbar.Content title={t('purchaseOrderList.headerTitle')} />
        {!isOperationsReadOnly && canOpenAIWorkspace && (
          <Appbar.Action icon="robot-outline" onPress={() => navigation.dispatch(CommonActions.navigate('FAAITab', { screen: 'AIChat', params: { entityType: 'PURCHASE', initialMessage: t('purchaseOrderList.aiCreatePrompt') } }))} />
        )}
        {!isOperationsReadOnly && (
          <Appbar.Action
            testID="pm-procurement-confirm-btn"
            icon="truck-check"
          />
        )}
        <Appbar.Action icon="refresh" onPress={onRefresh} />
      </Appbar.Header>

      {/* SP6 #36 — 出纳付款 + 采购异常 快捷入口 (防呆 Rule 5: 有入口不死循环) */}
      {!isOperationsReadOnly && <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={styles.quickBar}
        contentContainerStyle={styles.quickBarContent}
      >
        <TouchableOpacity
          style={styles.quickCard}
          onPress={() => (navigation as Nav & { navigate: (name: string) => void }).navigate('PurchaseExceptionList')}
          activeOpacity={0.75}
        >
          <View style={[styles.quickIcon, { backgroundColor: '#C6282820' }]}>
            <Icon source="alert-circle-outline" size={22} color="#C62828" />
          </View>
          <Text style={styles.quickCardTitle}>{t('purchaseOrderList.quickExceptionTitle')}</Text>
          <Text style={styles.quickCardDesc}>{t('purchaseOrderList.quickExceptionDesc')}</Text>
        </TouchableOpacity>
      </ScrollView>}

      <View style={styles.filterRow}>
        <SegmentedButtons
          value={statusFilter}
          onValueChange={setStatusFilter}
          buttons={[
            { value: 'all', label: t('purchaseOrderList.filterAll') },
            { value: 'DRAFT', label: t('purchaseOrderList.filterDraft') },
            { value: 'APPROVED', label: t('purchaseOrderList.filterApproved') },
            { value: 'COMPLETED', label: t('purchaseOrderList.filterCompleted') },
          ]}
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
            ListEmptyComponent={<Text style={styles.empty}>{t('purchaseOrderList.empty')}</Text>}
          />
        )}
      </View>

      <View onLayout={event => setFooterHeight(event.nativeEvent.layout.height)}>
      {isOperationsReadOnly && <StickyFooterSummary
        stats={(summary?.stats ?? []).filter(stat => !stat.canViewPrice)}
        loading={summary == null && !loading}
      />}
      {!isOperationsReadOnly && <StickyFooterSummary
        stats={summary?.stats ?? []}
        loading={summary == null && !loading}
        onAIAnalyze={canOpenAIWorkspace ? () =>
          navigation.dispatch(CommonActions.navigate('FAAITab', {
            screen: 'AIChat',
            params: {
              entityType: 'PURCHASE',
              initialMessage: t('purchaseOrderList.aiAnalyzePrompt', {
                summary: formatSummaryForAI(summary, { filter: { status: statusFilter } }),
              }),
            },
          }))
        : undefined}
      />}
      </View>
      {!isOperationsReadOnly && <FAB
        icon="plus"
        style={[styles.fab, { bottom: footerHeight }]}
        onPress={() => navigation.navigate('PurchaseOrderCreate')}
        label={t('purchaseOrderList.createFab')}
      />}

      {!isOperationsReadOnly && <RowActionBottomSheet
        visible={actionSheetVisible}
        onClose={() => setActionSheetVisible(false)}
        actions={rowActions}
        title={selectedOrder ? t('purchaseOrderList.sheetTitle', { orderNumber: selectedOrder.orderNumber }) : ''}
        aiTriggerEnabled={canOpenAIWorkspace}
        onAITrigger={() => {
          if (!selectedOrder || !canOpenAIWorkspace) return;
          navigation.dispatch(CommonActions.navigate('FAAITab', {
            screen: 'AIChat',
            params: { entityType: 'PURCHASE', initialMessage: `${selectedOrder.orderNumber}: ` },
          }));
        }}
      />}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  // SP6 #36 — 快捷入口条
  quickBar: { flexGrow: 0, flexShrink: 0, backgroundColor: '#fff', borderBottomWidth: 1, borderBottomColor: '#f0f0f0' },
  quickBarContent: { paddingHorizontal: 12, paddingVertical: 10, gap: 10, flexDirection: 'row' },
  quickCard: {
    width: 120,
    backgroundColor: '#F8FAFB',
    borderRadius: 10,
    padding: 10,
    borderWidth: 1,
    borderColor: '#E8ECF0',
    alignItems: 'center',
  },
  quickIcon: { width: 40, height: 40, borderRadius: 20, alignItems: 'center', justifyContent: 'center', marginBottom: 6 },
  quickCardTitle: { fontSize: 13, fontWeight: '600', color: '#333', textAlign: 'center' },
  quickCardDesc: { fontSize: 11, color: '#888', textAlign: 'center', marginTop: 2 },
  filterRow: { paddingHorizontal: 12, paddingVertical: 8, backgroundColor: '#fff' },
  segmented: { },
  listWrap: { flex: 1 },
  loader: { flex: 1, justifyContent: 'center' },
  list: { padding: 12, paddingBottom: 80 },
  card: { marginBottom: 10, borderRadius: 10 },
  cardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  orderNumber: { fontWeight: '700' },
  chip: { height: 26 },
  cardRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 3 },
  label: { color: '#909399', fontSize: 13 },
  value: { fontSize: 13, color: '#333' },
  amount: { fontWeight: '600', color: '#e6a23c' },
  actions: { flexDirection: 'row', gap: 8, marginTop: 10, paddingTop: 10, borderTopWidth: 1, borderTopColor: '#f0f0f0' },
  actionBtn: { flex: 1 },
  empty: { textAlign: 'center', marginTop: 60, color: '#999' },
  fab: {
    position: 'absolute',
    margin: 16,
    right: 0,
    bottom: 0,
  },
});
