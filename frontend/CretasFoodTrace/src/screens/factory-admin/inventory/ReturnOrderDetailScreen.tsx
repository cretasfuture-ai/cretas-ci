import React, { useState, useEffect } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Appbar, Card, Chip, Button, ActivityIndicator, DataTable, Divider } from 'react-native-paper';
import { useNavigation, useRoute, RouteProp } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { FAManagementStackParamList } from '../../../types/navigation';
import { returnOrderApiClient, ReturnOrder } from '../../../services/api/returnOrderApiClient';
import { formatNumberWithCommas } from '../../../utils/formatters';
import { useAuthStore } from '../../../store/authStore';

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;

const STATUS_MAP: Record<string, { labelKey: string; color: string }> = {
  DRAFT: { labelKey: 'returnOrderDetail.status.DRAFT', color: '#909399' },
  SUBMITTED: { labelKey: 'returnOrderDetail.status.SUBMITTED', color: '#e6a23c' },
  APPROVED: { labelKey: 'returnOrderDetail.status.APPROVED', color: '#409eff' },
  // 六扇门 Tier0 #16: 退货财审门 APPROVED → FINANCE_APPROVED → COMPLETED.
  FINANCE_APPROVED: { labelKey: 'returnOrderDetail.status.FINANCE_APPROVED', color: '#9254de' },
  REJECTED: { labelKey: 'returnOrderDetail.status.REJECTED', color: '#f56c6c' },
  PROCESSING: { labelKey: 'returnOrderDetail.status.PROCESSING', color: '#e6a23c' },
  COMPLETED: { labelKey: 'returnOrderDetail.status.COMPLETED', color: '#67c23a' },
};

// 财务审批角色: 财务主管 + 工厂总监 (department 'all'). 镜像后端 finance:read_write.
const FINANCE_APPROVE_ROLES = new Set(['finance_manager', 'factory_super_admin']);

const TYPE_MAP: Record<string, string> = {
  PURCHASE_RETURN: 'returnOrderDetail.types.PURCHASE_RETURN',
  SALES_RETURN: 'returnOrderDetail.types.SALES_RETURN',
};

