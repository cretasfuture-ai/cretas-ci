/**
 * SP6 采购异常决策屏 (Tier1 #36 — 异常决策屏)
 *
 * 采购员查看超收/少收异常单，做 ACCEPT_OVER/RETURN_OVER/ACCEPT_SHORT/REQUEST_RESUPPLY 决策。
 * 后端：PurchaseExceptionController GET /purchase-exceptions  POST /{id}/decide
 *
 * 角色：procurement_manager / factory_super_admin
 * 注册在：ProcurementManagerNavigator（PurchaseStack）
 *          FAManagementStackNavigator
 *
 * 防呆：
 *  Rule 2: 弹窗显示 采购单号/供应商/物料/异常类型/数量差（上下文，防错点）
 *  Rule 3: 决策原因 dropdown（4 标准决策选项，不让自由填）
 *  Rule 5: PENDING 列表为空时显示"暂无异常"next action 提示
 */

import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  FlatList,
  RefreshControl,
  StyleSheet,
  View,
} from 'react-native';
import {
  ActivityIndicator,
  Appbar,
  Button,
  Card,
  Chip,
  Divider,
  RadioButton,
  Text,
} from 'react-native-paper';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useNavigation } from '@react-navigation/native';
import { useTranslation } from 'react-i18next';

import { apiClient } from '../../../services/api/apiClient';
import { getFactoryId, FactoryIdStrategy } from '../../../utils/factoryIdHelper';
import { handleError } from '../../../utils/errorHandler';

// ─── Types ─────────────────────────────────────────────────────────────────

type ExceptionDecision =
  | 'ACCEPT_OVER'
  | 'RETURN_OVER'
  | 'ACCEPT_SHORT'
  | 'REQUEST_RESUPPLY';

type ExceptionStatus = 'PENDING' | 'RESOLVED';
// 权威来源是后端枚举 ReceiveExceptionType —— 只有这两个值。
// 这里原本写的是 OVER_DELIVERY / SHORT_DELIVERY / QUALITY_ISSUE / WRONG_ITEM,
// 后端一个都不发; TypeScript 不会报, 因为接口是我们自己声明的。
type ExceptionType = 'OVER_RECEIVE' | 'UNDER_RECEIVE';

interface PurchaseException {
  id: string;
  exceptionNumber: string;
  purchaseOrderId: string;
  purchaseOrderNumber?: string;
  supplierId: string;
  supplierName?: string;
  materialName?: string;
  exceptionType: ExceptionType;
  orderedQuantity?: number | null;
  receivedQuantity?: number | null;
  varianceQuantity?: number | null;
  unit?: string | null;
  status: ExceptionStatus;
  decisionNote?: string | null;
  decision?: string | null;
  createdAt?: string | null;
  resolvedAt?: string | null;
  resolvedBy?: number | null;
}

interface ApiResponse<T> {
  success: boolean;
  data: T;
  message: string;
}

// ─── Decision Options (Rule 3 防呆 — dropdown) ─────────────────────────────

const OVER_DECISIONS: { value: ExceptionDecision; labelKey: string; descKey: string }[] = [
  { value: 'ACCEPT_OVER', labelKey: 'purchaseExceptionList.decisions.ACCEPT_OVER.label', descKey: 'purchaseExceptionList.decisions.ACCEPT_OVER.desc' },
  { value: 'RETURN_OVER', labelKey: 'purchaseExceptionList.decisions.RETURN_OVER.label', descKey: 'purchaseExceptionList.decisions.RETURN_OVER.desc' },
];

const SHORT_DECISIONS: { value: ExceptionDecision; labelKey: string; descKey: string }[] = [
  { value: 'ACCEPT_SHORT', labelKey: 'purchaseExceptionList.decisions.ACCEPT_SHORT.label', descKey: 'purchaseExceptionList.decisions.ACCEPT_SHORT.desc' },
  { value: 'REQUEST_RESUPPLY', labelKey: 'purchaseExceptionList.decisions.REQUEST_RESUPPLY.label', descKey: 'purchaseExceptionList.decisions.REQUEST_RESUPPLY.desc' },
];

