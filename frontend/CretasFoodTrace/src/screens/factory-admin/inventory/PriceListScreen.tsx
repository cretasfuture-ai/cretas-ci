import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  View,
  StyleSheet,
  FlatList,
  RefreshControl,
  ScrollView,
} from 'react-native';
import {
  Text,
  Appbar,
  Card,
  Chip,
  ActivityIndicator,
  DataTable,
  Divider,
  Badge,
} from 'react-native-paper';
import { useNavigation } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';
import { FAManagementStackParamList } from '../../../types/navigation';
import { purchaseApiClient, PriceList, PriceType } from '../../../services/api/purchaseApiClient';
import { formatNumberWithCommas } from '../../../utils/formatters';
import { useAuthStore } from '../../../store/authStore';
import { getMobileFinancialScope, type MobileFinancialScope } from '../../../utils/mobileFinancialAccess';
import { appAlert } from '../../../components/ui';

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;

const PRICE_TYPE_COLORS: Record<PriceType, string> = {
  PURCHASE_PRICE: '#409eff',
  SELLING_PRICE: '#67c23a',
  TRANSFER_PRICE: '#e6a23c',
};

function getPriceTypeInfo(
  priceType: PriceType,
  t: (key: string, opts?: Record<string, unknown>) => string,
): { label: string; color: string } {
  return {
    label: t(`priceList.types.${priceType}`),
    color: PRICE_TYPE_COLORS[priceType] ?? '#909399',
  };
}

function getPriceListStatus(
  pl: PriceList,
  t: (key: string, opts?: Record<string, unknown>) => string,
): { label: string; color: string } {
  if (!pl.isActive) {
    return { label: t('priceList.status.inactive'), color: '#909399' };
  }
  const now = new Date();
  const from = new Date(pl.effectiveFrom);
  const to = pl.effectiveTo ? new Date(pl.effectiveTo) : null;

  if (now < from) {
    return { label: t('priceList.status.pending'), color: '#e6a23c' };
  }
  if (to !== null && now > to) {
    return { label: t('priceList.status.expired'), color: '#f56c6c' };
  }
  return { label: t('priceList.status.active'), color: '#67c23a' };
}

function formatPrice(val: number | null | undefined): string {
  if (val == null) return '-';
  return `¥${formatNumberWithCommas(val)}`;
}

// ==================== Detail Modal ====================

interface DetailViewProps {
  priceList: PriceList;
  onClose: () => void;
}

function PriceListDetailView({ priceList, onClose }: DetailViewProps) {
  const { t } = useTranslation('management');
  const status = getPriceListStatus(priceList, t);
  const typeInfo = getPriceTypeInfo(priceList.priceType, t);

  return (
    <View style={styles.detailContainer}>
      <Appbar.Header>
        <Appbar.BackAction onPress={onClose} />
        <Appbar.Content title={t('priceList.detailTitle')} />
      </Appbar.Header>

      <ScrollView style={styles.detailScroll}>
        {/* 基本信息 */}
        <Card style={styles.card}>
          <Card.Content>
            <View style={styles.detailHeader}>
              <Text variant="titleMedium" style={[styles.bold, styles.detailTitle]}>{priceList.name}</Text>
              <Chip
                style={[styles.statusChip, { backgroundColor: status.color + '20' }]}
                textStyle={[styles.statusChipText, { color: status.color, fontSize: 12 }]}
              >
                {status.label}
              </Chip>
            </View>
            <Divider style={styles.divider} />
            <InfoRow label={t('priceList.priceType')} value={typeInfo.label} />
            <InfoRow label={t('priceList.effectiveFrom')} value={priceList.effectiveFrom} />
            <InfoRow
              label={t('priceList.effectiveTo')}
              value={priceList.effectiveTo ?? t('priceList.permanent')}
            />
            {priceList.remark ? (
              <InfoRow label={t('priceList.remark')} value={priceList.remark} />
            ) : null}
          </Card.Content>
        </Card>

        {/* 价格明细 */}
        <Card style={styles.card}>
          <Card.Title
            title={t('priceList.detailCount', { count: priceList.items.length })}
            titleVariant="titleSmall"
          />
          <Card.Content>
            {priceList.items.length === 0 ? (
              <Text style={styles.empty}>{t('priceList.emptyItems')}</Text>
            ) : (
              <DataTable>
                <DataTable.Header>
                  <DataTable.Title style={styles.colName}>{t('priceList.colName')}</DataTable.Title>
                  <DataTable.Title numeric>{t('priceList.colStd')}</DataTable.Title>
                  <DataTable.Title numeric>{t('priceList.colMin')}</DataTable.Title>
                  <DataTable.Title numeric>{t('priceList.colMax')}</DataTable.Title>
                </DataTable.Header>
                {priceList.items.map((item) => (
                  <DataTable.Row key={item.id}>
                    <DataTable.Cell style={styles.colName}>
                      <Text style={styles.itemName}>
                        {item.itemName ?? '-'}{item.unit ? ` (${item.unit})` : ''}
                      </Text>
                    </DataTable.Cell>
                    <DataTable.Cell numeric>
                      <Text style={styles.stdPrice}>{formatPrice(item.standardPrice)}</Text>
                    </DataTable.Cell>
                    <DataTable.Cell numeric>{formatPrice(item.minPrice)}</DataTable.Cell>
                    <DataTable.Cell numeric>{formatPrice(item.maxPrice)}</DataTable.Cell>
                  </DataTable.Row>
                ))}
              </DataTable>
            )}
          </Card.Content>
        </Card>

        <View style={{ height: 30 }} />
      </ScrollView>
    </View>
  );
}

