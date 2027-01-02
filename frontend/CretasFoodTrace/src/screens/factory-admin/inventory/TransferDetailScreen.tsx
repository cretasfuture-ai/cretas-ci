import React, { useState, useEffect } from 'react';
import { View, StyleSheet, ScrollView } from 'react-native';
import { Text, Appbar, Card, Chip, Button, ActivityIndicator, DataTable, Divider, TextInput } from 'react-native-paper';
import { useNavigation, useRoute, RouteProp } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { FAManagementStackParamList } from '../../../types/navigation';
import { transferApiClient, InternalTransfer } from '../../../services/api/transferApiClient';
import { useAuthStore } from '../../../store/authStore';
import { formatNumberWithCommas } from '../../../utils/formatters';
import { createWarehouseDeliveryUuid, getOrCreateWarehouseDeliveryRequestKey, loadWarehouseDeliveryPending, persistResolvedWarehouseDelivery, saveWarehouseDeliveryPending, validateWarehouseReceipt, warehouseDeliveryMatchesPending, type DeliveryQuantity, type WarehouseDeliveryPending } from '../../../utils/warehouseTransferDelivery';
import { AppDialogHost, appAlert } from '../../../components/ui';
import { hasModulePermission } from '../../../utils/permissionHelper';
import type { WarehouseTransferDelivery } from '../../../utils/warehouseTransferDelivery';

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;

const STATUS_MAP: Record<string, { labelKey: string; color: string }> = {
  DRAFT: { labelKey: 'transferDetail.status.DRAFT', color: '#909399' },
  REQUESTED: { labelKey: 'transferDetail.status.REQUESTED', color: '#e6a23c' },
  APPROVED: { labelKey: 'transferDetail.status.APPROVED', color: '#409eff' },
  REJECTED: { labelKey: 'transferDetail.status.REJECTED', color: '#f56c6c' },
  SHIPPED: { labelKey: 'transferDetail.status.SHIPPED', color: '#e6a23c' },
  RECEIVED: { labelKey: 'transferDetail.status.RECEIVED', color: '#409eff' },
  CONFIRMED: { labelKey: 'transferDetail.status.CONFIRMED', color: '#67c23a' },
  CANCELLED: { labelKey: 'transferDetail.status.CANCELLED', color: '#909399' },
};

const STEP_KEYS = ['DRAFT', 'REQUESTED', 'APPROVED', 'SHIPPED', 'RECEIVED', 'CONFIRMED'];