// ─── Helpers ────────────────────────────────────────────────────────────────

const EXCEPTION_TYPE_LABEL_KEYS: Record<ExceptionType, string> = {
  OVER_RECEIVE: 'purchaseExceptionList.types.OVER_RECEIVE',
  UNDER_RECEIVE: 'purchaseExceptionList.types.UNDER_RECEIVE',
};

const EXCEPTION_TYPE_COLOR: Record<ExceptionType, string> = {
  OVER_RECEIVE: '#E65100',
  UNDER_RECEIVE: '#F57F17',
};

/**
 * 未知类型的兜底色。
 *
 * ⛔ 必须是 6 位。下面拼透明度用的是 `typeColor + '22'`,
 * 三位色 '#666' 拼出来是 '#66622' —— 5 位, RN 直接抛
 * `Unable to parse color from string`, 整个 App 白屏。
 * 2026-08-28 实测: 线上 31 行采购异常全部走这条兜底 (后端发的是
 * UNDER_RECEIVE/OVER_RECEIVE, 而当时表里写的是 SHORT_DELIVERY/OVER_DELIVERY),
 * 所以这一屏对采购主管是 100% 打不开。
 */
const EXCEPTION_TYPE_COLOR_FALLBACK = '#666666';

function formatDate(s: string | null | undefined): string {
  if (!s) return '—';
  return s.slice(0, 10);
}

// ─── Component ──────────────────────────────────────────────────────────────