// ==================== List Item Card ====================

interface ListCardProps {
  item: PriceList;
  isEffective: boolean;
  onPress: (pl: PriceList) => void;
}

function PriceListCard({ item, isEffective, onPress }: ListCardProps) {
  const { t } = useTranslation('management');
  const status = getPriceListStatus(item, t);
  const typeInfo = getPriceTypeInfo(item.priceType, t);

  return (
    <Card style={styles.card} onPress={() => onPress(item)}>
      <Card.Content>
        <View style={styles.cardHeader}>
          <View style={styles.cardTitleRow}>
            <Text variant="titleSmall" style={styles.bold}>{item.name}</Text>
            {isEffective && (
              <Badge style={styles.effectiveBadge} size={8} />
            )}
          </View>
          <Chip
            style={[styles.statusChip, { backgroundColor: status.color + '20' }]}
            textStyle={[styles.statusChipText, { color: status.color, fontSize: 11 }]}
          >
            {status.label}
          </Chip>
        </View>

        <View style={styles.cardRow}>
          <Text style={styles.label}>{t('priceList.type')}</Text>
          <Text style={[styles.value, { color: typeInfo.color, fontWeight: '500' }]}>
            {typeInfo.label}
          </Text>
        </View>
        <View style={styles.cardRow}>
          <Text style={styles.label}>{t('priceList.effectiveFrom')}</Text>
          <Text style={styles.value}>{item.effectiveFrom}</Text>
        </View>
        <View style={styles.cardRow}>
          <Text style={styles.label}>{t('priceList.effectiveTo')}</Text>
          <Text style={styles.value}>
            {item.effectiveTo ?? t('priceList.permanent')}
          </Text>
        </View>
        <View style={styles.cardRow}>
          <Text style={styles.label}>{t('priceList.itemCount')}</Text>
          <Text style={styles.value}>
            {t('priceList.itemCountValue', { count: item.items.length })}
          </Text>
        </View>
      </Card.Content>
    </Card>
  );
}

// ==================== Main Screen ====================

export default function PriceListScreen() {
  const { t } = useTranslation('management');
  const user = useAuthStore(state => state.user);
  const navigation = useNavigation<Nav>();
  const scope = getMobileFinancialScope(user, 'price');
  if (!scope) return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('priceList.title')} />
      </Appbar.Header>
      <Text style={styles.empty}>{t('priceList.unauthorized')}</Text>
    </View>
  );
  return <AuthorizedPriceListScreen key={scope.key} scope={scope} />;
}