export default function ReturnOrderDetailScreen() {
  const { t } = useTranslation('management');
  const navigation = useNavigation<Nav>();
  const route = useRoute<RouteProp<FAManagementStackParamList, 'ReturnOrderDetail'>>();
  const { returnId } = route.params;

  const [order, setOrder] = useState<ReturnOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const userRole = useAuthStore((s) => s.getUserRole());
  const canFinanceApprove = userRole ? FINANCE_APPROVE_ROLES.has(userRole) : false;

  useEffect(() => { loadOrder(); }, [returnId]);

  const loadOrder = async () => {
    try {
      setLoading(true);
      const res = await returnOrderApiClient.getReturnOrder(returnId);
      if (res.success) setOrder(res.data);
    } catch { Alert.alert(t('returnOrderDetail.errorTitle'), t('returnOrderDetail.loadError')); }
    finally { setLoading(false); }
  };

  const handleAction = async (action: string) => {
    const actionLabels: Record<string, string> = {
      submit: t('returnOrderDetail.actions.submit'),
      approve: t('returnOrderDetail.actions.approve'),
      financeApprove: t('returnOrderDetail.actions.financeApprove'),
      reject: t('returnOrderDetail.actions.reject'),
      complete: t('returnOrderDetail.actions.complete'),
    };
    // 防呆: 确认框带单据上下文 (单号 + 金额), 避免误操作.
    const ctx = order
      ? t('returnOrderDetail.confirmContext', {
          returnNumber: order.returnNumber,
          amount: formatNumberWithCommas(order.totalAmount),
        })
      : '';
    Alert.alert(
      t('returnOrderDetail.confirmTitle'),
      t('returnOrderDetail.confirmAction', { action: actionLabels[action], ctx }),
      [
      { text: t('returnOrderDetail.cancel'), style: 'cancel' },
      { text: t('returnOrderDetail.confirm'), onPress: async () => {
        try {
          let res;
          switch (action) {
            case 'submit': res = await returnOrderApiClient.submitReturnOrder(returnId); break;
            case 'approve': res = await returnOrderApiClient.approveReturnOrder(returnId); break;
            case 'financeApprove': res = await returnOrderApiClient.financeApproveReturnOrder(returnId); break;
            case 'reject': res = await returnOrderApiClient.rejectReturnOrder(returnId); break;
            case 'complete': res = await returnOrderApiClient.completeReturnOrder(returnId); break;
          }
          if (res?.success) { Alert.alert(t('returnOrderDetail.successTitle'), t('returnOrderDetail.actionSuccess')); loadOrder(); }
        } catch (e: unknown) {
          // 透传后端 message (含状态机/防呆 hint), 而非吞掉.
          const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
          Alert.alert(t('returnOrderDetail.actionFailedTitle'), msg || t('returnOrderDetail.actionFailedTitle'));
        }
      }},
    ]);
  };

  if (loading) return (
    <View style={styles.container}>
      <Appbar.Header><Appbar.BackAction onPress={() => navigation.goBack()} /><Appbar.Content title={t('returnOrderDetail.title')} /></Appbar.Header>
      <ActivityIndicator style={styles.loader} size="large" />
    </View>
  );

  if (!order) return (
    <View style={styles.container}>
      <Appbar.Header><Appbar.BackAction onPress={() => navigation.goBack()} /><Appbar.Content title={t('returnOrderDetail.title')} /></Appbar.Header>
      <Text style={styles.empty}>{t('returnOrderDetail.notFound')}</Text>
    </View>
  );

  const statusCfg = STATUS_MAP[order.status];
  const status = statusCfg
    ? { label: t(statusCfg.labelKey), color: statusCfg.color }
    : { label: order.status, color: '#909399' };
  const typeKey = TYPE_MAP[order.returnType];

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('returnOrderDetail.title')} />
        <Appbar.Action icon="refresh" onPress={loadOrder} />
      </Appbar.Header>

      <ScrollView style={styles.scroll}>
        {/* 基本信息 */}
        <Card style={styles.card}>
          <Card.Content>
            <View style={styles.row}>
              <Text variant="titleMedium" style={styles.bold}>{order.returnNumber}</Text>
              <Chip style={{ backgroundColor: status.color + '20' }} textStyle={{ color: status.color, fontSize: 12 }}>{String(status.label)}</Chip>
            </View>
            <Divider style={styles.divider} />
            <InfoRow label={t('returnOrderDetail.returnType')} value={typeKey ? t(typeKey) : order.returnType} />
            <InfoRow label={t('returnOrderDetail.counterparty')} value={order.counterpartyId} />
            <InfoRow label={t('returnOrderDetail.totalAmount')} value={`¥${formatNumberWithCommas(order.totalAmount)}`} valueStyle={styles.amountText} />
            <InfoRow label={t('returnOrderDetail.returnDate')} value={order.returnDate} />
            {order.sourceOrderId ? <InfoRow label={t('returnOrderDetail.sourceOrder')} value={order.sourceOrderId} /> : null}
            {order.reason ? <InfoRow label={t('returnOrderDetail.reason')} value={order.reason} /> : null}
            {order.remark ? <InfoRow label={t('returnOrderDetail.remark')} value={order.remark} /> : null}
          </Card.Content>
        </Card>

        {/* 退货明细 */}
        <Card style={styles.card}>
          <Card.Title title={t('returnOrderDetail.itemsTitle')} titleVariant="titleSmall" />
          <Card.Content>
            <DataTable>
              <DataTable.Header>
                <DataTable.Title>{t('returnOrderDetail.colItemName')}</DataTable.Title>
                <DataTable.Title numeric>{t('returnOrderDetail.colQuantity')}</DataTable.Title>
                <DataTable.Title numeric>{t('returnOrderDetail.colUnitPrice')}</DataTable.Title>
                <DataTable.Title numeric>{t('returnOrderDetail.colAmount')}</DataTable.Title>
              </DataTable.Header>
              {(order.items || []).map((item, idx) => (
                <DataTable.Row key={idx}>
                  <DataTable.Cell>{item.itemName || item.materialTypeId || item.productTypeId || '-'}</DataTable.Cell>
                  <DataTable.Cell numeric>{item.quantity}</DataTable.Cell>
                  <DataTable.Cell numeric>{item.unitPrice != null ? `¥${formatNumberWithCommas(item.unitPrice)}` : '-'}</DataTable.Cell>
                  <DataTable.Cell numeric>{item.lineAmount != null ? `¥${formatNumberWithCommas(item.lineAmount)}` : '-'}</DataTable.Cell>
                </DataTable.Row>
              ))}
            </DataTable>
          </Card.Content>
        </Card>

        {/* 操作按钮 — 状态机 DRAFT→SUBMITTED→APPROVED→FINANCE_APPROVED→COMPLETED */}
        <View style={styles.actionBar}>
          {order.status === 'DRAFT' && (
            <Button mode="contained" onPress={() => handleAction('submit')} style={styles.actionBtn}>{t('returnOrderDetail.actions.submit')}</Button>
          )}
          {order.status === 'SUBMITTED' && (
            <>
              <Button mode="contained" onPress={() => handleAction('approve')} style={styles.actionBtn}>{t('returnOrderDetail.actions.approve')}</Button>
              <Button mode="outlined" textColor="#f56c6c" onPress={() => handleAction('reject')} style={styles.actionBtn}>{t('returnOrderDetail.actions.reject')}</Button>
            </>
          )}
          {/* APPROVED: 退货跟钱有关, 必须先财务审批 (仅财务角色可见). 完成按钮不在此状态显示. */}
          {order.status === 'APPROVED' && (
            canFinanceApprove ? (
              <Button mode="contained" buttonColor="#9254de" onPress={() => handleAction('financeApprove')} style={styles.actionBtn}>{t('returnOrderDetail.actions.financeApprove')}</Button>
            ) : (
              <Text style={styles.gateHint}>{t('returnOrderDetail.awaitingFinance')}</Text>
            )
          )}
          {/* FINANCE_APPROVED: 财务已审, 仓管可完成出货. */}
          {order.status === 'FINANCE_APPROVED' && (
            <Button mode="contained" onPress={() => handleAction('complete')} style={styles.actionBtn}>{t('returnOrderDetail.actions.complete')}</Button>
          )}
        </View>

        <View style={{ height: 30 }} />
      </ScrollView>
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
  actionBar: { flexDirection: 'row', gap: 10, padding: 12 },
  actionBtn: { flex: 1 },
  gateHint: { flex: 1, textAlign: 'center', color: '#909399', fontSize: 13, paddingVertical: 10 },
});
