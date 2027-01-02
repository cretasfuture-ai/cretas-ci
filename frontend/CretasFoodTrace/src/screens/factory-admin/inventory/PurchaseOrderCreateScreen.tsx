import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Modal, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import {
  ActivityIndicator,
  Appbar,
  Button,
  Card,
  Divider,
  Icon,
  IconButton,
  Text,
  TextInput,
  TouchableRipple,
} from 'react-native-paper';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useNavigation } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useTranslation } from 'react-i18next';

import { FAManagementStackParamList } from '../../../types/navigation';
import { purchaseApiClient, CreatePurchaseOrderRequest } from '../../../services/api/purchaseApiClient';
import { todayIso } from '../../../utils/orderDate';
import {
  supplierApiClient,
  Supplier,
  SupplierMaterialRelation,
  SupplierPurchaseSpec,
} from '../../../services/api/supplierApiClient';
import {
  materialTypeApiClient,
  MaterialType,
} from '../../../services/api/materialTypeApiClient';
import {
  materialPackagingApiClient,
  MaterialPackagingHierarchy,
} from '../../../services/api/materialPackagingApiClient';
import {
  DynamicForm,
  DynamicFormRef,
  FormSchema,
  schemaService,
  purchaseOrderSchema,
} from '../../../formily';
import {
  resolvePurchaseSpecState,
  canSubmitPurchaseSpecState,
  buildPurchaseOrderItemPayload,
  type PurchaseSpecState,
} from './purchaseOrderItemPayload';
import { useAuthStore } from '../../../store/authStore';
import { logger } from '../../../utils/logger';
import { formatNumberWithCommas } from '../../../utils/formatters';

const log = logger.createContextLogger('PurchaseOrderCreate');

type Nav = NativeStackNavigationProp<FAManagementStackParamList>;

interface DraftItem {
  key: string; // 仅前端 React key, 提交时丢弃
  materialTypeId: string;
  materialName: string;
  materialUnit: string; // 原料默认单位 (一级)
  quantity: string;
  unit: string; // 实际下单单位 (可能是 1/2/3 级)
  materialPackagingSpecId: string;
  /** 该行所属的供应关系 id —— 取采购包装规格要用它 */
  supplierMaterialId: string;
  /** 供应商采购包装规格 id。与 materialPackagingSpecId 互斥, 见 handleSubmit 的说明。 */
  purchasePackagingSpecId: string;
  unitPrice: string;
  remark?: string;
}

const blankItem = (): DraftItem => ({
  key: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
  materialTypeId: '',
  materialName: '',
  materialUnit: '',
  quantity: '',
  unit: '',
  materialPackagingSpecId: '',
  supplierMaterialId: '',
  purchasePackagingSpecId: '',
  unitPrice: '',
  remark: '',
});

