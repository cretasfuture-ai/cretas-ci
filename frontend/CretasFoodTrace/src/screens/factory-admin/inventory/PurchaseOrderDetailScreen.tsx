import React, { useState, useEffect } from 'react';
import { View, StyleSheet, ScrollView } from 'react-native';
import { Text, Appbar, Card, Chip, Button, ActivityIndicator, DataTable, Divider } from 'react-native-paper';
import { useNavigation, useRoute, RouteProp } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { FAManagementStackParamList } from '../../../types/navigation';
import { purchaseApiClient, PurchaseOrder } from '../../../services/api/purchaseApiClient';
import { formatVisibleOrderAmount } from '../../../utils/visibleOrderAmount';
import { todayIso } from '../../../utils/orderDate';
import { AttachmentList, AttachmentUploadButton } from '../../../components/attachment';
import { useAuthStore } from '../../../store/authStore';
import { MissingRouteParams } from '../../../components/common/MissingRouteParams';
import { isMobileBusinessObserver } from '../../../utils/mobileRoleBoundaries';
import { AppDialogHost, appAlert, appPrompt } from '../../../components/ui';
import { resolvePurchaseOrderStatus } from '../../../utils/purchaseOrderStatus';

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;

// 状态文案取自 utils/purchaseOrderStatus —— App 侧单一来源。
// ⛔ 不要在这里再抄一份 STATUS_MAP (见该文件顶部的背景说明)。