export default function TransferDetailScreen() {
  const { t } = useTranslation('management');
  const navigation = useNavigation<Nav>();
  const route = useRoute<RouteProp<FAManagementStackParamList, 'TransferDetail'>>();
  const { transferId } = route.params;
  const { user } = useAuthStore();
  const factoryId = user?.factoryId || user?.factoryUser?.factoryId || '';

  const [transfer, setTransfer] = useState<InternalTransfer | null>(null);
  const [loading, setLoading] = useState(true);
  const [delivery, setDelivery] = useState<WarehouseTransferDelivery | null>(null);
  const [deliveryLoading, setDeliveryLoading] = useState(false);
  const [receiptQuantities, setReceiptQuantities] = useState<Record<number, number>>({});
  const [submittingDelivery, setSubmittingDelivery] = useState(false);
  const [requestKey, setRequestKey] = useState<string | null>(null);
  const [deliveryUnknown, setDeliveryUnknown] = useState(false);
  const [pendingDelivery, setPendingDelivery] = useState<WarehouseDeliveryPending | null>(null);
  const canWriteWarehouse = hasModulePermission(user, 'warehouse', 'write');

  useEffect(() => { loadTransfer(); }, [transferId]);
  useEffect(() => { (async () => { try { const uid = String(user?.id || 'unknown'); const pending = await loadWarehouseDeliveryPending(factoryId, uid, transferId); if (pending) { setRequestKey(pending.requestKey); if (pending.state !== 'resolved') { setPendingDelivery(pending); setReceiptQuantities(pending.itemQuantities); setDeliveryUnknown(pending.state === 'unknown'); } } else { const next = await getOrCreateWarehouseDeliveryRequestKey(factoryId, uid, transferId); if (next) setRequestKey(next); else appAlert(t('transferDetail.storageSaveFailedTitle'), t('transferDetail.storageSaveBlocked')); } } catch (error) { appAlert(t('transferDetail.storageRestoreFailedTitle'), error instanceof Error ? error.message : t('transferDetail.storageSaveBlocked')); } })(); }, [factoryId, transferId, user?.id]);

  const loadTransfer = async () => {
    try {
      setLoading(true);
      const res = await transferApiClient.getTransfer(transferId);
      if (res.success) setTransfer(res.data);
    } catch { appAlert(t('transferDetail.errorTitle'), t('transferDetail.loadFailed')); }
    finally { setLoading(false); }
  };

  const loadDelivery = async () => {
    try { setDeliveryLoading(true); const res = await transferApiClient.getWarehouseDelivery(transferId, factoryId); if (res.success) { setDelivery(res.data); if (pendingDelivery && requestKey && warehouseDeliveryMatchesPending(res.data, pendingDelivery)) { const next = createWarehouseDeliveryUuid(); if (await persistResolvedWarehouseDelivery(pendingDelivery, next)) { setPendingDelivery(null); setDeliveryUnknown(false); setReceiptQuantities({}); setRequestKey(next); } else { setDeliveryUnknown(true); appAlert(t('transferDetail.deliveryRotateFailedTitle'), t('transferDetail.deliveryRotateFailedMessage')); } } } }
    catch (error) { setDeliveryUnknown(true); appAlert(t('transferDetail.deliveryReadFailedTitle'), t('transferDetail.deliveryReadFailedSuffix', { message: error instanceof Error ? error.message : t('transferDetail.deliveryReadFailedFallback') })); }
    finally { setDeliveryLoading(false); }
  };
  useEffect(() => { loadDelivery(); }, [transferId, factoryId, pendingDelivery, requestKey]);
  const refreshAll = async () => { await Promise.all([loadTransfer(), loadDelivery()]); };
  const dispatchWarehouse = async () => { if (!canWriteWarehouse) return; if (submittingDelivery) return; setSubmittingDelivery(true); try { const res = await transferApiClient.dispatchWarehouseTransfer(transferId, factoryId); if (res.success) { await refreshAll(); appAlert(t('transferDetail.successTitle'), t('transferDetail.dispatchRecorded')); } else appAlert(t('transferDetail.dispatchIncompleteTitle'), res.message || t('transferDetail.dispatchIncompleteFallback')); } catch (error) { appAlert(t('transferDetail.dispatchFailedTitle'), error instanceof Error ? error.message : t('transferDetail.deliveryReadFailedFallback')); } finally { setSubmittingDelivery(false); } };
  const receiveWarehouse = async () => { if (!canWriteWarehouse) return; if (!delivery || !requestKey || submittingDelivery) return; const rows: DeliveryQuantity[] = delivery.items.map(item => ({ itemId: item.id, unit: item.unit, pendingQuantity: item.pendingQuantity, quantity: receiptQuantities[item.id] || 0 })); const checked = validateWarehouseReceipt(rows); if (!checked.valid) { appAlert(t('transferDetail.checkQtyTitle'), checked.reason || t('transferDetail.checkQtyFallback')); return; } if (pendingDelivery && JSON.stringify(pendingDelivery.itemQuantities) !== JSON.stringify(checked.quantities)) { appAlert(t('transferDetail.pendingImmutableTitle'), t('transferDetail.pendingImmutableMessage')); return; } const envelope: WarehouseDeliveryPending = { factoryId, userId: String(user?.id || 'unknown'), transferId, requestKey, itemQuantities: checked.quantities, state: 'pending' }; if (!(await saveWarehouseDeliveryPending(envelope))) { appAlert(t('transferDetail.storageSaveFailedTitle'), t('transferDetail.savePreventDuplicate')); return; } setPendingDelivery(envelope); setSubmittingDelivery(true); try { const res = await transferApiClient.receiveWarehouseTransfer(transferId, { requestKey, itemQuantities: checked.quantities }, factoryId); if (!res.success) { await saveWarehouseDeliveryPending({ ...envelope, state: 'unknown' }); setDeliveryUnknown(true); appAlert(t('transferDetail.receiveIncompleteTitle'), res.message || t('transferDetail.receiveIncompleteFallback')); return; } setDelivery(res.data); if (!warehouseDeliveryMatchesPending(res.data, envelope)) { await saveWarehouseDeliveryPending({ ...envelope, state: 'unknown' }); setDeliveryUnknown(true); appAlert(t('transferDetail.receiveUnknownTitle'), t('transferDetail.receiveUnknownMessage')); return; } const next = createWarehouseDeliveryUuid(); if (!(await persistResolvedWarehouseDelivery(envelope, next))) { setDeliveryUnknown(true); appAlert(t('transferDetail.receiveRotateFailedTitle'), t('transferDetail.receiveRotateFailedMessage')); return; } setPendingDelivery(null); setReceiptQuantities({}); setDeliveryUnknown(false); setRequestKey(next); appAlert(t('transferDetail.successTitle'), t('transferDetail.receiveRecorded')); } catch (error) { await saveWarehouseDeliveryPending({ ...envelope, state: 'unknown' }); setPendingDelivery(envelope); setDeliveryUnknown(true); await loadDelivery(); appAlert(t('transferDetail.receiveUnknownTitle'), t('transferDetail.receiveUnknownSuffix', { message: error instanceof Error ? error.message : t('transferDetail.networkFailed') })); } finally { setSubmittingDelivery(false); } };

  const handleAction = async (action: string) => {
    const labelKeys: Record<string, string> = {
      request: 'transferDetail.actions.request',
      approve: 'transferDetail.actions.approve',
      reject: 'transferDetail.actions.reject',
      ship: 'transferDetail.actions.ship',
      receive: 'transferDetail.actions.receive',
      confirm: 'transferDetail.actions.confirm',
      cancel: 'transferDetail.actions.cancel',
    };
    const actionLabel = labelKeys[action] ? t(labelKeys[action]) : action;
    appAlert(t('transferDetail.confirmTitle'), t('transferDetail.confirmAction', { action: actionLabel }), [
      { text: t('transferDetail.actions.cancel'), style: 'cancel' },
      { text: t('transferDetail.ok'), onPress: async () => {
        try {
          const actionMap: Record<string, (id: string) => Promise<{ success: boolean; data: InternalTransfer }>> = {
            request: (id) => transferApiClient.requestTransfer(id),
            approve: (id) => transferApiClient.approveTransfer(id),
            reject: (id) => transferApiClient.rejectTransfer(id),
            ship: (id) => transferApiClient.shipTransfer(id),
            receive: (id) => transferApiClient.receiveTransfer(id),
            confirm: (id) => transferApiClient.confirmTransfer(id),
            cancel: (id) => transferApiClient.cancelTransfer(id),
          };
          const fn = actionMap[action];
          if (fn) {
            const res = await fn(transferId);
            if (res?.success) { appAlert(t('transferDetail.successTitle'), t('transferDetail.actionSuccess')); loadTransfer(); }
          }
        } catch { appAlert(t('transferDetail.errorTitle'), t('transferDetail.actionFailed')); }
      }},
    ]);
  };

  if (loading) return (
    <View style={styles.container}>
      <Appbar.Header><Appbar.BackAction onPress={() => navigation.goBack()} /><Appbar.Content title={String(t('transferDetail.title'))} /></Appbar.Header>
      <ActivityIndicator style={styles.loader} size="large" />
    </View>
  );

  if (!transfer) return (
    <View style={styles.container}>
      <Appbar.Header><Appbar.BackAction onPress={() => navigation.goBack()} /><Appbar.Content title={String(t('transferDetail.title'))} /></Appbar.Header>
      <Text style={styles.empty}>{t('transferDetail.notFound')}</Text>
    </View>
  );

  const statusEntry = STATUS_MAP[transfer.status];
  const status = { label: statusEntry ? t(statusEntry.labelKey) : transfer.status, color: statusEntry?.color || '#909399' };
  const isOutbound = transfer.sourceFactoryId === factoryId;
  const currentStep = STEP_KEYS.indexOf(transfer.status);

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={String(t('transferDetail.title'))} />
        <Appbar.Action testID="transfer-detail-refresh" icon="refresh" onPress={refreshAll} />
      </Appbar.Header>

      <ScrollView style={styles.scroll}>
        {/* 状态流转 */}
        <Card style={styles.card}>
          <Card.Content>
            <View style={styles.stepsRow}>
              {STEP_KEYS.map((stepKey, idx) => (
                <View key={stepKey} style={styles.stepItem}>
                  <View style={[styles.stepDot, idx <= currentStep && { backgroundColor: '#409eff' }]} />
                  <Text style={[styles.stepLabel, idx <= currentStep && { color: '#409eff' }]}>{t(`transferDetail.steps.${stepKey}`)}</Text>
                  {idx < STEP_KEYS.length - 1 && <View style={[styles.stepLine, idx < currentStep && { backgroundColor: '#409eff' }]} />}
                </View>
              ))}
            </View>
          </Card.Content>
        </Card>

        {/* 基本信息 */}
        <Card style={styles.card}>
          <Card.Content>
            <View style={styles.row}>
              <Text variant="titleMedium" style={styles.bold}>{transfer.transferNumber}</Text>
              <Chip style={{ backgroundColor: status.color + '20' }} textStyle={{ color: status.color, fontSize: 12 }}>{String(status.label)}</Chip>
            </View>
            <Divider style={styles.divider} />
            <InfoRow label={t('transferDetail.labelType')} value={transfer.transferType === 'HQ_TO_BRANCH' ? t('transferDetail.typeHqToBranch') : transfer.transferType === 'BRANCH_TO_BRANCH' ? t('transferDetail.typeBranchToBranch') : t('transferDetail.typeBranchToHq')} />
            <InfoRow label={t('transferDetail.labelSource')} value={transfer.sourceFactory?.name || transfer.sourceFactoryId} />
            <InfoRow label={t('transferDetail.labelTarget')} value={transfer.targetFactory?.name || transfer.targetFactoryId} />
            <InfoRow label={t('transferDetail.labelAmount')} value={`¥${formatNumberWithCommas(transfer.totalAmount)}`} valueStyle={styles.amountText} />
            <InfoRow label={t('transferDetail.labelTransferDate')} value={transfer.transferDate} />
            <InfoRow label={t('transferDetail.labelExpectedArrival')} value={transfer.expectedArrivalDate || '-'} />
            <InfoRow label={t('transferDetail.labelRequestedBy')} value={transfer.requestedBy || '-'} />
            <InfoRow label={t('transferDetail.labelApprovedBy')} value={transfer.approvedBy || '-'} />
            {transfer.remark ? <InfoRow label={t('transferDetail.labelRemark')} value={transfer.remark} /> : null}
          </Card.Content>
        </Card>

        {/* 明细 */}
        <Card style={styles.card}>
          <Card.Title title={String(t('transferDetail.detailTitle'))} titleVariant="titleSmall" />
          <Card.Content>
            <DataTable>
              <DataTable.Header>
                <DataTable.Title>{t('transferDetail.colType')}</DataTable.Title>
                <DataTable.Title>{t('transferDetail.colName')}</DataTable.Title>
                <DataTable.Title numeric>{t('transferDetail.colQty')}</DataTable.Title>
                <DataTable.Title numeric>{t('transferDetail.colReceived')}</DataTable.Title>
              </DataTable.Header>
              {(transfer.items || []).map((item, idx) => (
                <DataTable.Row key={idx}>
                  <DataTable.Cell>{item.itemType === 'RAW_MATERIAL' ? t('transferDetail.itemRawMaterial') : t('transferDetail.itemFinishedProduct')}</DataTable.Cell>
                  <DataTable.Cell>{item.materialTypeName || item.productTypeName || '-'}</DataTable.Cell>
                  <DataTable.Cell numeric>{item.quantity} {item.unit}</DataTable.Cell>
                  <DataTable.Cell numeric>{item.receivedQuantity}</DataTable.Cell>
                </DataTable.Row>
              ))}
            </DataTable>
          </Card.Content>
        </Card>

        {/* 操作按钮 */}
        <View style={styles.actionBar}>
          {transfer.status === 'DRAFT' && (
            <>
              <Button mode="contained" onPress={() => handleAction('request')} style={styles.actionBtn}>{t('transferDetail.actions.request')}</Button>
              <Button mode="outlined" onPress={() => handleAction('cancel')} style={styles.actionBtn}>{t('transferDetail.actions.cancel')}</Button>
            </>
          )}
          {transfer.status === 'REQUESTED' && (
            <>
              <Button mode="contained" onPress={() => handleAction('approve')} style={styles.actionBtn}>{t('transferDetail.actions.approve')}</Button>
              <Button mode="outlined" textColor="#f56c6c" onPress={() => handleAction('reject')} style={styles.actionBtn}>{t('transferDetail.actions.reject')}</Button>
            </>
          )}
          {transfer.status === 'APPROVED' && isOutbound && transfer.sourceFactoryId !== transfer.targetFactoryId && (
            <Button mode="contained" onPress={() => handleAction('ship')} style={styles.actionBtn}>{t('transferDetail.actions.ship')}</Button>
          )}
          {transfer.status === 'APPROVED' && transfer.sourceFactoryId === transfer.targetFactoryId && (
            <Button mode="outlined" onPress={() => handleAction('confirm')} style={styles.actionBtn}>{t('transferDetail.legacyConfirm')}</Button>
          )}
          {transfer.status === 'SHIPPED' && !isOutbound && transfer.sourceFactoryId !== transfer.targetFactoryId && (
            <Button mode="contained" onPress={() => handleAction('receive')} style={styles.actionBtn}>{t('transferDetail.actions.receive')}</Button>
          )}
          {transfer.status === 'RECEIVED' && !isOutbound && transfer.sourceFactoryId !== transfer.targetFactoryId && (
            <Button mode="contained" onPress={() => handleAction('confirm')} style={styles.actionBtn}>{t('transferDetail.actions.confirm')}</Button>
          )}
        </View>

        {transfer.sourceFactoryId === transfer.targetFactoryId && (
          <Card style={styles.card}>
            <Card.Title title={String(t('transferDetail.deliveryTitle'))} />
            <Card.Content>
              {deliveryLoading ? <ActivityIndicator /> : !delivery ? <Text>{t('transferDetail.deliveryLoadFailed')}</Text> : !delivery.supported ? <Text>{t('transferDetail.deliveryUnsupported')}</Text> : <>
                {deliveryUnknown ? <Text style={styles.unknownText}>{t('transferDetail.deliveryUnknownBanner')}</Text> : null}<Text style={styles.contextText}>{t('transferDetail.deliveryContext', { number: delivery.transferNumber, stage: delivery.staged ? (delivery.stage === 'CONFIRMED' ? t('transferDetail.stageConfirmed') : t('transferDetail.stagePartial')) : t('transferDetail.stagePendingDispatch') })}</Text>
                    {delivery.items.map(item => <View key={item.id} style={styles.deliveryRow}><Text style={styles.deliveryName}>{t('transferDetail.itemBatch', { name: item.itemName, batchId: item.sourceBatchId })}</Text><Text>{t('transferDetail.itemQuantities', { shipped: item.shippedQuantity, received: item.receivedQuantity, pending: item.pendingQuantity, unit: item.unit })}</Text>{item.receipts.map(receipt => <Text key={`${receipt.operationId}-${receipt.requestKey}`}>{t('transferDetail.receiptBatch', { batchId: receipt.targetBatchId, quantity: receipt.quantity, unit: receipt.unit })}</Text>)}{delivery.staged && item.pendingQuantity > 0 ? <TextInput testID={`warehouse-delivery-qty-${item.id}`} label={String(t('transferDetail.thisReceiptQty'))} value={String(receiptQuantities[item.id] ?? '')} onChangeText={value => setReceiptQuantities(current => ({ ...current, [item.id]: Number(value) || 0 }))} keyboardType="numeric" mode="outlined" disabled={submittingDelivery} style={styles.receiptInput} /> : null}</View>)}
                    {canWriteWarehouse ? <View style={styles.actionBar}>{!delivery.staged && transfer.status === 'APPROVED' ? <Button mode="contained" onPress={dispatchWarehouse} loading={submittingDelivery} disabled={submittingDelivery} style={styles.actionBtn}>{t('transferDetail.confirmWarehouseDispatch')}</Button> : null}{delivery.staged && delivery.items.some(item => item.pendingQuantity > 0) ? <Button testID="warehouse-delivery-submit" mode="contained" onPress={receiveWarehouse} loading={submittingDelivery} disabled={submittingDelivery} style={styles.actionBtn}>{t('transferDetail.submitThisReceipt')}</Button> : null}</View> : null}
              </>}
            </Card.Content>
          </Card>
        )}

        <View style={{ height: 30 }} />
      </ScrollView>
      <AppDialogHost />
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
  amountText: { fontWeight: '700', color: '#409eff' },
  stepsRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 8 },
  stepItem: { alignItems: 'center', flex: 1 },
  stepDot: { width: 12, height: 12, borderRadius: 6, backgroundColor: '#ddd', marginBottom: 4 },
  stepLabel: { fontSize: 10, color: '#999' },
  stepLine: { position: 'absolute', top: 5, right: -20, width: 40, height: 2, backgroundColor: '#ddd' },
  actionBar: { flexDirection: 'row', gap: 10, padding: 12 },
  actionBtn: { flex: 1, minHeight: 44 },
  contextText: { fontSize: 15, marginBottom: 10 },
  deliveryRow: { paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: '#E5E7EB' },
  deliveryName: { fontSize: 16, fontWeight: '700', marginBottom: 4 },
  receiptInput: { marginTop: 8, minHeight: 44, fontSize: 24 },
  unknownText: { fontSize: 16, color: '#b45309', marginBottom: 8 },
});
