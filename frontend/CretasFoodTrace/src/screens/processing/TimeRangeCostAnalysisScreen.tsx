import { getIntlLocale } from '../../i18n/formatting';
import React, { useState, useEffect } from 'react';
import { View, ScrollView, StyleSheet } from 'react-native';
import { appAlert } from '../../components/ui/AppDialog';
import { Text, Appbar, Card, Button, ActivityIndicator, Chip, SegmentedButtons, IconButton, TextInput, Divider, Switch } from 'react-native-paper';
import { useNavigation } from '@react-navigation/native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { ProcessingStackParamList } from '../../types/navigation';
import { DatePickerModal } from 'react-native-paper-dates';
import { useAuthStore } from '../../store/authStore';
import { processingApiClient } from '../../services/api/processingApiClient';
import { reportApiClient, CostVarianceReportDTO, PlanCostVarianceDTO } from '../../services/api/reportApiClient';
import { aiApiClient } from '../../services/api/aiApiClient';
import { AIQuota } from '../../types/processing';
import { handleError, getErrorMsg } from '../../utils/errorHandler';
import { logger } from '../../utils/logger';
import { useTranslation } from 'react-i18next';
import { aiService } from '../../services/ai';
import { AIModeIndicator } from '../../components/ai';
import type { AnalysisMode } from '../../services/ai/types';
import { MarkdownRenderer } from '../../components/common/MarkdownRenderer';
import { formatDate as formatLocalYmd } from '../../utils/formatters';
import { isReading } from '../../utils/costVarianceComparability';

// 创建TimeRangeCostAnalysis专用logger
const timeRangeLogger = logger.createContextLogger('TimeRangeCostAnalysis');

type TimeRangeCostAnalysisNavigationProp = NativeStackNavigationProp<
  ProcessingStackParamList,
  'ProcessingDashboard'
>;

interface CostSummaryState {
  totalCost: number | null;
  planCount: number | null;
  avgCostPerPlan: number | null;
  avgCostPerPlanNote: string | null;
  costBreakdown: {
    rawMaterials: number | null;
    labor: number | null;
    equipment: number | null;
    overhead: number | null;
  };
}

function datePickerLocaleFor(lang: string | undefined): string {
  const code = (lang || 'zh-CN').toLowerCase();
  if (code.startsWith('it')) return 'it';
  if (code.startsWith('en')) return 'en';
  return 'zh';
}

/**
 * 时间范围成本分析页面
 *
 * 功能：
 * - 选择时间范围（默认近30天，与 Web 成本差异口径对齐）
 * - 查看时间段内的成本汇总（/reports/finance）
 * - 查看按计划成本差异与明细（/reports/cost-variance & /reports/cost-variance/plans/{planId}）
 * - AI智能分析时间段数据
 */