export default function PurchaseOrderDetailScreen() {
  const { t } = useTranslation('management');
  const navigation = useNavigation<Nav>();
  const user = useAuthStore((state) => state.user);
  const isOperationsReadOnly = isMobileBusinessObserver(user);
  const route = useRoute<RouteProp<FAManagementStackParamList, 'PurchaseOrderDetail'>>();
  // ⚠️ 见 SalesOrderDetailScreen 同处注释: 裸解构会把整棵导航树打崩, 不只是这一屏。
  const { orderId } = (route.params ?? {}) as { orderId?: string };

  const [order, setOrder] = useState<PurchaseOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [attachmentRefreshKey, setAttachmentRefreshKey] = useState(0);

  useEffect(() => { if (orderId) loadOrder(); }, [orderId]);

  // ⛔ 必须在所有 hook 之后。
  if (!orderId) {
    return (
      <MissingRouteParams
        title={t('purchaseOrderDetail.title')}
        hint={t('purchaseOrderDetail.missingHint')}
        onBack={() => navigation.goBack()}
      />
    );
  }

  const loadOrder = async () => {
    try {
      setLoading(true);
      const res = await purchaseApiClient.getOrder(orderId);
      if (res.success) setOrder(res.data);
    } catch { appAlert(t('purchaseOrderDetail.errorTitle'), t('purchaseOrderDetail.loadError')); }
    finally { setLoading(false); }
  };

  const handleAction = async (action: string) => {
    const currentUser = useAuthStore.getState().user;
    if (!currentUser || isMobileBusinessObserver(currentUser)) return;
    const actionLabels: Record<string, string> = {
      submit: t('purchaseOrderDetail.actions.submit'),
      approve: t('purchaseOrderDetail.actions.approve'),
      reject: t('purchaseOrderDetail.actions.reject'),
      cancel: t('purchaseOrderDetail.actions.cancel'),
    };
    appAlert(t('purchaseOrderDetail.confirmTitle'), t('purchaseOrderDetail.confirmAction', { action: actionLabels[action] }), [
      { text: t('purchaseOrderDetail.cancel'), style: 'cancel' },
      { text: t('purchaseOrderDetail.confirm'), onPress: async () => {
        const currentUser = useAuthStore.getState().user;
        if (!currentUser || isMobileBusinessObserver(currentUser)) return;
        try {
          let res;
          switch (action) {
            case 'submit': res = await purchaseApiClient.submitOrder(orderId); break;
            case 'approve': res = await purchaseApiClient.approveOrder(orderId); break;
            case 'reject': res = await purchaseApiClient.rejectOrder(orderId); break;
            case 'cancel': res = await purchaseApiClient.cancelOrder(orderId); break;
          }
          if (res?.success) { appAlert(t('purchaseOrderDetail.successTitle'), t('purchaseOrderDetail.actionSuccess')); loadOrder(); }
        } catch { appAlert(t('purchaseOrderDetail.errorTitle'), t('purchaseOrderDetail.actionFailed')); }
      }},
    ]);
  };

  const handleEditDraft = () => {
    const currentUser = useAuthStore.getState().user;
    if (!order || !currentUser || isMobileBusinessObserver(currentUser)) return;
    // ⛔ 原本用 Alert.prompt —— iOS 专有 API, Android 上「编辑备注」是死按钮。
    appPrompt(
      t('purchaseOrderDetail.editRemarkTitle'),
      t('purchaseOrderDetail.editRemarkMessage'),
      async (newRemark) => {
          const currentUser = useAuthStore.getState().user;
          if (!currentUser || isMobileBusinessObserver(currentUser)) return;
          try {
            const items: { materialTypeId: string; quantity: number; unitPrice: number; unit: string }[] = [];
            for (const item of order.items || []) {
              if (item.unitPrice === null || !Number.isFinite(item.unitPrice)) {
                appAlert(t('purchaseOrderDetail.cannotSaveTitle'), t('purchaseOrderDetail.missingUnitPrice'));
                return;
              }
              items.push({
              materialTypeId: item.materialTypeId,
              quantity: item.quantity,
              unitPrice: item.unitPrice,
              unit: item.unit || 'kg',
              });
            }
            const res = await purchaseApiClient.updateOrder(orderId, {
              supplierId: order.supplierId,
              // 后端 @NotNull —— 改备注也走整单更新契约, 不带就 400。
              // 用单据自己的下单日期, 不是今天: 这是"改备注", 不该把历史单的下单日期改掉。
              orderDate: order.orderDate || todayIso(),
              items,
              remark: newRemark || order.remark,
            });
            if (res?.success) { appAlert(t('purchaseOrderDetail.successTitle'), t('purchaseOrderDetail.updated')); loadOrder(); }
          } catch { appAlert(t('purchaseOrderDetail.updateFailedTitle'), t('purchaseOrderDetail.updateFailedMessage')); }
      },
      {
        defaultValue: order.remark || '',
        placeholder: t('purchaseOrderDetail.remarkPlaceholder'),
        multiline: true,
        confirmText: t('purchaseOrderDetail.save'),
        required: false,
      },
    );
  };

  if (loading) return (
    <View style={styles.container}>
      <Appbar.Header><Appbar.BackAction onPress={() => navigation.goBack()} /><Appbar.Content title={t('purchaseOrderDetail.title')} /></Appbar.Header>
      <ActivityIndicator style={styles.loader} size="large" />
    </View>
  );

  if (!order) return (
    <View style={styles.container}>
      <Appbar.Header><Appbar.BackAction onPress={() => navigation.goBack()} /><Appbar.Content title={t('purchaseOrderDetail.title')} /></Appbar.Header>
      <Text style={styles.empty}>{t('purchaseOrderDetail.notFound')}</Text>
    </View>
  );

  const status = resolvePurchaseOrderStatus(order);

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('purchaseOrderDetail.title')} />
        <Appbar.Action icon="refresh" onPress={loadOrder} />
      </Appbar.Header>

      <ScrollView style={styles.scroll}>
        {/* 基本信息 */}
        <Card style={styles.card}>
          <Card.Content>
            <View style={styles.row}>
              <Text variant="titleMedium" style={styles.bold}>{order.orderNumber}</Text>
              <Chip style={{ backgroundColor: status.color + '20' }} textStyle={{ color: status.color, fontSize: 12 }}>{String(status.label)}</Chip>
            </View>
            <Divider style={styles.divider} />
            <InfoRow label={t('purchaseOrderDetail.supplier')} value={order.supplierName || order.supplierId} />
            <InfoRow label={t('purchaseOrderDetail.totalAmount')} value={formatVisibleOrderAmount(order.totalAmount)} valueStyle={styles.amountText} />
            <InfoRow label={t('purchaseOrderDetail.orderDate')} value={order.orderDate} />
            <InfoRow label={t('purchaseOrderDetail.expectedDelivery')} value={order.expectedDeliveryDate || '-'} />
            <InfoRow label={t('purchaseOrderDetail.approvedBy')} value={order.approvedBy || '-'} />
            {order.remark ? <InfoRow label={t('purchaseOrderDetail.remark')} value={order.remark} /> : null}
          </Card.Content>
        </Card>

        {/* 订单明细 */}
        <Card style={styles.card}>
          <Card.Title title={t('purchaseOrderDetail.itemsTitle')} titleVariant="titleSmall" />
          <Card.Content>
            <DataTable>
              <DataTable.Header>
                <DataTable.Title>{t('purchaseOrderDetail.colMaterial')}</DataTable.Title>
                <DataTable.Title numeric>{t('purchaseOrderDetail.colQuantity')}</DataTable.Title>
                <DataTable.Title numeric>{t('purchaseOrderDetail.colReceived')}</DataTable.Title>
                <DataTable.Title numeric>{t('purchaseOrderDetail.colUnitPrice')}</DataTable.Title>
              </DataTable.Header>
              {(order.items || []).map((item, idx) => (
                <DataTable.Row key={idx}>
                  <DataTable.Cell>{item.materialName || item.materialTypeId}</DataTable.Cell>
                  <DataTable.Cell numeric>{item.quantity} {item.unit}</DataTable.Cell>
                  <DataTable.Cell numeric>{item.receivedQuantity}</DataTable.Cell>
                  <DataTable.Cell numeric>{formatVisibleOrderAmount(item.unitPrice)}</DataTable.Cell>
                </DataTable.Row>
              ))}
            </DataTable>
          </Card.Content>
        </Card>

        {/* 收货记录 */}
        {(order.receiveRecords || []).length > 0 && (
          <Card style={styles.card}>
            <Card.Title title={t('purchaseOrderDetail.receiveRecordsTitle')} titleVariant="titleSmall" />
            <Card.Content>
              {order.receiveRecords!.map((rec, idx) => (
                <View key={idx} style={styles.receiveItem}>
                  <View style={styles.row}>
                    <Text style={styles.receiveNum}>{rec.receiveNumber}</Text>
                    <Text style={styles.receiveDate}>{rec.receiveDate}</Text>
                  </View>
                  {(rec.items || []).map((ri, j) => (
                    <Text key={j} style={styles.receiveDetail}>
                      {ri.materialName || ri.materialTypeId}: {ri.receivedQuantity} {ri.unit}
                    </Text>
                  ))}
                </View>
              ))}
            </Card.Content>
          </Card>
        )}

        {/* 附件 (C-ATT-1) */}
        <Card style={styles.card}>
          <Card.Title title={t('purchaseOrderDetail.attachmentsTitle')} titleVariant="titleSmall" />
          <Card.Content>
            <AttachmentList
              entityType="PURCHASE_ORDER"
              entityId={String(orderId)}
              refreshKey={attachmentRefreshKey}
            />
            {!isOperationsReadOnly && <AttachmentUploadButton
              entityType="PURCHASE_ORDER"
              entityId={String(orderId)}
              businessTag="PURCHASE_DOC"
              onUploaded={() => setAttachmentRefreshKey(k => k + 1)}
            />}
          </Card.Content>
        </Card>

        {/* 操作按钮 */}
        {!isOperationsReadOnly && <View style={styles.actionBar}>
          {order.status === 'DRAFT' && (
            <>
              <Button mode="contained" onPress={() => handleAction('submit')} style={styles.actionBtn}>{t('purchaseOrderDetail.actions.submit')}</Button>
              <Button mode="contained-tonal" onPress={handleEditDraft} style={styles.actionBtn}>{t('purchaseOrderDetail.edit')}</Button>
              <Button mode="outlined" onPress={() => handleAction('cancel')} style={styles.actionBtn}>{t('purchaseOrderDetail.cancel')}</Button>
            </>
          )}
          {order.status === 'SUBMITTED' && (
            <>
              <Button mode="contained" onPress={() => handleAction('approve')} style={styles.actionBtn}>{t('purchaseOrderDetail.actions.approve')}</Button>
              <Button mode="outlined" textColor="#f56c6c" onPress={() => handleAction('reject')} style={styles.actionBtn}>{t('purchaseOrderDetail.actions.reject')}</Button>
            </>
          )}
        </View>}

        <View style={{ height: 30 }} />
      </ScrollView>
      <AppDialogHost key={isOperationsReadOnly ? 'observer' : 'writer'} />
    </View>
  );
}

function InfoRow({ label, value, valueStyle }: { label: string; value: string; valueStyle?: any }) {
  return (
    <View style={styles.infoRow}>
      <Text style={styles.infoLabel}>{label}</Text>
      <Text style={[styles.infoValue, valueStyle]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  scroll: { flex: 1 },
  loader: { flex: 1, justifyContent: 'center' },
  empty: { textAlign: 'center', marginTop: 60, color: '#999' },
  card: { margin: 12, marginBottom: 0, borderRadius: 10 },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  bold: { fontWeight: '700' },
  divider: { marginVertical: 10 },
  infoRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 4 },
  infoLabel: { color: '#909399', fontSize: 13 },
  infoValue: { fontSize: 13, color: '#333' },
  amountText: { fontWeight: '700', color: '#e6a23c' },
  receiveItem: { paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: '#f0f0f0' },
  receiveNum: { fontWeight: '600', fontSize: 13 },
  receiveDate: { fontSize: 12, color: '#909399' },
  receiveDetail: { fontSize: 12, color: '#666', marginTop: 2, marginLeft: 8 },
  actionBar: { flexDirection: 'row', gap: 10, padding: 12 },
  actionBtn: { flex: 1 },
});