export default function PurchaseExceptionListScreen() {
  const { t } = useTranslation('management');
  const navigation = useNavigation();
  const factoryId = getFactoryId(undefined, FactoryIdStrategy.REQUIRED);

  const [exceptions, setExceptions] = useState<PurchaseException[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [filterStatus, setFilterStatus] = useState<ExceptionStatus | ''>('PENDING');

  // Decision dialog state
  const [decideTarget, setDecideTarget] = useState<PurchaseException | null>(null);
  const [decision, setDecision] = useState<ExceptionDecision | ''>('');
  const [deciding, setDeciding] = useState(false);

  const fetchData = useCallback(async () => {
    try {
      const params = filterStatus ? `?status=${filterStatus}` : '';
      const res = await apiClient.get<ApiResponse<PurchaseException[]>>(
        `/api/mobile/${factoryId}/purchase-exceptions${params}`,
      );
      if (res.success) {
        setExceptions(res.data ?? []);
      } else {
        Alert.alert(t('purchaseExceptionList.loadFailedTitle'), res.message || t('purchaseExceptionList.retry'));
      }
    } catch (err) {
      handleError(err, { title: t('purchaseExceptionList.loadFailedTitleFull') });
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [factoryId, filterStatus, t]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const onRefresh = useCallback(() => {
    setRefreshing(true);
    fetchData();
  }, [fetchData]);

  // ─── Open Decision Dialog ─────────────────────────────────────────────────

  function openDecisionDialog(ex: PurchaseException) {
    // Pre-select sensible default
    const isOver = ex.exceptionType === 'OVER_RECEIVE';
    const defaultDecision: ExceptionDecision = isOver ? 'ACCEPT_OVER' : 'ACCEPT_SHORT';
    setDecision(defaultDecision);
    setDecideTarget(ex);
  }

  function closeDecisionDialog() {
    setDecideTarget(null);
    setDecision('');
  }

  async function doDecide() {
    if (!decideTarget || !decision) return;
    setDeciding(true);
    try {
      const res = await apiClient.post<ApiResponse<PurchaseException>>(
        `/api/mobile/${factoryId}/purchase-exceptions/${decideTarget.id}/decide`,
        { decision },
      );
      if (res.success) {
        Alert.alert(t('purchaseExceptionList.successTitle'), t('purchaseExceptionList.decideSuccess'));
        closeDecisionDialog();
        fetchData();
      } else {
        Alert.alert(t('purchaseExceptionList.actionFailedTitle'), res.message || t('purchaseExceptionList.retry'));
      }
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message;
      Alert.alert(t('purchaseExceptionList.decideFailedTitle'), msg || t('purchaseExceptionList.decideFailedFallback'));
    } finally {
      setDeciding(false);
    }
  }

  // ─── Decision Dialog ──────────────────────────────────────────────────────

  function renderDecisionDialog() {
    if (!decideTarget) return null;
    const isOver = decideTarget.exceptionType === 'OVER_RECEIVE';
    const options = isOver ? OVER_DECISIONS : SHORT_DECISIONS;
    const targetTypeLabel = EXCEPTION_TYPE_LABEL_KEYS[decideTarget.exceptionType]
      ? t(EXCEPTION_TYPE_LABEL_KEYS[decideTarget.exceptionType])
      : decideTarget.exceptionType;

    return (
      <View style={styles.dialogOverlay}>
        <View style={styles.dialogBox}>
          {/* Title (Rule 2: 上下文) */}
          <Text variant="titleMedium" style={styles.dialogTitle}>
            {t('purchaseExceptionList.dialogTitle', { exceptionNumber: decideTarget.exceptionNumber })}
          </Text>

          {/* Context info */}
          <View style={styles.contextBlock}>
            <Text variant="bodySmall" style={styles.contextRow}>
              {t('purchaseExceptionList.materialLabel', { name: decideTarget.materialName || '—' })}
            </Text>
            <Text variant="bodySmall" style={styles.contextRow}>
              {t('purchaseExceptionList.poLabel', {
                value: decideTarget.purchaseOrderNumber || t('purchaseExceptionList.poUnlinked'),
              })}
            </Text>
            <Text variant="bodySmall" style={styles.contextRow}>
              {t('purchaseExceptionList.exceptionLabel', { type: targetTypeLabel })}
              {decideTarget.varianceQuantity != null
                ? t('purchaseExceptionList.varianceInline', {
                    value: `${decideTarget.varianceQuantity}${decideTarget.unit ?? ''}`,
                  })
                : ''}
            </Text>
          </View>

          <Divider style={styles.divider} />

          {/* Decision options (Rule 3: 约束选择) */}
          <Text variant="labelLarge" style={styles.optionLabel}>{t('purchaseExceptionList.chooseOption')}</Text>
          <RadioButton.Group
            onValueChange={(v) => setDecision(v as ExceptionDecision)}
            value={decision}
          >
            {options.map((opt) => (
              <View key={opt.value} style={styles.radioRow}>
                <RadioButton value={opt.value} />
                <View style={styles.radioText}>
                  <Text variant="bodyMedium">{t(opt.labelKey)}</Text>
                  <Text variant="bodySmall" style={styles.radioDesc}>{t(opt.descKey)}</Text>
                </View>
              </View>
            ))}
          </RadioButton.Group>

          {/* Actions */}
          <View style={styles.dialogActions}>
            <Button
              mode="outlined"
              onPress={closeDecisionDialog}
              disabled={deciding}
              style={styles.dialogBtn}
              testID="purchase-exception-decision-cancel"
            >
              {t('purchaseExceptionList.cancel')}
            </Button>
            <Button
              mode="contained"
              onPress={doDecide}
              loading={deciding}
              disabled={!decision || deciding}
              style={[styles.dialogBtn, { backgroundColor: '#1B65A8' }]}
              testID="purchase-exception-decision-confirm"
            >
              {t('purchaseExceptionList.confirmDecision')}
            </Button>
          </View>
        </View>
      </View>
    );
  }

  // ─── Render Item ──────────────────────────────────────────────────────────

  function renderItem({ item }: { item: PurchaseException }) {
    const typeColor = EXCEPTION_TYPE_COLOR[item.exceptionType] ?? EXCEPTION_TYPE_COLOR_FALLBACK;
    const typeLabel = EXCEPTION_TYPE_LABEL_KEYS[item.exceptionType]
      ? t(EXCEPTION_TYPE_LABEL_KEYS[item.exceptionType])
      : item.exceptionType;
    const isPending = item.status === 'PENDING';
    return (
      <Card style={styles.card} elevation={1}>
        <Card.Content>
          <View style={styles.cardHeader}>
            <Text variant="labelMedium" style={styles.exceptionNumber}>
              {item.exceptionNumber}
            </Text>
            <Chip
              compact
              style={[styles.typeChip, { backgroundColor: typeColor + '22' }]}
              textStyle={{ color: typeColor, fontSize: 11 }}
            >
              {String(typeLabel)}
            </Chip>
          </View>

          <Text variant="titleSmall" style={styles.materialName}>
            {item.materialName || '—'}
          </Text>

          {/*
            ⛔ 不要 `|| item.purchaseOrderId` —— 那是个 UUID，屏上显示成
            「采购单: 39603589-739e-4094-ac50-ab745e977077」，而同一个 App 的采购单列表
            用的是可读的 PO-20260828-0001。UUID 对使用者不是信息，是噪声，
            而且会让人以为「这就是单号」。后端已在读时补 purchaseOrderNumber（2026-08-28）；
            万一仍然拿不到，就明说拿不到。
          */}
          <Text variant="bodySmall" style={styles.subInfo}>
            {t('purchaseExceptionList.poLabel', {
              value: item.purchaseOrderNumber || t('purchaseExceptionList.poUnlinked'),
            })}
          </Text>
          {/* 原来 supplierName 为空时整行不渲染 —— 屏上分不清「没有供应商」和「没查到」。 */}
          <Text variant="bodySmall" style={styles.subInfo}>
            {t('purchaseExceptionList.supplierLabel', { name: item.supplierName || '—' })}
          </Text>

          {item.varianceQuantity != null && (
            <Text variant="bodySmall" style={[styles.subInfo, { color: typeColor }]}>
              {t('purchaseExceptionList.varianceLabel', {
                sign: item.varianceQuantity > 0 ? '+' : '',
                value: `${item.varianceQuantity}${item.unit ?? ''}`,
              })}
              {item.orderedQuantity != null
                ? t('purchaseExceptionList.varianceDetail', {
                    ordered: `${item.orderedQuantity}${item.unit ?? ''}`,
                    received: `${item.receivedQuantity ?? '—'}${item.unit ?? ''}`,
                  })
                : ''}
            </Text>
          )}

          <View style={styles.cardFooter}>
            <Text variant="bodySmall" style={styles.dateText}>
              {t('purchaseExceptionList.createdAt', { date: formatDate(item.createdAt) })}
            </Text>
            {isPending ? (
              <Button
                mode="contained"
                compact
                onPress={() => openDecisionDialog(item)}
                style={styles.decideButton}
                labelStyle={styles.decideButtonLabel}
                testID={`purchase-exception-open-decision-${item.id}`}
              >
                {t('purchaseExceptionList.handleButton')}
              </Button>
            ) : (
              <Chip compact style={styles.resolvedChip} textStyle={styles.resolvedText}>
                {String(t('purchaseExceptionList.resolvedLabel', { decision: item.decision || '—' }))}
              </Chip>
            )}
          </View>
        </Card.Content>
      </Card>
    );
  }

  // ─── Main Render ──────────────────────────────────────────────────────────

  if (loading) {
    return (
      <SafeAreaView style={styles.container} edges={['top']}>
        <Appbar.Header>
          <Appbar.BackAction onPress={() => navigation.goBack()} />
          <Appbar.Content title={t('purchaseExceptionList.title')} />
        </Appbar.Header>
        <View style={styles.center}>
          <ActivityIndicator size="large" />
          <Text style={styles.loadingText}>{t('purchaseExceptionList.loading')}</Text>
        </View>
      </SafeAreaView>
    );
  }

  const pendingCount = exceptions.filter((e) => e.status === 'PENDING').length;

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content
          title={t('purchaseExceptionList.title')}
          subtitle={
            pendingCount > 0
              ? t('purchaseExceptionList.subtitlePending', { count: pendingCount })
              : t('purchaseExceptionList.subtitleAllResolved')
          }
        />
        <Appbar.Action icon="refresh" onPress={onRefresh} />
      </Appbar.Header>

      {/* Status filter */}
      <View style={styles.filterRow}>
        {(['PENDING', 'RESOLVED', ''] as const).map((s) => (
          <Chip
            key={s || 'ALL'}
            selected={filterStatus === s}
            onPress={() => setFilterStatus(s)}
            style={styles.filterChip}
            compact
          >
            {String(
              s === 'PENDING'
                ? t('purchaseExceptionList.filterPending')
                : s === 'RESOLVED'
                  ? t('purchaseExceptionList.filterResolved')
                  : t('purchaseExceptionList.filterAll'),
            )}
          </Chip>
        ))}
      </View>

      <FlatList
        data={exceptions}
        keyExtractor={(it) => it.id}
        renderItem={renderItem}
        contentContainerStyle={
          exceptions.length === 0 ? styles.emptyContainer : styles.listContent
        }
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} />
        }
        ListEmptyComponent={
          <View style={styles.emptyCenter}>
            <Text variant="bodyLarge" style={styles.emptyTitle}>{t('purchaseExceptionList.emptyTitle')}</Text>
            <Text variant="bodySmall" style={styles.emptySubtitle}>
              {t('purchaseExceptionList.emptySubtitle')}
            </Text>
          </View>
        }
      />

      {/* Decision dialog overlay */}
      {decideTarget && renderDecisionDialog()}
    </SafeAreaView>
  );
}

// ─── Styles ──────────────────────────────────────────────────────────────────

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#F4F6F9' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  loadingText: { marginTop: 8, color: '#666' },
  listContent: { padding: 12, paddingBottom: 24 },
  emptyContainer: { flexGrow: 1, padding: 24 },
  emptyCenter: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: 60 },
  emptyTitle: { color: '#666', marginBottom: 8 },
  emptySubtitle: { color: '#999', textAlign: 'center' },

  filterRow: {
    flexDirection: 'row',
    paddingHorizontal: 12,
    paddingVertical: 8,
    gap: 8,
    backgroundColor: '#fff',
    borderBottomWidth: 1,
    borderBottomColor: '#eee',
  },
  filterChip: { marginRight: 4 },

  card: { marginBottom: 10, borderRadius: 10 },
  cardHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 4,
  },
  exceptionNumber: { color: '#888', fontFamily: 'monospace' },
  typeChip: { height: 22 },
  materialName: { fontWeight: '600', color: '#333', marginBottom: 2 },
  subInfo: { color: '#666', marginBottom: 1 },
  divider: { marginVertical: 8 },
  cardFooter: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 8,
  },
  dateText: { color: '#999' },
  // ⚠️ 原来是危险红 #C62828。这个按钮只是打开一个决策弹窗（分诊），
  // 本身不做任何不可逆的事 —— 用危险色会把「需要你看一眼」渲染成「危险操作」，
  // 与第一轮 V45「收货用红色危险按钮」同一个颜色与风险倒置。
  decideButton: { backgroundColor: '#1976D2', borderRadius: 6 },
  decideButtonLabel: { fontSize: 12 },
  resolvedChip: { backgroundColor: '#E8F5E9' },
  resolvedText: { color: '#2E7D32', fontSize: 11 },

  // Dialog overlay
  dialogOverlay: {
    position: 'absolute',
    top: 0, left: 0, right: 0, bottom: 0,
    backgroundColor: 'rgba(0,0,0,0.5)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
    zIndex: 100,
  },
  dialogBox: {
    width: '100%',
    maxWidth: 400,
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 20,
    elevation: 8,
  },
  dialogTitle: { fontWeight: '700', marginBottom: 12, color: '#1B65A8' },
  contextBlock: {
    backgroundColor: '#F4F6F9',
    borderRadius: 8,
    padding: 10,
    marginBottom: 8,
  },
  contextRow: { color: '#444', marginBottom: 2 },
  optionLabel: { marginBottom: 8, color: '#333' },
  radioRow: { flexDirection: 'row', alignItems: 'flex-start', marginBottom: 8 },
  radioText: { flex: 1, paddingTop: 6 },
  radioDesc: { color: '#888', marginTop: 2 },
  dialogActions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8, marginTop: 12 },
  dialogBtn: { minWidth: 80 },
});