export default function PurchaseOrderCreateScreen() {
  const { t } = useTranslation('management');
  const navigation = useNavigation<Nav>();
  const { user } = useAuthStore();
  const factoryId = user?.factoryId;

  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [materials, setMaterials] = useState<MaterialType[]>([]);
  // 该供应商【可供的原料】—— 物料选择器只列这些。见下方 useEffect 的说明。
  const [supplierRelations, setSupplierRelations] = useState<SupplierMaterialRelation[] | null>(null);
  const [relationsLoading, setRelationsLoading] = useState(false);
  const [packagingByMaterial, setPackagingByMaterial] = useState<Record<string, MaterialPackagingHierarchy | null>>({});
  /**
   * 供应关系 id → 该关系上【启用中】的采购包装规格。
   *
   * ⚠️ 三态, 不是两态。`undefined` = 还没取; `null` = **取失败**; `[]` = 确认没有。
   * `null` 与 `[]` 必须分开: 后端只要该关系有启用规格就强制要求 `purchasePackagingSpecId`,
   * 把「不知道」当成「没有」就会照常放行, 提交时撞 422 ——
   * 而那正是这次要修的缺陷本身(界面提供了走不通的路)。
   */
  const [purchaseSpecsByRelation, setPurchaseSpecsByRelation] =
    useState<Record<string, SupplierPurchaseSpec[] | null>>({});

  // 头部表单 (DynamicForm) — supplier/expectedDate/remark; Canvas 可加自定义字段
  const headerFormRef = useRef<DynamicFormRef>(null);
  const [headerSchema, setHeaderSchema] = useState<FormSchema>(purchaseOrderSchema);
  const [headerSchemaReady, setHeaderSchemaReady] = useState(false);
  const [headerValues, setHeaderValues] = useState<Record<string, any>>({});

  const [items, setItems] = useState<DraftItem[]>([blankItem()]);
  const [openMenuFor, setOpenMenuFor] = useState<{ kind: 'material' | 'unit' | 'purchaseSpec'; key: string } | null>(null);
  const [pickerSearch, setPickerSearch] = useState('');

  const selectedSupplierId = String(headerValues?.supplierId ?? '').trim();

  /**
   * 供应商变了 → 重取「这个供应商可供的原料」, 并把已选但不再可供的行清空。
   *
   * ⚠️ 为什么要这一步 (2026-08-15, Google Sheet 反馈「采购订单新建 409」):
   * 此前本屏加载的是【全厂所有原料】, 选择器只按搜索词过滤, 不看供应关系。
   * 用户选完供应商后能选到跟他没有供应关系的物料, 一路填完提交才被后端拒:
   *   409「该供应商未启用所选物料的供应关系」/「供应商与物料的供应关系不存在」
   * web-admin 那边一直是对的(resolveSupplierMaterialRelations + 提交前校验),
   * 只有 RN 这处漂了 —— 同一条规则两处实现, 漏的那处从任何一侧看都像已经修好了。
   */
  useEffect(() => {
    let cancelled = false;
    if (!selectedSupplierId) {
      setSupplierRelations(null);
      return () => { cancelled = true; };
    }
    setRelationsLoading(true);
    (async () => {
      try {
        const rows = await supplierApiClient.getSupplierMaterials(selectedSupplierId, factoryId);
        if (cancelled) return;
        setSupplierRelations(rows);
        // 换供应商后, 已选的物料可能不再可供 —— 清空那些行的物料, 别把走不通的组合留在表单里
        const supplied = new Set(rows.map((r) => r.materialTypeId));
        setItems((prev) => prev.map((it) => (
          it.materialTypeId && !supplied.has(it.materialTypeId)
            ? { ...it, materialTypeId: '', materialName: '', materialUnit: '', unit: '', materialPackagingSpecId: '' }
            : it
        )));
      } catch (err) {
        if (cancelled) return;
        // 取不到就【不假装可供】—— 留 null, 选择器显示「无法确认可供范围」而不是列出全厂原料
        log.error('加载供应关系失败', err as Error);
        setSupplierRelations(null);
      } finally {
        if (!cancelled) setRelationsLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [selectedSupplierId, factoryId]);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const [supplierList, materialList, mergedSchemaResult] = await Promise.all([
          supplierApiClient.getActiveSuppliers(factoryId),
          materialTypeApiClient.getActiveMaterialTypes(factoryId),
          schemaService.getMergedSchema('PURCHASE_ORDER', purchaseOrderSchema, factoryId),
        ]);
        setSuppliers(supplierList || []);
        setMaterials(materialList?.data || []);

        // 注入 supplier enum 到 schema
        const supplierOptions = (supplierList || []).map((s) => ({
          label: `${s.name} (${s.supplierCode || s.code || ''})`.trim(),
          value: s.id,
        }));
        const properties = { ...mergedSchemaResult.schema.properties };
        if (properties.supplierId) {
          properties.supplierId = { ...properties.supplierId, type: properties.supplierId.type || 'string', enum: supplierOptions };
        }
        setHeaderSchema({ ...mergedSchemaResult.schema, properties });
        setHeaderSchemaReady(true);

        log.info('采购订单创建页 schema + 数据加载', {
          suppliers: supplierList?.length,
          materials: materialList?.data?.length,
          canvasCustom: mergedSchemaResult.isCustomized,
        });
      } catch (err) {
        log.error('加载供应商/原料/schema 失败', err as Error);
        Alert.alert(t('purchaseOrderCreate.alerts.errorTitle'), t('purchaseOrderCreate.alerts.loadFailed'));
      } finally {
        setLoading(false);
      }
    })();
  }, [factoryId, t]);

  const totalAmount = useMemo(() => {
    return items.reduce((sum, it) => {
      const qty = Number(it.quantity);
      const price = Number(it.unitPrice);
      if (!isFinite(qty) || !isFinite(price)) return sum;
      return sum + qty * price;
    }, 0);
  }, [items]);

  // 选定原料后, 获取该原料的包装层级 (用于单位下拉)
  const ensurePackagingLoaded = async (materialId: string): Promise<MaterialPackagingHierarchy | null> => {
    if (packagingByMaterial[materialId] !== undefined) return packagingByMaterial[materialId] || null;
    try {
      const data = await materialPackagingApiClient.getByMaterial(materialId);
      setPackagingByMaterial((prev) => ({ ...prev, [materialId]: data }));
      return data;
    } catch {
      setPackagingByMaterial((prev) => ({ ...prev, [materialId]: null }));
      return null;
    }
  };

  /**
   * 取某条供应关系上启用中的采购包装规格。失败留 `null`(不知道), ⛔ 不要退化成 `[]`(没有)。
   */
  const ensurePurchaseSpecsLoaded = async (relationId: string): Promise<SupplierPurchaseSpec[] | null> => {
    if (purchaseSpecsByRelation[relationId] !== undefined) return purchaseSpecsByRelation[relationId];
    const rows = await supplierApiClient.getSupplierPurchaseSpecs(selectedSupplierId, relationId, factoryId);
    setPurchaseSpecsByRelation((prev) => ({ ...prev, [relationId]: rows }));
    if (rows === null) log.error('加载采购包装规格失败', new Error(`relationId=${relationId}`));
    return rows;
  };

  /** 判定逻辑在 purchaseOrderItemPayload.ts —— 那里是纯函数, 能被真的跑一遍。 */
  const purchaseSpecState = (item: DraftItem): PurchaseSpecState =>
    resolvePurchaseSpecState(item, purchaseSpecsByRelation);

  const specsForItem = (item: DraftItem): SupplierPurchaseSpec[] =>
    (item.supplierMaterialId ? purchaseSpecsByRelation[item.supplierMaterialId] : null) || [];

  const updateItem = (key: string, patch: Partial<DraftItem>) => {
    setItems((prev) => prev.map((it) => (it.key === key ? { ...it, ...patch } : it)));
  };

  const removeItem = (key: string) => {
    setItems((prev) => (prev.length === 1 ? prev : prev.filter((it) => it.key !== key)));
  };

  const addItem = () => {
    setItems((prev) => [...prev, blankItem()]);
  };

  const openPicker = (kind: 'material' | 'unit' | 'purchaseSpec', key: string) => {
    setPickerSearch('');
    setOpenMenuFor({ kind, key });
  };

  const closePicker = () => {
    setOpenMenuFor(null);
    setPickerSearch('');
  };

  /**
   * 选中一条采购包装规格 —— 单位与单价都由规格决定, 前端只搬数。
   *
   * ⛔ 同时清空 `materialPackagingSpecId`: 后端在两个都收到时会比对二者的换算系数,
   * 不一致就抛 409「供应商包装规格与原料包装换算不一致」。web-admin 的口径是
   * 「要么发采购规格, 要么发原料规格, 从不同时发」—— 这里照它做。
   */
  const applyPurchaseSpec = (itemKey: string, spec: SupplierPurchaseSpec) => {
    // 后端要求数量单位与规格的包装单位【逐字相等】, 否则 400。
    const patch: Partial<DraftItem> = {
      purchasePackagingSpecId: spec.id,
      materialPackagingSpecId: '',
      unit: spec.purchasePackageUnit,
    };
    // ⛔ 不做单位换算 —— derivedPrice 已经是后端按本规格折算好的, 前端只搬数。
    const price = spec.quotedPrice ?? spec.derivedPrice;
    if (price !== null && price !== undefined) patch.unitPrice = String(price);
    updateItem(itemKey, patch);
  };

  const selectMaterial = (item: DraftItem, material: MaterialType) => {
    // 抄码品锁单位为 abacaDefaultUnit (默认 kg), 防止用户选成箱级
    const forcedUnit = material.isAbacaPackaging
      ? (material.abacaDefaultUnit || 'kg')
      : (item.unit || material.unit);
    const relation = (supplierRelations || []).find((r) => r.materialTypeId === material.id);
    updateItem(item.key, {
      materialTypeId: material.id,
      materialName: material.name,
      materialUnit: material.unit,
      unit: forcedUnit,
      materialPackagingSpecId: '',
      supplierMaterialId: relation?.id || '',
      purchasePackagingSpecId: '',
    });
    closePicker();

    /*
     * 两条路互斥, 且【供应商采购规格优先】—— 这是后端的口径:
     * 该供应关系有启用中的采购规格时, 请求必须带 purchasePackagingSpecId,
     * 否则 422; 没有时才走原料包装那条。
     * 见 PurchaseServiceImpl.applySupplierPurchaseContract。
     */
    void (async () => {
      const specs = relation ? await ensurePurchaseSpecsLoaded(relation.id) : null;
      if (specs && specs.length > 0) {
        // 只有一条或有默认项时自动选上; 多条无默认则留空, 由用户显式选(下方会拦提交)
        const preferred = specs.find((s) => s.defaultSpec) || (specs.length === 1 ? specs[0] : undefined);
        if (preferred) applyPurchaseSpec(item.key, preferred);
        return;
      }
      // specs === null(取失败) 时也不走原料包装那条 —— 我们不知道要不要选规格,
      // 提交前的校验会拦住并说明原因, 而不是让用户填完才被 422 拒。
      if (specs === null) return;

      const pkg = await ensurePackagingLoaded(material.id);
      if (material.isAbacaPackaging) return;
      const active = (pkg?.packagingSpecs || []).filter((spec) => spec.active !== false);
      const selected = active.find((spec) => spec.defaultSpec) || (active.length === 1 ? active[0] : undefined);
      if (selected) {
        updateItem(item.key, {
          unit: selected.packageUnit,
          materialPackagingSpecId: selected.id,
        });
      }
    })();
  };

  const handleSubmit = async () => {
    // 头部值从 DynamicForm 取
    const header = headerFormRef.current?.getValues() || headerValues;
    const supplierId = header.supplierId;
    if (!supplierId) {
      Alert.alert(t('purchaseOrderCreate.alerts.tipTitle'), t('purchaseOrderCreate.alerts.supplierRequired'));
      return;
    }
    const cleanedItems = items.filter((it) => it.materialTypeId && Number(it.quantity) > 0 && Number(it.unitPrice) >= 0 && it.unit);
    if (cleanedItems.length === 0) {
      Alert.alert(t('purchaseOrderCreate.alerts.tipTitle'), t('purchaseOrderCreate.alerts.itemRequired'));
      return;
    }

    /*
     * 提交前把「后端一定会拒」的行拦在这里, 并说清该做什么。
     *
     * 后端 PurchaseServiceImpl.applySupplierPurchaseContract 的口径:
     * 该供应关系只要有【启用中】的采购包装规格, 请求就必须带 purchasePackagingSpecId,
     * 否则 422「该供应关系已配置采购包装规格，必须选择具体规格」。
     * 此前本屏根本不发这个字段 —— 用户填完整张单才被拒, 而屏上没有任何地方能满足它。
     * (当时全库 0 条规格所以撞不到; 任何人给某个物料点一次「新增规格」就会激活。)
     */
    // ⚠️ 用 items 的下标而不是 cleanedItems 的 —— 后者被过滤过, 序号会与界面上的
    //    「第 N 行」对不上, 那样的提示会把人支到错误的一行去。
    for (const [idx, it] of items.entries()) {
      if (!cleanedItems.includes(it)) continue;
      const state = purchaseSpecState(it);
      // 能不能提交由纯函数说了算; 下面几段只负责把原因说清楚
      if (canSubmitPurchaseSpecState(state)) continue;
      if (state === 'loading') {
        Alert.alert(t('purchaseOrderCreate.alerts.waitTitle'), t('purchaseOrderCreate.alerts.specLoading', { row: idx + 1 }));
        return;
      }
      if (state === 'unknown') {
        Alert.alert(
          t('purchaseOrderCreate.alerts.cannotSubmitTitle'),
          t('purchaseOrderCreate.alerts.specUnknown', { row: idx + 1 }),
        );
        return;
      }
      if (state === 'required') {
        Alert.alert(t('purchaseOrderCreate.alerts.specRequiredTitle'), t('purchaseOrderCreate.alerts.specRequired', { row: idx + 1 }));
        return;
      }
    }

    const payload: CreatePurchaseOrderRequest = {
      supplierId,
      // 后端 @NotNull —— 不送就是 400「下单日期不能为空」。与销售建单口径一致(那边一直在送)。
      orderDate: todayIso(),
      expectedDeliveryDate: header.expectedDeliveryDate || undefined,
      remark: header.remark || undefined,
      // 两个规格字段互斥的口径在 buildPurchaseOrderItemPayload 里, 有单测钉着
      items: cleanedItems.map(buildPurchaseOrderItemPayload),
    };

    try {
      setSubmitting(true);
      await purchaseApiClient.createOrder(payload, factoryId);
      log.info('采购订单创建成功', { supplierId, items: cleanedItems.length });
      Alert.alert(t('purchaseOrderCreate.alerts.successTitle'), t('purchaseOrderCreate.alerts.createSuccess'), [
        { text: t('purchaseOrderCreate.alerts.confirm'), onPress: () => navigation.goBack() },
      ]);
    } catch (err) {
      log.error('创建采购订单失败', err as Error);
      const msg = err instanceof Error ? err.message : t('purchaseOrderCreate.alerts.createFailed');
      Alert.alert(t('purchaseOrderCreate.alerts.errorTitle'), msg);
    } finally {
      setSubmitting(false);
    }
  };

  // W-ABA-1 抄码品工具函数 — 查行对应的 MaterialType + 判断是否抄码品
  const getSelectedMaterial = (item: DraftItem): MaterialType | undefined =>
    materials.find((m) => m.id === item.materialTypeId);

  const isAbacaItem = (item: DraftItem): boolean =>
    !!getSelectedMaterial(item)?.isAbacaPackaging;

  // 单位选项: 该行原料的 1/2/3 级单位 + 该原料默认 unit (兜底)
  // 抄码品锁定为 abacaDefaultUnit (默认 kg), 不允许选箱/盒等包装级单位
  // — 因为入库以实际称重为准, 箱数无意义.
  const getUnitOptionsFor = (item: DraftItem): string[] => {
    const m = getSelectedMaterial(item);
    if (m?.isAbacaPackaging) {
      return [m.abacaDefaultUnit || 'kg'];
    }
    const set = new Set<string>();
    if (item.materialUnit) set.add(item.materialUnit);
    const pkg = packagingByMaterial[item.materialTypeId];
    if (pkg) {
      for (const spec of pkg.packagingSpecs || []) {
        if (spec.active !== false && spec.packageUnit) set.add(spec.packageUnit);
      }
      if (pkg.level1Unit) set.add(pkg.level1Unit);
      if (pkg.level2Unit) set.add(pkg.level2Unit);
      if (pkg.level3Unit) set.add(pkg.level3Unit);
    }
    if (item.unit && !set.has(item.unit)) set.add(item.unit);
    return Array.from(set);
  };

  const getUnitOptionLabel = (item: DraftItem, unit: string): string => {
    const spec = (packagingByMaterial[item.materialTypeId]?.packagingSpecs || [])
      .find((candidate) => candidate.packageUnit === unit);
    return spec
      ? t('purchaseOrderCreate.unitOptionSpec', {
          name: spec.name,
          unit: spec.packageUnit,
          factor: spec.conversionFactor,
          baseUnit: spec.baseUnit,
        })
      : t('purchaseOrderCreate.unitOptionBase', { unit });
  };

  const selectUnit = (item: DraftItem, unit: string) => {
    const spec = (packagingByMaterial[item.materialTypeId]?.packagingSpecs || [])
      .find((candidate) => candidate.packageUnit === unit);
    updateItem(item.key, {
      unit,
      materialPackagingSpecId: spec?.id || '',
    });
    closePicker();
  };

  const activePickerItem = openMenuFor
    ? items.find((item) => item.key === openMenuFor.key)
    : undefined;
  const normalizedPickerSearch = pickerSearch.trim().toLowerCase();
  // 先收敛到「该供应商可供」, 再按搜索词过滤。
  // supplierRelations 为 null = 还没选供应商 / 取失败 → 一个都不列 (宁可不给选, 不给走不通的选项)
  const suppliedMaterials = supplierRelations === null
    ? []
    : materials.filter((m) => supplierRelations.some((r) => r.materialTypeId === m.id));
  const visiblePickerMaterials = normalizedPickerSearch
    ? suppliedMaterials.filter((material) =>
        material.name.toLowerCase().includes(normalizedPickerSearch)
        || material.code.toLowerCase().includes(normalizedPickerSearch))
    : suppliedMaterials;
  const activeUnitOptions = activePickerItem ? getUnitOptionsFor(activePickerItem) : [];
  const activePickerSpecs = activePickerItem ? specsForItem(activePickerItem) : [];

  if (loading) {
    return (
      <SafeAreaView style={styles.container} edges={['top']}>
        <Appbar.Header>
          <Appbar.BackAction onPress={() => navigation.goBack()} />
          <Appbar.Content title={t('purchaseOrderCreate.title')} />
        </Appbar.Header>
        <View style={styles.center}>
          <ActivityIndicator size="large" />
          <Text style={styles.loadingText}>{t('purchaseOrderCreate.loading')}</Text>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.container} edges={['top']}>
      <Appbar.Header>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('purchaseOrderCreate.title')} />
        <Appbar.Action icon="check" disabled={submitting} onPress={handleSubmit} testID="purchase-order-create-submit-appbar" />
      </Appbar.Header>

      <ScrollView style={styles.scroll} contentContainerStyle={styles.scrollContent}>
        {/* 基本信息 — Schema 驱动, Canvas 可改 */}
        <Card style={styles.card}>
          <Card.Content>
            <Text style={styles.sectionTitle}>{t('purchaseOrderCreate.orderInfo')}</Text>
            {headerSchemaReady ? (
              <DynamicForm
                ref={headerFormRef}
                schema={headerSchema}
                initialValues={headerValues}
                showSubmitButton={false}
                scrollable={false}
                onValuesChange={(vals) => setHeaderValues(vals)}
              />
            ) : (
              <View style={styles.center}>
                <ActivityIndicator />
                <Text style={styles.loadingText}>{t('purchaseOrderCreate.loadingSchema')}</Text>
              </View>
            )}
          </Card.Content>
        </Card>

        {/* 明细列表 */}
        <View style={styles.itemsHeaderRow}>
          <Text style={styles.sectionTitle}>{t('purchaseOrderCreate.itemsTitle', { count: items.length })}</Text>
          <Button mode="outlined" icon="plus" onPress={addItem} compact>
            {t('purchaseOrderCreate.addItem')}
          </Button>
        </View>

        {items.map((item, idx) => {
          const subtotal = (Number(item.quantity) || 0) * (Number(item.unitPrice) || 0);
          const specState = purchaseSpecState(item);
          const chosenSpec = specsForItem(item).find((s) => s.id === item.purchasePackagingSpecId);
          // 规格定了单位, 后端要求二者逐字相等 —— 这时不让用户再改单位, 否则必被 400 拒
          const unitLocked = isAbacaItem(item) || specState === 'selected';
          return (
            <Card key={item.key} style={styles.itemCard}>
              <Card.Content>
                <View style={styles.itemHeaderRow}>
                  <Text style={styles.itemIndex}>{t('purchaseOrderCreate.itemIndex', { index: idx + 1 })}</Text>
                  <IconButton
                    icon="close"
                    size={20}
                    disabled={items.length === 1}
                    onPress={() => removeItem(item.key)}
                  />
                </View>

                {/* 原料 */}
                <TextInput
                  label={t('purchaseOrderCreate.materialLabel')}
                  value={item.materialName}
                  mode="outlined"
                  style={styles.field}
                  editable={false}
                  right={<TextInput.Icon icon="menu-down" onPress={() => openPicker('material', item.key)} />}
                  onPressIn={() => openPicker('material', item.key)}
                  testID={`purchase-material-select-${idx}`}
                />

                {/* W-ABA-1 抄码品 banner — 提示用户入库按实际称重, 箱数无意义 */}
                {isAbacaItem(item) && (
                  <View style={styles.abacaBanner}>
                    <Text style={styles.abacaBannerText}>
                      🥩 {t('purchaseOrderCreate.abacaBanner', {
                        hint: getSelectedMaterial(item)?.abacaUnitPerBox
                          ? `(${getSelectedMaterial(item)?.abacaUnitPerBox})`
                          : t('purchaseOrderCreate.abacaDefaultHint'),
                      })}
                    </Text>
                  </View>
                )}

                {/*
                  * 采购包装规格 —— 只在【该供应关系确实配了规格】时出现。
                  * 后端此时强制要求 purchasePackagingSpecId, 不给这个入口就等于
                  * 让用户填完整张单再被 422 拒, 而屏上没有任何地方能满足它。
                  */}
                {specState === 'required' || specState === 'selected' ? (
                  <TextInput
                    label={t('purchaseOrderCreate.purchaseSpecLabel')}
                    value={chosenSpec
                      ? t('purchaseOrderCreate.specValueFormat', {
                          name: chosenSpec.name,
                          unit: chosenSpec.purchasePackageUnit,
                          factor: chosenSpec.factor,
                          baseUnit: chosenSpec.inventoryBaseUnit,
                        })
                      : ''}
                    placeholder={t('purchaseOrderCreate.purchaseSpecPlaceholder')}
                    mode="outlined"
                    editable={false}
                    error={specState === 'required'}
                    style={styles.field}
                    right={<TextInput.Icon icon="menu-down" onPress={() => openPicker('purchaseSpec', item.key)} />}
                    onPressIn={() => openPicker('purchaseSpec', item.key)}
                    testID={`purchase-spec-select-${idx}`}
                  />
                ) : specState === 'loading' ? (
                  <Text style={styles.specHint} testID={`purchase-spec-loading-${idx}`}>
                    {t('purchaseOrderCreate.purchaseSpecLoading')}
                  </Text>
                ) : specState === 'unknown' ? (
                  <Text style={[styles.specHint, styles.specHintError]} testID={`purchase-spec-unknown-${idx}`}>
                    {t('purchaseOrderCreate.purchaseSpecUnknown')}
                  </Text>
                ) : null}

                {/* 数量 + 单位 (宽行) */}
                <View style={styles.row}>
                  <TextInput
                    label={isAbacaItem(item) ? t('purchaseOrderCreate.estimatedWeightLabel') : t('purchaseOrderCreate.quantityLabel')}
                    value={item.quantity}
                    onChangeText={(t) => updateItem(item.key, { quantity: t })}
                    mode="outlined"
                    keyboardType="numeric"
                    style={[styles.field, styles.flex2]}
                    placeholder={isAbacaItem(item) ? t('purchaseOrderCreate.estimatedWeightPlaceholder') : undefined}
                  />
                  <TextInput
                    label={t('purchaseOrderCreate.unitLabel')}
                    value={item.unit}
                    mode="outlined"
                    editable={false}
                    style={[styles.field, styles.flex1]}
                    right={
                      unitLocked
                        ? <TextInput.Icon icon="lock" />
                        : <TextInput.Icon icon="menu-down" onPress={() => openPicker('unit', item.key)} />
                    }
                    onPressIn={unitLocked
                      ? undefined
                      : () => openPicker('unit', item.key)}
                    testID={`purchase-unit-select-${idx}`}
                  />
                </View>
                {item.unit && Number(item.quantity) > 0 && (
                  <Text style={styles.packagingPreview}>
                    {(() => {
                      // 供应商采购规格优先 —— 后端就是按它算 inventoryQuantitySnapshot
                      // (quantity × spec.conversionFactor)。这里若仍按原料包装算,
                      // 「1 箱」会被显示成「1 kg」, 是个会误导人的读数。
                      if (chosenSpec) {
                        return t('purchaseOrderCreate.inventoryPreview', {
                          quantity: Number(item.quantity) * Number(chosenSpec.factor),
                          unit: chosenSpec.inventoryBaseUnit,
                        });
                      }
                      const spec = (packagingByMaterial[item.materialTypeId]?.packagingSpecs || [])
                        .find((candidate) => candidate.id === item.materialPackagingSpecId);
                      const baseQuantity = spec
                        ? Number(item.quantity) * Number(spec.conversionFactor)
                        : Number(item.quantity);
                      const baseUnit = spec?.baseUnit || item.materialUnit || item.unit;
                      return t('purchaseOrderCreate.inventoryPreview', {
                        quantity: baseQuantity,
                        unit: baseUnit,
                      });
                    })()}
                  </Text>
                )}

                {/* 单价 + 小计 */}
                <View style={styles.row}>
                  <TextInput
                    label={t('purchaseOrderCreate.unitPriceLabel')}
                    value={item.unitPrice}
                    onChangeText={(t) => updateItem(item.key, { unitPrice: t })}
                    mode="outlined"
                    keyboardType="numeric"
                    style={[styles.field, styles.flex1]}
                    placeholder="0.00"
                  />
                  <TextInput
                    label={t('purchaseOrderCreate.subtotalLabel')}
                    value={subtotal > 0 ? `¥${formatNumberWithCommas(subtotal)}` : ''}
                    mode="outlined"
                    style={[styles.field, styles.flex1]}
                    editable={false}
                  />
                </View>
              </Card.Content>
            </Card>
          );
        })}

        {/* 合计 */}
        <Card style={styles.totalCard}>
          <Card.Content>
            <View style={styles.totalRow}>
              <Text style={styles.totalLabel}>{t('purchaseOrderCreate.totalLabel')}</Text>
              <Text style={styles.totalValue}>¥{formatNumberWithCommas(totalAmount)}</Text>
            </View>
          </Card.Content>
        </Card>

        <View style={styles.bottomSpacer} />
      </ScrollView>

      <Modal
        visible={!!openMenuFor && !!activePickerItem}
        transparent
        animationType="fade"
        onRequestClose={closePicker}
      >
        <View style={styles.pickerRoot} testID="purchase-order-picker-modal">
          <Pressable
            style={styles.pickerBackdrop}
            onPress={closePicker}
            accessibilityLabel={t('purchaseOrderCreate.picker.closeBackdrop')}
            testID="purchase-order-picker-backdrop"
          />
          <View style={styles.pickerContent} accessibilityViewIsModal>
            <View style={styles.pickerHeader}>
              <Text variant="titleMedium" style={styles.pickerTitle}>
                {openMenuFor?.kind === 'material'
                  ? t('purchaseOrderCreate.picker.titleMaterial')
                  : openMenuFor?.kind === 'purchaseSpec'
                    ? t('purchaseOrderCreate.picker.titlePurchaseSpec')
                    : t('purchaseOrderCreate.picker.titleUnit')}
              </Text>
              <IconButton
                icon="close"
                size={22}
                onPress={closePicker}
                accessibilityLabel={t('purchaseOrderCreate.picker.close')}
                testID="purchase-order-picker-close"
              />
            </View>

            {openMenuFor?.kind === 'material' && (
              <View style={styles.pickerSearchContainer}>
                <TextInput
                  mode="outlined"
                  value={pickerSearch}
                  onChangeText={setPickerSearch}
                  placeholder={t('purchaseOrderCreate.picker.searchPlaceholder')}
                  dense
                  autoFocus
                  left={<TextInput.Icon icon="magnify" size={18} />}
                  testID="purchase-order-picker-search"
                />
              </View>
            )}
            <Divider />

            <ScrollView
              style={styles.pickerOptions}
              keyboardShouldPersistTaps="handled"
              contentContainerStyle={styles.pickerOptionsContent}
            >
              {openMenuFor?.kind === 'material' ? (
                visiblePickerMaterials.length === 0 ? (
                  /*
                   * 空态要说清【为什么空】。此前无论什么原因都只说「暂无匹配原料，请修改搜索词」——
                   * 而真正常见的原因是「还没选供应商」或「这个供应商没配供应关系」,
                   * 让用户去改搜索词是把他支到一件他做了也没用的事上。
                   */
                  <View style={styles.pickerEmpty} testID="purchase-material-empty">
                    {!selectedSupplierId ? (
                      <>
                        <Text style={styles.pickerEmptyTitle}>{t('purchaseOrderCreate.picker.emptySelectSupplierTitle')}</Text>
                        <Text style={styles.pickerEmptyHint}>{t('purchaseOrderCreate.picker.emptySelectSupplierHint')}</Text>
                      </>
                    ) : relationsLoading ? (
                      <>
                        <Text style={styles.pickerEmptyTitle}>{t('purchaseOrderCreate.picker.emptyLoadingTitle')}</Text>
                        <Text style={styles.pickerEmptyHint}>{t('purchaseOrderCreate.picker.emptyLoadingHint')}</Text>
                      </>
                    ) : supplierRelations === null ? (
                      <>
                        <Text style={styles.pickerEmptyTitle}>{t('purchaseOrderCreate.picker.emptyUnknownTitle')}</Text>
                        <Text style={styles.pickerEmptyHint}>{t('purchaseOrderCreate.picker.emptyUnknownHint')}</Text>
                      </>
                    ) : supplierRelations.length === 0 ? (
                      <>
                        <Text style={styles.pickerEmptyTitle}>{t('purchaseOrderCreate.picker.emptyNoRelationsTitle')}</Text>
                        <Text style={styles.pickerEmptyHint}>{t('purchaseOrderCreate.picker.emptyNoRelationsHint')}</Text>
                      </>
                    ) : (
                      <>
                        <Text style={styles.pickerEmptyTitle}>{t('purchaseOrderCreate.picker.emptyNoMatchTitle')}</Text>
                        <Text style={styles.pickerEmptyHint}>{t('purchaseOrderCreate.picker.emptyNoMatchHint', { count: supplierRelations.length })}</Text>
                      </>
                    )}
                  </View>
                ) : (
                  visiblePickerMaterials.map((material) => {
                    const selected = activePickerItem?.materialTypeId === material.id;
                    return (
                      <TouchableRipple
                        key={material.id}
                        onPress={() => activePickerItem && selectMaterial(activePickerItem, material)}
                        style={[styles.pickerOption, selected && styles.pickerOptionSelected]}
                        accessibilityRole="button"
                        accessibilityState={{ selected }}
                        testID={`purchase-material-option-${material.id}`}
                      >
                        <View style={styles.pickerOptionContent}>
                          <Icon
                            source={selected ? 'radiobox-marked' : 'radiobox-blank'}
                            size={22}
                            color={selected ? '#1890ff' : '#6b7280'}
                          />
                          <View style={styles.pickerOptionTextBlock}>
                            <Text style={styles.pickerOptionTitle} numberOfLines={1}>
                              {material.name}{material.isAbacaPackaging ? t('purchaseOrderCreate.picker.abacaTag') : ''}
                            </Text>
                            <Text style={styles.pickerOptionMeta} numberOfLines={1}>
                              {t('purchaseOrderCreate.picker.materialMeta', { code: material.code, unit: material.unit || 'kg' })}
                            </Text>
                          </View>
                        </View>
                      </TouchableRipple>
                    );
                  })
                )
              ) : openMenuFor?.kind === 'purchaseSpec' ? (
                activePickerSpecs.length === 0 ? (
                  <View style={styles.pickerEmpty} testID="purchase-spec-empty">
                    <Text style={styles.pickerEmptyTitle}>{t('purchaseOrderCreate.picker.emptyNoSpecTitle')}</Text>
                    <Text style={styles.pickerEmptyHint}>{t('purchaseOrderCreate.picker.emptyNoSpecHint')}</Text>
                  </View>
                ) : (
                  activePickerSpecs.map((spec) => {
                    const selected = activePickerItem?.purchasePackagingSpecId === spec.id;
                    const price = spec.quotedPrice ?? spec.derivedPrice;
                    return (
                      <TouchableRipple
                        key={spec.id}
                        onPress={() => {
                          if (!activePickerItem) return;
                          applyPurchaseSpec(activePickerItem.key, spec);
                          closePicker();
                        }}
                        style={[styles.pickerOption, selected && styles.pickerOptionSelected]}
                        accessibilityRole="button"
                        accessibilityState={{ selected }}
                        testID={`purchase-spec-option-${spec.id}`}
                      >
                        <View style={styles.pickerOptionContent}>
                          <Icon
                            source={selected ? 'radiobox-marked' : 'radiobox-blank'}
                            size={22}
                            color={selected ? '#1890ff' : '#6b7280'}
                          />
                          <View style={styles.pickerOptionTextBlock}>
                            <Text style={styles.pickerOptionTitle} numberOfLines={1}>
                              {spec.name}{spec.defaultSpec ? t('purchaseOrderCreate.picker.defaultTag') : ''}
                            </Text>
                            <Text style={styles.pickerOptionMeta} numberOfLines={1}>
                              {price !== null && price !== undefined
                                ? t('purchaseOrderCreate.picker.specMetaPrice', {
                                    unit: spec.purchasePackageUnit,
                                    factor: spec.factor,
                                    baseUnit: spec.inventoryBaseUnit,
                                    price,
                                  })
                                : t('purchaseOrderCreate.picker.specMetaNoPrice', {
                                    unit: spec.purchasePackageUnit,
                                    factor: spec.factor,
                                    baseUnit: spec.inventoryBaseUnit,
                                  })}
                            </Text>
                          </View>
                        </View>
                      </TouchableRipple>
                    );
                  })
                )
              ) : activeUnitOptions.length === 0 ? (
                <View style={styles.pickerEmpty}>
                  <Text style={styles.pickerEmptyTitle}>{t('purchaseOrderCreate.picker.emptyUnitTitle')}</Text>
                  <Text style={styles.pickerEmptyHint}>{t('purchaseOrderCreate.picker.emptyUnitHint')}</Text>
                </View>
              ) : (
                activeUnitOptions.map((unit) => {
                  const selected = activePickerItem?.unit === unit;
                  return (
                    <TouchableRipple
                      key={unit}
                      onPress={() => activePickerItem && selectUnit(activePickerItem, unit)}
                      style={[styles.pickerOption, selected && styles.pickerOptionSelected]}
                      accessibilityRole="button"
                      accessibilityState={{ selected }}
                      testID={`purchase-unit-option-${unit}`}
                    >
                      <View style={styles.pickerOptionContent}>
                        <Icon
                          source={selected ? 'radiobox-marked' : 'radiobox-blank'}
                          size={22}
                          color={selected ? '#1890ff' : '#6b7280'}
                        />
                        <Text style={styles.pickerOptionTitle} numberOfLines={2}>
                          {activePickerItem ? getUnitOptionLabel(activePickerItem, unit) : unit}
                        </Text>
                      </View>
                    </TouchableRipple>
                  );
                })
              )}
            </ScrollView>
          </View>
        </View>
      </Modal>

      <View style={styles.footer}>
        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={submitting}
          disabled={submitting}
          icon="check"
          testID="purchase-order-create-submit"
        >
          {t('purchaseOrderCreate.submitButton')}
        </Button>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  scroll: { flex: 1 },
  scrollContent: { padding: 12, paddingBottom: 100 },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  loadingText: { marginTop: 12, color: '#666' },

  card: { marginBottom: 12, borderRadius: 8 },
  itemCard: { marginBottom: 10, borderRadius: 8 },
  totalCard: { marginTop: 8, borderRadius: 8, backgroundColor: '#fff8e1' },

  sectionTitle: { fontSize: 16, fontWeight: '600', color: '#333', marginBottom: 8 },
  field: { marginBottom: 10, backgroundColor: 'white' },

  row: { flexDirection: 'row', gap: 8 },
  flex1: { flex: 1 },
  flex2: { flex: 2 },

  itemsHeaderRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 4,
    marginBottom: 8,
  },
  itemHeaderRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 4,
  },
  itemIndex: { fontSize: 13, color: '#666', fontWeight: '500' },

  totalRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  totalLabel: { fontSize: 15, color: '#666' },
  totalValue: { fontSize: 22, fontWeight: '700', color: '#e6a23c' },

  bottomSpacer: { height: 24 },

  footer: {
    padding: 12,
    backgroundColor: '#fff',
    borderTopWidth: 1,
    borderTopColor: '#e0e0e0',
  },

  pickerRoot: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 16,
  },
  pickerBackdrop: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: 'rgba(15, 23, 42, 0.45)',
  },
  pickerContent: {
    width: '100%',
    maxWidth: 440,
    maxHeight: '78%',
    backgroundColor: '#fff',
    borderRadius: 16,
    overflow: 'hidden',
    elevation: 8,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.2,
    shadowRadius: 12,
  },
  pickerHeader: {
    minHeight: 56,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingLeft: 16,
    paddingRight: 4,
  },
  pickerTitle: {
    flex: 1,
    fontWeight: '600',
  },
  pickerSearchContainer: {
    paddingHorizontal: 12,
    paddingBottom: 12,
  },
  pickerOptions: {
    maxHeight: 480,
  },
  pickerOptionsContent: {
    paddingVertical: 4,
  },
  pickerOption: {
    minHeight: 56,
    justifyContent: 'center',
  },
  pickerOptionSelected: {
    backgroundColor: '#eaf4ff',
  },
  pickerOptionContent: {
    minHeight: 56,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 16,
    gap: 12,
  },
  pickerOptionTextBlock: {
    flex: 1,
  },
  pickerOptionTitle: {
    flex: 1,
    fontSize: 15,
    color: '#1f2937',
    fontWeight: '500',
    lineHeight: 20,
  },
  pickerOptionMeta: {
    marginTop: 2,
    fontSize: 12,
    color: '#6b7280',
  },
  pickerEmpty: {
    alignItems: 'center',
    paddingHorizontal: 24,
    paddingVertical: 36,
  },
  pickerEmptyTitle: {
    fontSize: 15,
    fontWeight: '600',
    color: '#374151',
  },
  pickerEmptyHint: {
    marginTop: 8,
    color: '#6b7280',
    textAlign: 'center',
    lineHeight: 20,
  },

  // W-ABA-1 抄码品提示条
  abacaBanner: {
    backgroundColor: '#fef3c7',  // 浅黄色背景, 区分常规
    borderLeftWidth: 3,
    borderLeftColor: '#f59e0b',
    paddingVertical: 6,
    paddingHorizontal: 10,
    marginBottom: 8,
    borderRadius: 4,
  },
  abacaBannerText: {
    fontSize: 12,
    color: '#92400e',
    lineHeight: 18,
  },
  packagingPreview: {
    fontSize: 13,
    color: '#2563eb',
    marginTop: -4,
    marginBottom: 10,
  },
  specHint: {
    fontSize: 13,
    color: '#6b7280',
    marginBottom: 10,
  },
  specHintError: { color: '#b91c1c' },
});