export default function TimeRangeCostAnalysisScreen() {
  const { t, i18n } = useTranslation('processing');
  const navigation = useNavigation<TimeRangeCostAnalysisNavigationProp>();
  const { user } = useAuthStore();

  // 状态管理 — 默认近30天，与 Web 端成本差异页默认区间保持一致
  const [loading, setLoading] = useState(false);
  const [quickRange, setQuickRange] = useState<string>('month');
  const [showDatePicker, setShowDatePicker] = useState(false);
  const [dateRange, setDateRange] = useState<{
    startDate: Date;
    endDate: Date;
  }>({
    startDate: new Date(Date.now() - 30 * 24 * 60 * 60 * 1000),
    endDate: new Date(),
  });

  // 成本汇总 + 按计划差异状态
  const [costSummary, setCostSummary] = useState<CostSummaryState | null>(null);
  const [varianceReport, setVarianceReport] = useState<CostVarianceReportDTO | null>(null);
  const [varianceError, setVarianceError] = useState(false);
  const [expandedPlanId, setExpandedPlanId] = useState<string | null>(null);
  const [planDetailMap, setPlanDetailMap] = useState<Record<string, PlanCostVarianceDTO>>({});
  const [planDetailLoadingId, setPlanDetailLoadingId] = useState<string | null>(null);
  const [planDetailErrorMap, setPlanDetailErrorMap] = useState<Record<string, string>>({});

  // AI分析状态
  const [showAISection, setShowAISection] = useState(false);
  const [aiAnalysis, setAiAnalysis] = useState<string>('');
  const [aiLoading, setAiLoading] = useState(false);
  const [aiQuota, setAiQuota] = useState<AIQuota | null>(null);

  // 自定义问题状态
  const [customQuestion, setCustomQuestion] = useState('');
  const [showQuestionInput, setShowQuestionInput] = useState(false);

  // 思考模式状态（默认开启）
  const [enableThinking, setEnableThinking] = useState(true);

  // AI 分析模式状态
  const [analysisMode, setAnalysisMode] = useState<AnalysisMode>('quick');

  const quickQuestions = [
    t('timeRangeCost.quickQ1'),
    t('timeRangeCost.quickQ2'),
    t('timeRangeCost.quickQ3'),
  ];

  // 快捷时间范围选项
  const quickRangeOptions = [
    { value: 'today', label: t('timeRangeCost.today') },
    { value: 'week', label: t('timeRangeCost.week') },
    { value: 'month', label: t('timeRangeCost.month') },
    { value: 'custom', label: t('timeRangeCost.custom') },
  ];

  // 处理快捷范围选择
  useEffect(() => {
    const now = new Date();
    let start = new Date();
    let end = new Date();

    switch (quickRange) {
      case 'today':
        start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
        end = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59);
        break;
      case 'week': {
        const dayOfWeek = now.getDay();
        const monday = new Date(now);
        monday.setDate(now.getDate() - (dayOfWeek === 0 ? 6 : dayOfWeek - 1));
        start = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate());
        end = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59);
        break;
      }
      case 'month':
        // 对齐 Web cost-variance/index.vue 默认近 30 天
        start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 30);
        end = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59);
        break;
      case 'custom':
        return;
    }

    setDateRange({ startDate: start, endDate: end });
    loadCostData(start, end);
    loadAIQuota();
  }, [quickRange]);

  // 加载AI配额信息
  const loadAIQuota = async () => {
    try {
      const factoryId = user?.factoryUser?.factoryId;
      if (!factoryId) return;

      const quotaInfo = await aiApiClient.getQuotaInfo(factoryId);
      if (quotaInfo) {
        setAiQuota({
          used: quotaInfo.usedQuota,
          limit: quotaInfo.weeklyQuota,
          remaining: quotaInfo.remainingQuota,
          period: 'weekly',
          resetDate: quotaInfo.resetDate,
        });
      }
    } catch (error) {
      timeRangeLogger.error('加载AI配额失败', error as Error, { factoryId: user?.factoryUser?.factoryId });
    }
  };

  // 加载成本汇总 + 按计划差异报表
  const loadCostData = async (start: Date, end: Date) => {
    const factoryId = user?.factoryUser?.factoryId;
    const startLocal = formatLocalYmd(start) ?? start.toISOString().split('T')[0] ?? '';
    const endLocal = formatLocalYmd(end) ?? end.toISOString().split('T')[0] ?? '';
    setLoading(true);
    setVarianceError(false);
    setExpandedPlanId(null);
    setPlanDetailMap({});
    setPlanDetailErrorMap({});

    try {
      timeRangeLogger.debug('加载时间范围成本数据', {
        startDate: startLocal,
        endDate: endLocal,
        factoryId,
      });

      const [financeResult, varianceResult] = await Promise.allSettled([
        processingApiClient.getTimeRangeCostAnalysis({
          startDate: start.toISOString(),
          endDate: end.toISOString(),
          factoryId,
        }),
        reportApiClient.getCostVarianceReport({
          startDate: startLocal,
          endDate: endLocal,
          factoryId,
        }),
      ]);

      if (financeResult.status === 'fulfilled' && financeResult.value?.data) {
        const backendData = financeResult.value.data as unknown as Record<string, unknown>;
        setCostSummary({
          totalCost: backendData.totalCost == null ? null : Number(backendData.totalCost),
          planCount: backendData.planCount == null ? null : Number(backendData.planCount),
          avgCostPerPlan: backendData.avgCostPerPlan == null ? null : Number(backendData.avgCostPerPlan),
          avgCostPerPlanNote: typeof backendData.avgCostPerPlanNote === 'string' ? backendData.avgCostPerPlanNote : null,
          costBreakdown: {
            rawMaterials: backendData.materialCost == null ? null : Number(backendData.materialCost),
            labor: backendData.laborCost == null ? null : Number(backendData.laborCost),
            equipment: backendData.equipmentCost == null ? null : Number(backendData.equipmentCost),
            overhead: backendData.otherCost == null ? null : Number(backendData.otherCost),
          },
        });
      } else {
        setCostSummary(null);
        if (financeResult.status === 'rejected') {
          timeRangeLogger.error('加载成本汇总失败', financeResult.reason);
          handleError(financeResult.reason, {
            title: t('timeRangeCost.loadErrorTitle'),
            customMessage: t('timeRangeCost.loadErrorMessage'),
          });
        }
      }

      if (varianceResult.status === 'fulfilled' && varianceResult.value) {
        setVarianceReport(varianceResult.value);
        setVarianceError(false);
      } else {
        setVarianceReport(null);
        setVarianceError(true);
        if (varianceResult.status === 'rejected') {
          timeRangeLogger.error('加载按计划成本差异失败', varianceResult.reason);
        }
      }
    } finally {
      setLoading(false);
    }
  };

  // 按需加载单计划成本差异明细
  const togglePlanDetail = async (planId: string) => {
    if (expandedPlanId === planId) {
      setExpandedPlanId(null);
      return;
    }
    setExpandedPlanId(planId);
    if (planDetailMap[planId]) return;

    const factoryId = user?.factoryUser?.factoryId;
    setPlanDetailLoadingId(planId);
    setPlanDetailErrorMap((prev) => {
      const next = { ...prev };
      delete next[planId];
      return next;
    });
    try {
      const detail = await reportApiClient.getPlanCostVariance(planId, factoryId);
      setPlanDetailMap((prev) => ({ ...prev, [planId]: detail }));
    } catch (error) {
      timeRangeLogger.error('加载单计划成本差异明细失败', error as Error, { planId, factoryId });
      setPlanDetailErrorMap((prev) => ({
        ...prev,
        [planId]: getErrorMsg(error) || t('timeRangeCost.detailLoadFailed'),
      }));
    } finally {
      setPlanDetailLoadingId((curr) => (curr === planId ? null : curr));
    }
  };

  // AI分析处理
  const handleAIAnalysis = async (question?: string) => {
    try {
      const factoryId = user?.factoryUser?.factoryId;
      const userId = user?.id;

      if (!factoryId || !userId) {
        appAlert(t('timeRangeCost.errorTitle'), t('timeRangeCost.userIncomplete'));
        return;
      }

      if (aiQuota && aiQuota.remaining <= 0) {
        appAlert(t('timeRangeCost.quotaExceededTitle'), t('timeRangeCost.aiExhaustedHint'));
        return;
      }

      setAiLoading(true);
      setShowAISection(true);

      const startDateStr = formatLocalYmd(dateRange.startDate) ?? '';
      const endDateStr = formatLocalYmd(dateRange.endDate) ?? '';
      const result = await aiService.analyzeCost({
        startDate: startDateStr,
        endDate: endDateStr,
        dimension: 'overall',
        question: question || undefined,
        forceMode: enableThinking ? 'deep' : undefined,
      });

      setAnalysisMode(result.mode);

      if (result.success && result.data) {
        setAiAnalysis(result.data.analysis || '');
        setCustomQuestion('');
        setShowQuestionInput(false);
      } else {
        throw new Error(result.errorMessage || result.data?.message || t('timeRangeCost.aiFailedTitle'));
      }
    } catch (error) {
      timeRangeLogger.error('AI分析失败', error, {
        factoryId: user?.factoryUser?.factoryId,
        hasQuestion: !!question,
      });
      appAlert(
        t('timeRangeCost.aiFailedTitle'),
        getErrorMsg(error) || t('timeRangeCost.retryLater'),
      );
      setAiAnalysis('');
    } finally {
      setAiLoading(false);
    }
  };

  // 处理日期选择确认
  const onDateRangeConfirm = ({ startDate, endDate }: { startDate?: Date; endDate?: Date }) => {
    setShowDatePicker(false);
    if (startDate && endDate) {
      const start = new Date(startDate);
      const end = new Date(endDate);
      setDateRange({ startDate: start, endDate: end });
      loadCostData(start, end);
    }
  };

  const formatDate = (date: Date) =>
    date.toLocaleDateString(getIntlLocale(), {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    });

  const formatCurrency = (amount: number | null | undefined) => {
    if (!isReading(amount)) return '—';
    return `¥${amount.toLocaleString(getIntlLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };

  const formatSignedCurrency = (amount: number | null | undefined) => {
    if (!isReading(amount)) return '—';
    const prefix = amount > 0 ? '+' : '';
    return `${prefix}${formatCurrency(amount)}`;
  };

  const getVarianceColor = (amount: number | null | undefined) => {
    if (!isReading(amount)) return '#64748B';
    if (amount > 0) return '#DC2626';
    if (amount < 0) return '#15803D';
    return '#64748B';
  };

  const getResetText = () => {
    if (!aiQuota?.resetDate) return '';
    const reset = new Date(aiQuota.resetDate);
    const now = new Date();
    const days = Math.ceil((reset.getTime() - now.getTime()) / (24 * 60 * 60 * 1000));
    if (days <= 0) return t('timeRangeCost.resetToday');
    if (days === 1) return t('timeRangeCost.resetOneDay');
    return t('timeRangeCost.resetDays', { days });
  };

  const isQuotaExceeded = aiQuota && aiQuota.remaining <= 0;
  const planVariances = varianceReport?.planVariances ?? [];
  const comparedCount = varianceReport?.comparedPlanCount ?? 0;
  const incomparableCount = varianceReport?.incomparablePlanCount ?? 0;
  const varianceTotalCount = varianceReport?.comparedPlanCount != null || varianceReport?.incomparablePlanCount != null
    ? comparedCount + incomparableCount
    : planVariances.length;

  return (
    <View style={styles.container}>
      <Appbar.Header elevated>
        <Appbar.BackAction onPress={() => navigation.goBack()} />
        <Appbar.Content title={t('timeRangeCost.title')} />
      </Appbar.Header>

      <ScrollView style={styles.content}>
        {/* 时间范围选择 */}
        <Card style={styles.card} mode="elevated">
          <Card.Title title={t('timeRangeCost.selectRange')} />
          <Card.Content>
            <SegmentedButtons
              value={quickRange}
              onValueChange={setQuickRange}
              buttons={quickRangeOptions}
              style={styles.segmentedButtons}
            />

            {quickRange === 'custom' && (
              <Button
                mode="outlined"
                icon="calendar"
                onPress={() => setShowDatePicker(true)}
                style={styles.customDateButton}
              >
                {t('timeRangeCost.pickDateRange')}
              </Button>
            )}

            <View style={styles.dateRangeDisplay}>
              <Chip icon="calendar-start" style={styles.dateChip}>
                {formatDate(dateRange.startDate)}
              </Chip>
              <Text variant="bodyMedium" style={styles.dateRangeSeparator}>
                {t('timeRangeCost.to')}
              </Text>
              <Chip icon="calendar-end" style={styles.dateChip}>
                {formatDate(dateRange.endDate)}
              </Chip>
            </View>
          </Card.Content>
        </Card>

        {/* 加载状态 */}
        {loading && (
          <View style={styles.loadingContainer}>
            <ActivityIndicator size="large" />
            <Text variant="bodyMedium" style={styles.loadingText}>
              {t('timeRangeCost.loading')}
            </Text>
          </View>
        )}

        {/* 成本汇总 */}
        {!loading && costSummary && (
          <>
            <Card style={styles.card} mode="elevated">
              <Card.Title title={t('timeRangeCost.summaryTitle')} />
              <Card.Content>
                <View style={styles.summaryGrid}>
                  <View style={styles.summaryItem}>
                    <Text variant="headlineMedium" style={styles.summaryValue}>
                      {formatCurrency(costSummary.totalCost)}
                    </Text>
                    <Text variant="bodySmall" style={styles.summaryLabel}>
                      {t('timeRangeCost.totalCost')}
                    </Text>
                  </View>
                  <View style={styles.summaryItem}>
                    <Text variant="headlineMedium" style={styles.summaryValue}>
                      {costSummary.planCount == null ? '—' : String(costSummary.planCount)}
                    </Text>
                    <Text variant="bodySmall" style={styles.summaryLabel}>
                      {t('timeRangeCost.planCount')}
                    </Text>
                  </View>
                  <View style={styles.summaryItem}>
                    <Text variant="headlineMedium" style={styles.summaryValue}>
                      {formatCurrency(costSummary.avgCostPerPlan)}
                    </Text>
                    <Text variant="bodySmall" style={styles.summaryLabel}>
                      {t('timeRangeCost.avgCostPerPlan')}
                    </Text>
                  </View>
                </View>
                {costSummary.avgCostPerPlan == null && costSummary.avgCostPerPlanNote ? (
                  <Text variant="bodySmall" style={styles.summaryNote}>
                    {costSummary.avgCostPerPlanNote}
                  </Text>
                ) : null}
              </Card.Content>
            </Card>

            {/* 成本明细 */}
            <Card style={styles.card} mode="elevated">
              <Card.Title title={t('timeRangeCost.breakdownTitle')} />
              <Card.Content>
                <View style={styles.breakdownItem}>
                  <Text variant="bodyLarge">{t('timeRangeCost.rawMaterials')}</Text>
                  <Text variant="bodyLarge" style={styles.breakdownValue}>
                    {formatCurrency(costSummary.costBreakdown.rawMaterials)}
                  </Text>
                </View>
                <View style={styles.breakdownItem}>
                  <Text variant="bodyLarge">{t('timeRangeCost.labor')}</Text>
                  <Text variant="bodyLarge" style={styles.breakdownValue}>
                    {formatCurrency(costSummary.costBreakdown.labor)}
                  </Text>
                </View>
                <View style={styles.breakdownItem}>
                  <Text variant="bodyLarge">{t('timeRangeCost.equipment')}</Text>
                  <Text variant="bodyLarge" style={styles.breakdownValue}>
                    {formatCurrency(costSummary.costBreakdown.equipment)}
                  </Text>
                </View>
                <View style={styles.breakdownItem}>
                  <Text variant="bodyLarge">{t('timeRangeCost.overhead')}</Text>
                  <Text variant="bodyLarge" style={styles.breakdownValue}>
                    {formatCurrency(costSummary.costBreakdown.overhead)}
                  </Text>
                </View>
              </Card.Content>
            </Card>
          </>
        )}

        {/* B139: 按计划成本差异与预估明细 (对齐 Web /reports/cost-variance) */}
        {!loading && (varianceReport || varianceError) && (
          <Card style={styles.card} mode="elevated" testID="time-range-plan-breakdown-card">
            <Card.Title title={t('timeRangeCost.planBreakdownTitle')} />
            <Card.Content>
              {varianceError ? (
                <View style={styles.emptyBox}>
                  <Text variant="bodyMedium" style={styles.summaryLabel}>
                    {t('timeRangeCost.varianceLoadError')}
                  </Text>
                  <Button
                    mode="outlined"
                    onPress={() => loadCostData(dateRange.startDate, dateRange.endDate)}
                    style={{ marginTop: 8 }}
                  >
                    {t('timeRangeCost.retry')}
                  </Button>
                </View>
              ) : (
                <>
                  <Text variant="bodySmall" style={styles.countNote}>
                    {costSummary?.planCount != null
                      ? t('timeRangeCost.planCountNote', {
                          ended: costSummary.planCount,
                          varianceTotal: varianceTotalCount,
                          comparable: comparedCount,
                          incomparable: incomparableCount,
                        })
                      : t('timeRangeCost.planCountVarianceOnly', {
                          varianceTotal: varianceTotalCount,
                          comparable: comparedCount,
                          incomparable: incomparableCount,
                        })}
                  </Text>

                  {varianceReport?.amountsHidden && (
                    <Text variant="bodySmall" style={styles.hiddenNotice}>
                      {t('timeRangeCost.amountsHidden')}
                    </Text>
                  )}

                  {planVariances.length === 0 ? (
                    <Text variant="bodyMedium" style={styles.emptyText}>
                      {t('timeRangeCost.noPlansInRange')}
                    </Text>
                  ) : (
                    planVariances.map((plan) => {
                      const isExpanded = expandedPlanId === plan.planId;
                      const detail = planDetailMap[plan.planId];
                      const detailLoading = planDetailLoadingId === plan.planId;
                      const detailError = planDetailErrorMap[plan.planId];
                      const canCompare = plan.comparable && isReading(plan.totalVariance);

                      return (
                        <View key={plan.planId} style={styles.planCard} testID={`plan-variance-${plan.planId}`}>
                          <View style={styles.planHeaderRow}>
                            <View style={{ flex: 1, marginRight: 8 }}>
                              <Text variant="titleSmall" style={styles.planNumber}>
                                {plan.planNumber || plan.planId}
                              </Text>
                              <Text variant="bodySmall" style={styles.planProduct}>
                                {plan.productName || '—'}
                                {plan.outputQuantity != null
                                  ? ` · ${t('timeRangeCost.outputQty')} ${plan.outputQuantity}${plan.outputUnit ? ` ${plan.outputUnit}` : ''}`
                                  : ''}
                              </Text>
                            </View>
                            {plan.planStatus ? (
                              <Chip compact style={styles.statusChip} textStyle={styles.statusChipText}>
                                {plan.planStatus}
                              </Chip>
                            ) : null}
                          </View>

                          <View style={styles.planCostGrid}>
                            <View style={styles.planCostCol}>
                              <Text variant="bodySmall" style={styles.planCostLabel}>
                                {t('timeRangeCost.standardCost')}
                              </Text>
                              <Text variant="bodyMedium" style={styles.planCostValue}>
                                {isReading(plan.standardCost)
                                  ? formatCurrency(plan.standardCost)
                                  : t('timeRangeCost.unavailable')}
                              </Text>
                            </View>
                            <View style={styles.planCostCol}>
                              <Text variant="bodySmall" style={styles.planCostLabel}>
                                {t('timeRangeCost.actualCost')}
                              </Text>
                              <Text variant="bodyMedium" style={styles.planCostValue}>
                                {isReading(plan.actualCost)
                                  ? formatCurrency(plan.actualCost)
                                  : t('timeRangeCost.unavailable')}
                              </Text>
                            </View>
                            <View style={styles.planCostCol}>
                              <Text variant="bodySmall" style={styles.planCostLabel}>
                                {t('timeRangeCost.variance')}
                              </Text>
                              <Text
                                variant="bodyMedium"
                                style={[
                                  styles.planCostValue,
                                  { color: canCompare ? getVarianceColor(plan.totalVariance) : '#64748B' },
                                ]}
                              >
                                {canCompare
                                  ? formatSignedCurrency(plan.totalVariance)
                                  : t('timeRangeCost.notComparable')}
                              </Text>
                            </View>
                          </View>

                          {!canCompare && plan.comparabilityReason ? (
                            <Text variant="bodySmall" style={styles.planReason}>
                              {plan.comparabilityReason}
                            </Text>
                          ) : null}

                          {canCompare && (
                            <View style={styles.varianceBreakdownRow}>
                              {isReading(plan.priceVariance) && (
                                <Text variant="bodySmall" style={styles.miniTag}>
                                  {t('timeRangeCost.priceVariance')}: {formatSignedCurrency(plan.priceVariance)}
                                </Text>
                              )}
                              {isReading(plan.usageVariance) && (
                                <Text variant="bodySmall" style={styles.miniTag}>
                                  {t('timeRangeCost.usageVariance')}: {formatSignedCurrency(plan.usageVariance)}
                                </Text>
                              )}
                              {isReading(plan.substituteVariance) && plan.substituteVariance !== 0 && (
                                <Text variant="bodySmall" style={styles.miniTag}>
                                  {t('timeRangeCost.substituteVariance')}: {formatSignedCurrency(plan.substituteVariance)}
                                </Text>
                              )}
                              {isReading(plan.laborVariance) && (
                                <Text variant="bodySmall" style={styles.miniTag}>
                                  {t('timeRangeCost.laborVariance')}: {formatSignedCurrency(plan.laborVariance)}
                                </Text>
                              )}
                              {isReading(plan.reworkVariance) && (
                                <Text variant="bodySmall" style={styles.miniTag}>
                                  {t('timeRangeCost.reworkVariance')}: {formatSignedCurrency(plan.reworkVariance)}
                                </Text>
                              )}
                            </View>
                          )}

                          <Button
                            mode="text"
                            compact
                            icon={isExpanded ? 'chevron-up' : 'chevron-down'}
                            onPress={() => togglePlanDetail(plan.planId)}
                            style={styles.detailToggleBtn}
                          >
                            {isExpanded ? t('timeRangeCost.hideDetails') : t('timeRangeCost.viewDetails')}
                          </Button>

                          {isExpanded && (
                            <View style={styles.detailPanel}>
                              {detailLoading ? (
                                <ActivityIndicator size="small" />
                              ) : detailError ? (
                                <Text variant="bodySmall" style={styles.planReason}>{detailError}</Text>
                              ) : detail?.lines && detail.lines.length > 0 ? (
                                detail.lines.map((line, idx) => (
                                  <View key={`${plan.planId}-line-${idx}`} style={styles.lineItemRow}>
                                    <Text variant="bodySmall" style={styles.lineName} numberOfLines={2}>
                                      {line.materialName || line.lineType}
                                    </Text>
                                    <Text variant="bodySmall" style={styles.lineValues}>
                                      {t('timeRangeCost.lineStandard')}: {isReading(line.standardAmount) ? formatCurrency(line.standardAmount) : '—'}
                                      {'  '}
                                      {t('timeRangeCost.lineActual')}: {isReading(line.actualAmount) ? formatCurrency(line.actualAmount) : '—'}
                                    </Text>
                                  </View>
                                ))
                              ) : (
                                <Text variant="bodySmall" style={styles.summaryLabel}>
                                  {t('timeRangeCost.unavailable')}
                                </Text>
                              )}
                            </View>
                          )}
                        </View>
                      );
                    })
                  )}
                </>
              )}
            </Card.Content>
          </Card>
        )}

        {/* AI智能分析区域 */}
        {!loading && costSummary && (
          <Card style={styles.aiCard} mode="elevated">
            <Card.Content>
              <View style={styles.aiHeader}>
                <View style={styles.aiTitleRow}>
                  <View style={{ flex: 1 }}>
                    <Text variant="titleLarge" style={styles.aiTitle}>
                      {t('timeRangeCost.aiTitle')}
                    </Text>
                    <Text variant="bodySmall" style={{ color: '#64748B', marginTop: 4 }}>
                      {t('timeRangeCost.aiSubtitle')}
                    </Text>
                  </View>

                  {aiQuota && (
                    <View style={styles.quotaBadge}>
                      <Text variant="bodySmall" style={styles.quotaText}>
                        {t('timeRangeCost.quotaCount', { remaining: aiQuota.remaining, limit: aiQuota.limit })}
                      </Text>
                      <Text variant="bodySmall" style={styles.resetText}>
                        {getResetText()}
                      </Text>
                    </View>
                  )}
                </View>
              </View>

              <View style={styles.thinkingModeRow}>
                <View style={{ flex: 1 }}>
                  <Text variant="bodyMedium">{t('timeRangeCost.deepThinking')}</Text>
                  <Text variant="bodySmall" style={{ color: '#64748B' }}>
                    {enableThinking ? t('timeRangeCost.deepThinkingOn') : t('timeRangeCost.deepThinkingOff')}
                  </Text>
                </View>
                <Switch
                  value={enableThinking}
                  onValueChange={setEnableThinking}
                  color="#9C27B0"
                />
              </View>

              {!showAISection && (
                <View style={styles.aiInitial}>
                  <Text variant="bodyMedium" style={styles.aiDescription}>
                    {t('timeRangeCost.aiDescription')}
                  </Text>
                  <Button
                    mode="contained"
                    onPress={() => handleAIAnalysis()}
                    loading={aiLoading}
                    disabled={aiLoading || (isQuotaExceeded ?? false)}
                    style={styles.aiButton}
                    icon="sparkles"
                  >
                    {isQuotaExceeded ? t('timeRangeCost.aiExhausted') : t('timeRangeCost.aiStart')}
                  </Button>
                  {isQuotaExceeded && (
                    <Text variant="bodySmall" style={styles.limitHint}>
                      {t('timeRangeCost.aiExhaustedHint')}
                    </Text>
                  )}
                </View>
              )}

              {showAISection && aiLoading && !aiAnalysis && (
                <View style={styles.aiLoadingContainer}>
                  <ActivityIndicator size="large" color="#3B82F6" />
                  <Text variant="bodyMedium" style={styles.aiLoadingText}>
                    {t('timeRangeCost.aiLoading')}
                  </Text>
                </View>
              )}

              {showAISection && aiAnalysis && (
                <View style={styles.aiResultSection}>
                  <View style={styles.aiResultCard}>
                    <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                        <Text variant="titleMedium" style={styles.aiResultTitle}>
                          {t('timeRangeCost.aiResultTitle')}
                        </Text>
                        <AIModeIndicator mode={analysisMode} size="small" />
                      </View>
                      <IconButton
                        icon="close"
                        size={20}
                        onPress={() => {
                          setShowAISection(false);
                          setAiAnalysis('');
                        }}
                      />
                    </View>
                    <Divider style={styles.aiDivider} />
                    <MarkdownRenderer content={aiAnalysis} />
                  </View>

                  {!isQuotaExceeded && (
                    <View style={styles.quickQuestions}>
                      <Text variant="bodyMedium" style={styles.quickQuestionsTitle}>
                        {t('timeRangeCost.quickQuestionsTitle')}
                      </Text>
                      {quickQuestions.map((question, index) => (
                        <Button
                          key={index}
                          mode="outlined"
                          onPress={() => handleAIAnalysis(question)}
                          disabled={aiLoading}
                          style={styles.quickQuestionButton}
                          icon="comment-question"
                        >
                          {question}
                        </Button>
                      ))}
                    </View>
                  )}

                  {!isQuotaExceeded && (
                    <View style={styles.customQuestionSection}>
                      {!showQuestionInput ? (
                        <Button
                          mode="text"
                          onPress={() => setShowQuestionInput(true)}
                          icon="plus"
                        >
                          {t('timeRangeCost.customQuestion')}
                        </Button>
                      ) : (
                        <View style={styles.questionInputContainer}>
                          <TextInput
                            mode="outlined"
                            label={t('timeRangeCost.customQuestionLabel')}
                            value={customQuestion}
                            onChangeText={setCustomQuestion}
                            multiline
                            numberOfLines={3}
                            placeholder={t('timeRangeCost.customQuestionPlaceholder')}
                            style={styles.questionInput}
                          />
                          <View style={styles.questionActions}>
                            <Button
                              mode="outlined"
                              onPress={() => {
                                setShowQuestionInput(false);
                                setCustomQuestion('');
                              }}
                              disabled={aiLoading}
                              style={{ flex: 1 }}
                            >
                              {t('timeRangeCost.cancel')}
                            </Button>
                            <Button
                              mode="contained"
                              onPress={() => {
                                if (customQuestion.trim()) {
                                  handleAIAnalysis(customQuestion.trim());
                                }
                              }}
                              disabled={aiLoading || !customQuestion.trim()}
                              loading={aiLoading}
                              style={{ flex: 1 }}
                            >
                              {t('timeRangeCost.ask')}
                            </Button>
                          </View>
                        </View>
                      )}
                    </View>
                  )}

                  {aiQuota && aiQuota.remaining <= 3 && aiQuota.remaining > 0 && (
                    <Text variant="bodySmall" style={{ color: '#F59E0B', marginTop: 12, textAlign: 'center' }}>
                      {t('timeRangeCost.quotaWarning', { remaining: aiQuota.remaining })}
                    </Text>
                  )}
                </View>
              )}
            </Card.Content>
          </Card>
        )}
      </ScrollView>

      {/* 日期选择器 */}
      <DatePickerModal
        locale={datePickerLocaleFor(i18n.language)}
        mode="range"
        visible={showDatePicker}
        onDismiss={() => setShowDatePicker(false)}
        startDate={dateRange.startDate}
        endDate={dateRange.endDate}
        onConfirm={onDateRangeConfirm}
        label={t('timeRangeCost.pickDateRange')}
        saveLabel={t('timeRangeCost.dateConfirm')}
        startLabel={t('timeRangeCost.dateStart')}
        endLabel={t('timeRangeCost.dateEnd')}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F5F5F5',
  },
  content: {
    flex: 1,
    padding: 16,
  },
  card: {
    marginBottom: 16,
  },
  segmentedButtons: {
    marginBottom: 16,
  },
  customDateButton: {
    marginTop: 8,
  },
  dateRangeDisplay: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 16,
  },
  dateChip: {
    backgroundColor: '#E3F2FD',
  },
  dateRangeSeparator: {
    marginHorizontal: 8,
  },
  loadingContainer: {
    padding: 32,
    alignItems: 'center',
  },
  loadingText: {
    marginTop: 16,
    color: '#757575',
  },
  summaryGrid: {
    gap: 16,
  },
  summaryItem: {
    alignItems: 'center',
    padding: 16,
    backgroundColor: '#E8F5E9',
    borderRadius: 8,
  },
  summaryValue: {
    fontWeight: '700',
    color: '#2E7D32',
  },
  summaryLabel: {
    color: '#757575',
    marginTop: 4,
  },
  summaryNote: {
    color: '#64748B',
    marginTop: 8,
  },
  breakdownItem: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: '#E0E0E0',
  },
  breakdownValue: {
    fontWeight: '600',
    color: '#1976D2',
  },
  // B139 per-plan breakdown styles
  countNote: {
    color: '#475569',
    marginBottom: 12,
  },
  hiddenNotice: {
    color: '#B45309',
    backgroundColor: '#FEF3C7',
    padding: 8,
    borderRadius: 6,
    marginBottom: 10,
  },
  emptyBox: {
    alignItems: 'center',
    paddingVertical: 12,
  },
  emptyText: {
    color: '#64748B',
    textAlign: 'center',
    paddingVertical: 12,
  },
  planCard: {
    borderWidth: 1,
    borderColor: '#E2E8F0',
    borderRadius: 10,
    padding: 12,
    marginBottom: 10,
    backgroundColor: '#F8FAFC',
  },
  planHeaderRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginBottom: 8,
  },
  planNumber: {
    fontWeight: '700',
    color: '#0F172A',
  },
  planProduct: {
    color: '#475569',
    marginTop: 2,
  },
  statusChip: {
    minHeight: 28,
    backgroundColor: '#E2E8F0',
  },
  statusChipText: {
    fontSize: 11,
    lineHeight: 16,
    marginVertical: 4,
  },
  planCostGrid: {
    flexDirection: 'row',
    gap: 8,
    marginBottom: 6,
  },
  planCostCol: {
    flex: 1,
    backgroundColor: '#FFFFFF',
    borderRadius: 8,
    padding: 8,
  },
  planCostLabel: {
    color: '#64748B',
    fontSize: 11,
  },
  planCostValue: {
    color: '#0F172A',
    fontWeight: '600',
    marginTop: 2,
  },
  planReason: {
    color: '#B45309',
    marginTop: 4,
  },
  varianceBreakdownRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 6,
    marginTop: 6,
  },
  miniTag: {
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: '#CBD5E1',
    borderRadius: 6,
    paddingHorizontal: 6,
    paddingVertical: 2,
    color: '#334155',
  },
  detailToggleBtn: {
    alignSelf: 'flex-start',
    marginTop: 4,
  },
  detailPanel: {
    marginTop: 6,
    paddingTop: 8,
    borderTopWidth: 1,
    borderTopColor: '#E2E8F0',
    gap: 6,
  },
  lineItemRow: {
    paddingVertical: 4,
    borderBottomWidth: 1,
    borderBottomColor: '#F1F5F9',
  },
  lineName: {
    fontWeight: '600',
    color: '#1E293B',
  },
  lineValues: {
    color: '#475569',
    marginTop: 2,
  },
  // AI样式
  aiCard: {
    marginBottom: 16,
    backgroundColor: '#FFFFFF',
  },
  aiHeader: {
    marginBottom: 16,
  },
  aiTitleRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
  },
  aiTitle: {
    fontWeight: '700',
    color: '#1E293B',
  },
  quotaBadge: {
    backgroundColor: '#F1F5F9',
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 8,
    alignItems: 'center',
  },
  quotaText: {
    color: '#3B82F6',
    fontWeight: '600',
  },
  resetText: {
    color: '#64748B',
    marginTop: 2,
  },
  thinkingModeRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 12,
    marginBottom: 12,
    borderBottomWidth: 1,
    borderBottomColor: '#E2E8F0',
  },
  aiInitial: {
    alignItems: 'center',
    paddingVertical: 8,
  },
  aiDescription: {
    color: '#64748B',
    textAlign: 'center',
    marginBottom: 16,
    lineHeight: 22,
  },
  aiButton: {
    marginTop: 8,
    width: '100%',
  },
  limitHint: {
    color: '#F59E0B',
    marginTop: 8,
    textAlign: 'center',
  },
  aiLoadingContainer: {
    alignItems: 'center',
    paddingVertical: 32,
  },
  aiLoadingText: {
    marginTop: 16,
    color: '#64748B',
  },
  aiResultSection: {
    marginTop: 8,
  },
  aiResultCard: {
    backgroundColor: '#F8FAFC',
    padding: 16,
    borderRadius: 12,
    marginBottom: 16,
  },
  aiResultTitle: {
    fontWeight: '600',
    color: '#1E293B',
    marginBottom: 8,
  },
  aiDivider: {
    marginVertical: 12,
  },
  quickQuestions: {
    marginTop: 16,
  },
  quickQuestionsTitle: {
    fontWeight: '600',
    color: '#1E293B',
    marginBottom: 12,
  },
  quickQuestionButton: {
    marginBottom: 8,
    borderColor: '#CBD5E1',
  },
  customQuestionSection: {
    marginTop: 16,
  },
  questionInputContainer: {
    gap: 12,
  },
  questionInput: {
    backgroundColor: '#FFFFFF',
  },
  questionActions: {
    flexDirection: 'row',
    gap: 12,
  },
});