function AuthorizedPriceListScreen({ scope }: { scope: MobileFinancialScope }) {
  const { t } = useTranslation('management');
  const navigation = useNavigation<Nav>();
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const isCurrent = useCallback(() => mounted.current
    && getMobileFinancialScope(useAuthStore.getState().user, 'price')?.key === scope.key, [scope.key]);

  const [priceLists, setPriceLists] = useState<PriceList[]>([]);
  const [effectiveIds, setEffectiveIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [selectedPriceList, setSelectedPriceList] = useState<PriceList | null>(null);

  const loadData = useCallback(async () => {
    if (!isCurrent()) return;
    try {
      const [listRes, effectiveRes] = await Promise.all([
        purchaseApiClient.getPriceLists({ page: 1, size: 50 }, scope.factoryId),
        purchaseApiClient.getEffectivePriceLists(scope.factoryId),
      ]);
      if (!isCurrent()) return;
      if (!listRes.success || !effectiveRes.success) throw new Error('Price list read failed');

      if (listRes.success && listRes.data) {
        setPriceLists(listRes.data.content ?? []);
      }
      if (effectiveRes.success && Array.isArray(effectiveRes.data)) {
        setEffectiveIds(new Set(effectiveRes.data.map((pl) => pl.id)));
      }
    } catch {
      if (isCurrent()) {
        void appAlert(
          t('priceList.errorTitle'),
          t('priceList.loadError'),
        );
      }
    } finally {
      if (isCurrent()) { setLoading(false); setRefreshing(false); }
    }
  }, [isCurrent, scope.factoryId, t]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const onRefresh = () => {
    setRefreshing(true);
    loadData();
  };

  // If a price list is selected, show the detail view inline
  if (selectedPriceList !== null) {
    return (
      <PriceListDetailView
        priceList={selectedPriceList}
        onClose={() => setSelectedPriceList(null)}
      />
    );
  }

  const effectiveCount = effectiveIds.size;

  return (
    <View style={styles.container}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('priceList.title')} />
        <Appbar.Action icon="refresh" onPress={onRefresh} />
      </Appbar.Header>

      {/* Current effective banner */}
      {effectiveCount > 0 && (
        <View style={styles.effectiveBanner}>
          <Text style={styles.effectiveBannerText}>
            {t('priceList.effectiveBanner', { count: effectiveCount })}
          </Text>
        </View>
      )}

      {loading ? (
        <ActivityIndicator style={styles.loader} size="large" />
      ) : (
        <FlatList
          data={priceLists}
          keyExtractor={(item) => item.id}
          renderItem={({ item }) => (
            <PriceListCard
              item={item}
              isEffective={effectiveIds.has(item.id)}
              onPress={priceList => { if (isCurrent()) setSelectedPriceList(priceList); }}
            />
          )}
          contentContainerStyle={styles.list}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
          ListEmptyComponent={<Text style={styles.empty}>{t('priceList.empty')}</Text>}
        />
      )}
    </View>
  );
}

// ==================== Shared Sub-components ====================

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.infoRow}>
      <Text style={styles.label}>{label}</Text>
      <Text style={styles.value}>{value}</Text>
    </View>
  );
}

// ==================== Styles ====================

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  loader: { flex: 1, justifyContent: 'center' },
  list: { padding: 12, paddingBottom: 80 },
  empty: { textAlign: 'center', marginTop: 60, color: '#999' },

  // Banner
  effectiveBanner: {
    backgroundColor: '#67c23a',
    paddingVertical: 6,
    paddingHorizontal: 16,
    flexDirection: 'row',
    alignItems: 'center',
  },
  effectiveBannerText: {
    color: '#fff',
    fontSize: 13,
    fontWeight: '600',
  },
  effectiveBadge: {
    backgroundColor: '#67c23a',
    marginLeft: 4,
    alignSelf: 'center',
  },

  // Cards
  card: { marginBottom: 10, borderRadius: 10 },
  cardHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  cardTitleRow: { flexDirection: 'row', alignItems: 'center', flex: 1, marginRight: 8 },
  statusChip: { minHeight: 28, alignSelf: 'center', flexShrink: 0 },
  statusChipText: { lineHeight: 16, marginVertical: 4 },
  cardRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 3 },
  bold: { fontWeight: '700' },
  detailTitle: { flex: 1, marginRight: 8 },
  label: { color: '#909399', fontSize: 13 },
  value: { fontSize: 13, color: '#333' },

  // Detail view
  detailContainer: { flex: 1, backgroundColor: '#f5f5f5' },
  detailScroll: { flex: 1 },
  detailHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 4,
  },
  divider: { marginVertical: 10 },
  infoRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 4 },

  // DataTable
  colName: { flex: 2 },
  itemName: { fontSize: 12, color: '#333' },
  stdPrice: { fontWeight: '600', color: '#e6a23c', fontSize: 13 },
});
