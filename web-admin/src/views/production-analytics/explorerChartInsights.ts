import type { ExplorerCatalogData, ExplorerQueryData, FactoryChartSpec } from '@/api/smartbi/factoryExplorer';

export interface ExplorerKpiCard {
  id: string;
  label: string;
  rawValue: number | null;
  formattedValue: string;
  unit: string;
  subLabel: string;
  tone: 'neutral' | 'positive' | 'warning';
  xIndex?: number;
  xKey?: string;
  xLabel?: string;
}

export interface ExplorerFinding {
  id: string;
  kind: 'peak' | 'low' | 'share' | 'cost' | 'trend' | 'secondary' | 'comparison';
  badge: string;
  text: string;
  xIndex?: number;
  xKey?: string;
  xLabel?: string;
}

export interface ExplorerAnalysis {
  kpis: ExplorerKpiCard[];
  headline: string;
  findings: ExplorerFinding[];
}

export interface ExplorerDiffPill {
  key: string;
  label: string;
}

export interface ExplorerStoryBeat {
  id: string;
  badge: string;
  caption: string;
  xIndex?: number;
  storyId?: string;
}

type Lang = 'zh' | 'en' | 'it';

const COPY: Record<Lang, {
  total: string; avg: string; peak: string; low: string; top3Share: string; trendDelta: string;
  badgePeak: string; badgeLow: string; badgeShare: string; badgeCost: string; badgeTrend: string; badgeSecondary: string;
  badgePrev: string; badgeYoy: string;
  prevLabel: string; yoyLabel: string;
  compNoData: (label: string, start: string, end: string) => string;
  compUp: (label: string, pct: string, prev: string) => string;
  compDown: (label: string, pct: string, prev: string) => string;
  compFlat: (label: string, prev: string) => string;
  bucketNote: (cur: number, prev: number) => string;
  diffOthers: string; diffCompare: string; diffExclude: string;
  compareLabels: Record<string, string>;
  headlineEmpty: string;
  headlineCat: (dim: string, metric: string, peak: string, val: string, share?: string) => string;
  headlineTime: (metric: string, count: number, total: string, peak: string, peakVal: string) => string;
  headlineScatter: (count: number, m1: string, m2: string) => string;
  headlineHeatmap: (count: number, metric: string) => string;
  findingPeak: (peak: string, pv: string, low: string, lv: string) => string;
  findingShare: (n: number, pct: string) => string;
  findingCost: (comp: string, pct: string, val: string) => string;
  findingTrendUp: (pct: string) => string;
  findingTrendDown: (pct: string) => string;
  findingTrendFlat: string;
  findingSecondary: (metric: string, low: string, lv: string, high: string, hv: string) => string;
  findingSecondaryFlat: (metric: string, val: string) => string;
  diffX: string; diffGrain: string; diffY: string; diffSeries: string; diffChart: string;
  diffUnit: string; diffSort: string; diffTop: string; diffFilter: string; diffOnlyCosted: string;
  diffTopN: (n: number) => string; diffAll: string; diffOn: string; diffOff: string;
  sortLabels: Record<string, string>;
}> = {
  zh: {
    total: '当前合计', avg: '均值', peak: '最高项', low: '最低项', top3Share: '前 3 占比', trendDelta: '前后半程变化',
    badgePeak: '峰值', badgeLow: '低谷', badgeShare: '集中度', badgeCost: '成本主力', badgeTrend: '趋势', badgeSecondary: '次指标',
    badgePrev: '环比', badgeYoy: '同比',
    prevLabel: '较上一周期', yoyLabel: '较去年同期',
    compNoData: (lbl, s, e) => `${lbl}（${s} 至 ${e}）暂无可对比数据。`,
    compUp: (lbl, pct, prev) => `${lbl}上升 ${pct}（基准 ${prev}）。`,
    compDown: (lbl, pct, prev) => `${lbl}回落 ${pct}（基准 ${prev}）。`,
    compFlat: (lbl, prev) => `${lbl}基本持平（基准 ${prev}）。`,
    bucketNote: (cur, prev) => `（${cur} 期 vs ${prev} 期）`,
    diffOthers: '归并其他', diffCompare: '对比', diffExclude: '排除',
    compareLabels: { none: '无', previous_period: '环比上周期', yoy: '去年同期' },
    headlineEmpty: '当前视图暂无足够的可计算数据点。',
    headlineCat: (_, metric, peak, val, share) =>
      share
        ? `当前${metric}最高为「${peak}」（${val}），前 3 项合计占 ${share}。`
        : `当前${metric}最高为「${peak}」（${val}）。`,
    headlineTime: (metric, count, total, peak, peakVal) =>
      `覆盖 ${count} 个时间点，${metric}合计 ${total}，峰值出现在 ${peak}（${peakVal}）。`,
    headlineScatter: (count, m1, m2) =>
      `当前散点图包含 ${count} 个有效样本，可直观对比「${m1}」与「${m2}」分布。`,
    headlineHeatmap: (count, metric) =>
      `当前热力矩阵含 ${count} 个有效单元格，深色区域代表较高的${metric}。`,
    findingPeak: (peak, pv, low, lv) => `最高「${peak}」${pv}，最低「${low}」${lv}。`,
    findingShare: (n, pct) => `前 ${n} 项贡献了 ${pct} 的总量，头部效应明显。`,
    findingCost: (comp, pct, val) => `「${comp}」是首要成本项，占总额 ${pct}（${val}）。`,
    findingTrendUp: pct => `后半程均值较前半程上升 ${pct}，整体呈现走强态势。`,
    findingTrendDown: pct => `后半程均值较前半程回落 ${pct}，建议排查近期波动原因。`,
    findingTrendFlat: '前后半程均值基本持平，整体运行平稳。',
    findingSecondary: (metric, low, lv, high, hv) =>
      `${metric}区间为 ${lv}（${low}）至 ${hv}（${high}）。`,
    findingSecondaryFlat: (metric, val) =>
      `${metric}全部保持在 ${val}，无明显波动。`,
    diffX: '横轴', diffGrain: '粒度', diffY: '指标', diffSeries: '分组', diffChart: '图型',
    diffUnit: '单位', diffSort: '排序', diffTop: '条数', diffFilter: '筛选', diffOnlyCosted: '仅已计成本',
    diffTopN: n => `前 ${n}`, diffAll: '全部', diffOn: '开启', diffOff: '关闭',
    sortLabels: { 'x-asc': '横轴升序', 'x-desc': '横轴降序', 'y-desc': '指标降序', 'y-asc': '指标升序' },
  },
  en: {
    total: 'Total', avg: 'Average', peak: 'Peak', low: 'Lowest', top3Share: 'Top 3 share', trendDelta: 'Half-period shift',
    badgePeak: 'Peak', badgeLow: 'Low', badgeShare: 'Share', badgeCost: 'Cost driver', badgeTrend: 'Trend', badgeSecondary: 'Secondary',
    badgePrev: 'Prior', badgeYoy: 'YoY',
    prevLabel: 'vs prior period', yoyLabel: 'vs prior year',
    compNoData: (lbl, s, e) => `No comparable data ${lbl} (${s} to ${e}).`,
    compUp: (lbl, pct, prev) => `Up ${pct} ${lbl} (baseline ${prev}).`,
    compDown: (lbl, pct, prev) => `Down ${pct} ${lbl} (baseline ${prev}).`,
    compFlat: (lbl, prev) => `Essentially flat ${lbl} (baseline ${prev}).`,
    bucketNote: (cur, prev) => ` (${cur} vs ${prev} periods)`,
    diffOthers: 'Others', diffCompare: 'Compare', diffExclude: 'Exclude',
    compareLabels: { none: 'Off', previous_period: 'Prior period', yoy: 'Prior year' },
    headlineEmpty: 'Not enough numeric data points for an automated summary.',
    headlineCat: (_, metric, peak, val, share) =>
      share
        ? `${peak} leads ${metric} at ${val}; the top 3 account for ${share}.`
        : `${peak} leads ${metric} at ${val}.`,
    headlineTime: (metric, count, total, peak, peakVal) =>
      `Across ${count} periods, ${metric} totals ${total}, peaking on ${peak} (${peakVal}).`,
    headlineScatter: (count, m1, m2) =>
      `${count} valid points plot ${m1} against ${m2} to spot outliers quickly.`,
    headlineHeatmap: (count, metric) =>
      `${count} populated matrix cells highlight where ${metric} concentrates.`,
    findingPeak: (peak, pv, low, lv) => `High: ${peak} (${pv}) · Low: ${low} (${lv}).`,
    findingShare: (n, pct) => `Top ${n} items contribute ${pct} of the visible total.`,
    findingCost: (comp, pct, val) => `${comp} is the primary cost driver at ${pct} (${val}).`,
    findingTrendUp: pct => `Second-half average is up ${pct} vs the first half.`,
    findingTrendDown: pct => `Second-half average is down ${pct} vs the first half.`,
    findingTrendFlat: 'First-half and second-half averages are essentially flat.',
    findingSecondary: (metric, low, lv, high, hv) =>
      `${metric} spans ${lv} (${low}) to ${hv} (${high}).`,
    findingSecondaryFlat: (metric, val) =>
      `${metric} remains steady at ${val} across all visible items.`,
    diffX: 'X', diffGrain: 'Grain', diffY: 'Metrics', diffSeries: 'Group', diffChart: 'Chart',
    diffUnit: 'Unit', diffSort: 'Sort', diffTop: 'Limit', diffFilter: 'Filters', diffOnlyCosted: 'Costed only',
    diffTopN: n => `Top ${n}`, diffAll: 'All', diffOn: 'On', diffOff: 'Off',
    sortLabels: { 'x-asc': 'X asc', 'x-desc': 'X desc', 'y-desc': 'Metric desc', 'y-asc': 'Metric asc' },
  },
  it: {
    total: 'Totale', avg: 'Media', peak: 'Massimo', low: 'Minimo', top3Share: 'Quota primi 3', trendDelta: 'Variazione',
    badgePeak: 'Picco', badgeLow: 'Minimo', badgeShare: 'Quota', badgeCost: 'Voce chiave', badgeTrend: 'Trend', badgeSecondary: 'Secondario',
    badgePrev: 'Prec.', badgeYoy: 'Anno prec.',
    prevLabel: 'rispetto al periodo prec.', yoyLabel: "rispetto all'anno prec.",
    compNoData: (lbl, s, e) => `Nessun dato ${lbl} (${s} – ${e}).`,
    compUp: (lbl, pct, prev) => `In crescita del ${pct} ${lbl} (base ${prev}).`,
    compDown: (lbl, pct, prev) => `In calo del ${pct} ${lbl} (base ${prev}).`,
    compFlat: (lbl, prev) => `Sostanzialmente stabile ${lbl} (base ${prev}).`,
    bucketNote: (cur, prev) => ` (${cur} vs ${prev} periodi)`,
    diffOthers: 'Altri', diffCompare: 'Confronto', diffExclude: 'Escludi',
    compareLabels: { none: 'No', previous_period: 'Periodo prec.', yoy: 'Anno prec.' },
    headlineEmpty: 'Dati numerici insufficienti per generare una sintesi.',
    headlineCat: (_, metric, peak, val, share) =>
      share
        ? `${peak} guida ${metric} con ${val}; i primi 3 coprono il ${share}.`
        : `${peak} guida ${metric} con ${val}.`,
    headlineTime: (metric, count, total, peak, peakVal) =>
      `Su ${count} periodi, ${metric} totalizza ${total} con picco il ${peak} (${peakVal}).`,
    headlineScatter: (count, m1, m2) =>
      `${count} punti validi confrontano ${m1} e ${m2} per individuare anomalie.`,
    headlineHeatmap: (count, metric) =>
      `${count} celle valorizzate evidenziano la concentrazione di ${metric}.`,
    findingPeak: (peak, pv, low, lv) => `Massimo: ${peak} (${pv}) · Minimo: ${low} (${lv}).`,
    findingShare: (n, pct) => `I primi ${n} elementi generano il ${pct} del totale.`,
    findingCost: (comp, pct, val) => `${comp} è la voce principale: ${pct} (${val}).`,
    findingTrendUp: pct => `La seconda metà sale del ${pct} rispetto alla prima.`,
    findingTrendDown: pct => `La seconda metà cala del ${pct} rispetto alla prima.`,
    findingTrendFlat: 'Prima e seconda metà risultano sostanzialmente stabili.',
    findingSecondary: (metric, low, lv, high, hv) =>
      `${metric} varia da ${lv} (${low}) a ${hv} (${high}).`,
    findingSecondaryFlat: (metric, val) =>
      `${metric} rimane stabile a ${val} su tutti gli elementi visibili.`,
    diffX: 'Asse X', diffGrain: 'Intervallo', diffY: 'Metriche', diffSeries: 'Gruppo', diffChart: 'Grafico',
    diffUnit: 'Unità', diffSort: 'Ordine', diffTop: 'Limite', diffFilter: 'Filtri', diffOnlyCosted: 'Solo con costi',
    diffTopN: n => `Primi ${n}`, diffAll: 'Tutti', diffOn: 'Attivo', diffOff: 'Disattivo',
    sortLabels: { 'x-asc': 'X cresc.', 'x-desc': 'X decr.', 'y-desc': 'Metrica decr.', 'y-asc': 'Metrica cresc.' },
  },
};

function langOf(locale: string): Lang {
  if (locale.startsWith('en')) return 'en';
  if (locale.startsWith('it')) return 'it';
  return 'zh';
}

const fmtNum = (n: number, max = 2) => new Intl.NumberFormat(undefined, { maximumFractionDigits: max }).format(n);
const fmtPct = (n: number) => `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(n)}%`;

function numeric(raw: unknown): number | null {
  const val = raw && typeof raw === 'object' && 'value' in raw ? (raw as { value: unknown }).value : raw;
  return typeof val === 'number' && Number.isFinite(val) ? val : null;
}

function resolveUnit(metricId: string, spec: FactoryChartSpec, catalog: ExplorerCatalogData): string {
  const meta = catalog.metrics.find(m => m.id === metricId);
  if (meta?.unit) return meta.unit;
  if (metricId.endsWith('_rate')) return '%';
  if (spec.filters.unit && (meta?.unitSensitive ?? false)) return spec.filters.unit;
  return '';
}

function formatWithUnit(val: number, unit: string): string {
  if (unit === '¥') return `¥${fmtNum(val)}`;
  if (unit === '%') return `${fmtNum(val, 1)}%`;
  return unit ? `${fmtNum(val)} ${unit}` : fmtNum(val);
}

function labelMap(list: Array<{ id: string; label: string }>) {
  return Object.fromEntries(list.map(i => [i.id, i.label]));
}

export function buildExplorerAnalysis(
  data: ExplorerQueryData | undefined,
  spec: FactoryChartSpec | undefined,
  catalog: ExplorerCatalogData | undefined,
  locale: string,
): ExplorerAnalysis {
  const c = COPY[langOf(locale)];
  if (!data || data.status !== 'ok' || !data.echartsOption || !spec || !catalog) {
    return { kpis: [], headline: c.headlineEmpty, findings: [] };
  }
  const opt = data.echartsOption as {
    xAxis?: { data?: unknown[] } | Array<{ data?: unknown[] }>;
    series?: Array<{ name?: string; type?: string; data?: unknown[]; stack?: string; isComparison?: boolean }>;
  };
  const series = (opt.series ?? []).filter(s => !s.isComparison);
  if (!series.length) return { kpis: [], headline: c.headlineEmpty, findings: [] };

  const metricLabels = labelMap(catalog.metrics);
  const dimLabels = labelMap(catalog.dimensions);
  const primaryId = spec.y[0]?.metric ?? '';
  const primaryLabel = metricLabels[primaryId] || series[0]?.name || primaryId;
  const primaryUnit = resolveUnit(primaryId, spec, catalog);
  const isRate = primaryUnit === '%' || primaryId.endsWith('_rate');
  const chartType = spec.chartType === 'auto' ? (series[0]?.type ?? 'bar') : spec.chartType;

  if (chartType === 'scatter') {
    const rawPoints = (series[0]?.data ?? []) as Array<{
      name?: string; xValue?: string; value?: unknown[];
    }>;
    const pts = rawPoints.map((pt, index) => {
      const vals = Array.isArray(pt?.value) ? pt.value : [];
      const xv = typeof vals[0] === 'number' && Number.isFinite(vals[0]) ? vals[0] : null;
      const yv = typeof vals[1] === 'number' && Number.isFinite(vals[1]) ? vals[1] : null;
      if (xv == null || yv == null) return null;
      const lbl = String(pt?.name ?? pt?.xValue ?? '');
      const key = String(pt?.xValue ?? lbl);
      return { index, key, label: lbl || key, x: xv, y: yv };
    }).filter((p): p is { index: number; key: string; label: string; x: number; y: number } => p != null);
    const m1 = metricLabels[spec.y[0]?.metric ?? ''] || '';
    const m2 = metricLabels[spec.y[1]?.metric ?? ''] || '';
    const secUnit = resolveUnit(spec.y[1]?.metric ?? '', spec, catalog);
    const kpis: ExplorerKpiCard[] = [
      { id: 'samples', label: c.total, rawValue: pts.length, formattedValue: fmtNum(pts.length, 0), unit: '', subLabel: m1, tone: 'neutral' },
    ];
    const findings: ExplorerFinding[] = [];
    if (pts.length) {
      const peakX = [...pts].sort((a, b) => b.x - a.x)[0];
      const lowX = [...pts].sort((a, b) => a.x - b.x)[0];
      const sortedY = [...pts].sort((a, b) => a.y - b.y);
      const lowY = sortedY[0];
      const highY = sortedY[sortedY.length - 1];
      const yVaries = lowY.y !== highY.y;
      kpis.push({
        id: 'peak',
        label: c.peak,
        rawValue: peakX.x,
        formattedValue: formatWithUnit(peakX.x, primaryUnit),
        unit: primaryUnit,
        subLabel: peakX.label,
        tone: 'positive',
        xIndex: peakX.index,
        xKey: peakX.key,
        xLabel: peakX.label,
      });
      const focusLow = yVaries ? lowY : lowX;
      kpis.push({
        id: 'low',
        label: c.low,
        rawValue: yVaries ? focusLow.y : focusLow.x,
        formattedValue: formatWithUnit(yVaries ? focusLow.y : focusLow.x, yVaries ? secUnit : primaryUnit),
        unit: yVaries ? secUnit : primaryUnit,
        subLabel: focusLow.label,
        tone: 'warning',
        xIndex: focusLow.index,
        xKey: focusLow.key,
        xLabel: focusLow.label,
      });
      if (pts.length > 1) {
        findings.push({
          id: 'spread',
          kind: 'peak',
          badge: c.badgePeak,
          text: c.findingPeak(peakX.label, formatWithUnit(peakX.x, primaryUnit), lowX.label, formatWithUnit(lowX.x, primaryUnit)),
          xIndex: peakX.index,
          xKey: peakX.key,
          xLabel: peakX.label,
        });
        findings.push({
          id: 'secondary',
          kind: 'secondary',
          badge: c.badgeSecondary,
          text: yVaries
            ? c.findingSecondary(m2, lowY.label, formatWithUnit(lowY.y, secUnit), highY.label, formatWithUnit(highY.y, secUnit))
            : c.findingSecondaryFlat(m2, formatWithUnit(lowY.y, secUnit)),
          xIndex: lowY.index,
          xKey: lowY.key,
          xLabel: lowY.label,
        });
      }
    }
    return { kpis, headline: c.headlineScatter(pts.length || series.reduce((n, s) => n + (s.data?.length ?? 0), 0), m1, m2), findings };
  }
  if (chartType === 'heatmap') {
    const cells = series.flatMap(s => s.data ?? []) as Array<[number, number, number]>;
    const vals = cells.map(cell => cell[2]).filter(v => typeof v === 'number' && Number.isFinite(v));
    if (!vals.length) return { kpis: [], headline: c.headlineEmpty, findings: [] };
    const maxV = Math.max(...vals);
    const minV = Math.min(...vals);
    return {
      kpis: [
        { id: 'cells', label: c.total, rawValue: vals.length, formattedValue: fmtNum(vals.length, 0), unit: '', subLabel: primaryLabel, tone: 'neutral' },
        { id: 'peak', label: c.peak, rawValue: maxV, formattedValue: formatWithUnit(maxV, primaryUnit), unit: primaryUnit, subLabel: primaryLabel, tone: 'positive' },
        { id: 'low', label: c.low, rawValue: minV, formattedValue: formatWithUnit(minV, primaryUnit), unit: primaryUnit, subLabel: primaryLabel, tone: 'warning' },
      ],
      headline: c.headlineHeatmap(vals.length, primaryLabel),
      findings: [],
    };
  }

  const xAxisObj = Array.isArray(opt.xAxis) ? opt.xAxis[0] : opt.xAxis;
  const xLabels = (xAxisObj?.data ?? []).map(item =>
    item && typeof item === 'object' && 'value' in item ? String((item as { value: unknown }).value) : String(item ?? ''),
  );
  const xKeys = data.xKeys ?? xLabels;
  if (!xLabels.length) return { kpis: [], headline: c.headlineEmpty, findings: [] };

  // Build primary totals per x bucket (sum across stacked/cost components when applicable)
  const isStackedComponents = spec.seriesBy === 'cost_component';
  const primarySeriesList = isStackedComponents ? series : [series[0]];
  const bucketPoints = xLabels.map((lbl, i) => {
    const vals = primarySeriesList.map(s => numeric(s.data?.[i])).filter((v): v is number => v != null);
    const total = vals.length ? vals.reduce((a, b) => a + b, 0) : null;
    return { index: i, key: xKeys[i] ?? lbl, label: lbl, value: total };
  }).filter((p): p is { index: number; key: string; label: string; value: number } => p.value != null);

  if (!bucketPoints.length) return { kpis: [], headline: c.headlineEmpty, findings: [] };

  const sumVal = bucketPoints.reduce((a, p) => a + p.value, 0);
  const mainVal = isRate ? sumVal / bucketPoints.length : sumVal;
  const rankable = bucketPoints.filter(p => p.key !== '__others__');
  const rankingPool = rankable.length ? rankable : bucketPoints;
  const sortedDesc = [...rankingPool].sort((a, b) => b.value - a.value);
  const peak = sortedDesc[0];
  const low = sortedDesc[sortedDesc.length - 1];

  const kpis: ExplorerKpiCard[] = [
    {
      id: 'main',
      label: isRate ? c.avg : c.total,
      rawValue: mainVal,
      formattedValue: formatWithUnit(mainVal, primaryUnit),
      unit: primaryUnit,
      subLabel: primaryLabel,
      tone: 'neutral',
    },
    {
      id: 'peak',
      label: c.peak,
      rawValue: peak.value,
      formattedValue: formatWithUnit(peak.value, primaryUnit),
      unit: primaryUnit,
      subLabel: peak.label,
      tone: 'positive',
      xIndex: peak.index,
      xKey: peak.key,
      xLabel: peak.label,
    },
    {
      id: 'low',
      label: c.low,
      rawValue: low.value,
      formattedValue: formatWithUnit(low.value, primaryUnit),
      unit: primaryUnit,
      subLabel: low.label,
      tone: 'warning',
      xIndex: low.index,
      xKey: low.key,
      xLabel: low.label,
    },
  ];

  const findings: ExplorerFinding[] = [];
  if (bucketPoints.length > 1) {
    findings.push({
      id: 'spread',
      kind: 'peak',
      badge: c.badgePeak,
      text: c.findingPeak(peak.label, formatWithUnit(peak.value, primaryUnit), low.label, formatWithUnit(low.value, primaryUnit)),
      xIndex: peak.index,
      xKey: peak.key,
      xLabel: peak.label,
    });
  }

  let headline = '';
  const isTime = spec.x.dimension === 'date';
  if (!isTime && !isRate && sumVal > 0 && sortedDesc.length >= 3) {
    const topN = Math.min(3, sortedDesc.length);
    const sharePct = (sortedDesc.slice(0, topN).reduce((a, p) => a + p.value, 0) / sumVal) * 100;
    const shareText = fmtPct(sharePct);
    kpis.push({
      id: 'share',
      label: c.top3Share,
      rawValue: sharePct,
      formattedValue: shareText,
      unit: '%',
      subLabel: sortedDesc.slice(0, topN).map(p => p.label).slice(0, 2).join(', '),
      tone: sharePct >= 70 ? 'warning' : 'neutral',
    });
    findings.push({ id: 'share', kind: 'share', badge: c.badgeShare, text: c.findingShare(topN, shareText) });
    headline = c.headlineCat(dimLabels[spec.x.dimension] || spec.x.dimension, primaryLabel, peak.label, formatWithUnit(peak.value, primaryUnit), shareText);
  } else if (isTime) {
    headline = c.headlineTime(primaryLabel, bucketPoints.length, formatWithUnit(mainVal, primaryUnit), peak.label, formatWithUnit(peak.value, primaryUnit));
    if (bucketPoints.length >= 4) {
      const mid = Math.floor(bucketPoints.length / 2);
      const firstAvg = bucketPoints.slice(0, mid).reduce((a, p) => a + p.value, 0) / mid;
      const secondAvg = bucketPoints.slice(mid).reduce((a, p) => a + p.value, 0) / (bucketPoints.length - mid);
      if (firstAvg > 0) {
        const deltaPct = ((secondAvg - firstAvg) / firstAvg) * 100;
        kpis.push({
          id: 'trend',
          label: c.trendDelta,
          rawValue: deltaPct,
          formattedValue: `${deltaPct > 0 ? '+' : ''}${fmtPct(deltaPct)}`,
          unit: '%',
          subLabel: `${bucketPoints[0].label} → ${bucketPoints[bucketPoints.length - 1].label}`,
          tone: deltaPct > 2 ? 'positive' : deltaPct < -2 ? 'warning' : 'neutral',
        });
        findings.push({
          id: 'trend',
          kind: 'trend',
          badge: c.badgeTrend,
          text: deltaPct > 2 ? c.findingTrendUp(fmtPct(Math.abs(deltaPct)))
            : deltaPct < -2 ? c.findingTrendDown(fmtPct(Math.abs(deltaPct)))
              : c.findingTrendFlat,
        });
      }
    }
  } else {
    headline = c.headlineCat(dimLabels[spec.x.dimension] || spec.x.dimension, primaryLabel, peak.label, formatWithUnit(peak.value, primaryUnit));
  }

  // Dominant cost component share when stacked by cost_component
  if (isStackedComponents && sumVal > 0) {
    const comps = series.map(s => {
      const total = (s.data ?? []).reduce<number>((a, d) => a + (numeric(d) ?? 0), 0);
      return { name: s.name || '', total };
    }).sort((a, b) => b.total - a.total);
    if (comps[0] && comps[0].total > 0) {
      findings.push({
        id: 'cost-driver',
        kind: 'cost',
        badge: c.badgeCost,
        text: c.findingCost(comps[0].name, fmtPct((comps[0].total / sumVal) * 100), formatWithUnit(comps[0].total, primaryUnit)),
      });
    }
  }

  // Secondary metric summary for multi-metric charts (e.g., combo yield/defect rate)
  if (!isStackedComponents && series.length > 1 && spec.y.length > 1) {
    const secId = spec.y[1].metric;
    const secLabel = metricLabels[secId] || series[1].name || secId;
    const secUnit = resolveUnit(secId, spec, catalog);
    const secPoints = xLabels.map((lbl, i) => ({
      index: i, key: xKeys[i] ?? lbl, label: lbl, value: numeric(series[1].data?.[i]),
    })).filter((p): p is { index: number; key: string; label: string; value: number } => p.value != null);
    if (secPoints.length >= 2) {
      const secSorted = [...secPoints].sort((a, b) => a.value - b.value);
      const secLow = secSorted[0];
      const secHigh = secSorted[secSorted.length - 1];
      const lowFmt = formatWithUnit(secLow.value, secUnit);
      const highFmt = formatWithUnit(secHigh.value, secUnit);
      findings.push({
        id: 'secondary',
        kind: 'secondary',
        badge: c.badgeSecondary,
        text: lowFmt === highFmt
          ? c.findingSecondaryFlat(secLabel, lowFmt)
          : c.findingSecondary(secLabel, secLow.label, lowFmt, secHigh.label, highFmt),
        xIndex: secLow.index,
        xKey: secLow.key,
        xLabel: secLow.label,
      });
    }
  }

  // Period comparison overlay finding + KPI override when backend returned comparison summary
  if (data.comparison && data.comparison.mode !== 'none') {
    const comp = data.comparison;
    const isYoy = comp.mode === 'yoy';
    const badge = isYoy ? c.badgeYoy : c.badgePrev;
    const lbl = isYoy ? c.yoyLabel : c.prevLabel;
    const bucketSuffix = (
      comp.currentBuckets != null
      && comp.previousBuckets != null
      && comp.currentBuckets !== comp.previousBuckets
    ) ? c.bucketNote(comp.currentBuckets, comp.previousBuckets) : '';
    if (!comp.hasData || comp.previousTotal == null) {
      findings.unshift({ id: 'comparison', kind: 'comparison', badge, text: c.compNoData(lbl, comp.startDate, comp.endDate) });
    } else if (comp.deltaPct != null) {
      const prevText = formatWithUnit(comp.previousTotal, primaryUnit);
      const compText = (comp.deltaPct > 0.5 ? c.compUp(lbl, fmtPct(Math.abs(comp.deltaPct)), prevText)
        : comp.deltaPct < -0.5 ? c.compDown(lbl, fmtPct(Math.abs(comp.deltaPct)), prevText)
          : c.compFlat(lbl, prevText)) + bucketSuffix;
      findings.unshift({ id: 'comparison', kind: 'comparison', badge, text: compText });
      const compKpi: ExplorerKpiCard = {
        id: 'comparison',
        label: badge,
        rawValue: comp.deltaPct,
        formattedValue: `${comp.deltaPct > 0 ? '+' : ''}${fmtPct(comp.deltaPct)}`,
        unit: '%',
        subLabel: `${comp.startDate} → ${comp.endDate}${bucketSuffix}`,
        tone: comp.deltaPct > 0.5 ? 'positive' : comp.deltaPct < -0.5 ? 'warning' : 'neutral',
      };
      const trendIdx = kpis.findIndex(k => k.id === 'trend');
      if (trendIdx >= 0) kpis[trendIdx] = compKpi;
      else kpis.push(compKpi);
    }
  }

  return { kpis: kpis.slice(0, 4), headline, findings: findings.slice(0, 4) };
}

export function describeSpecDiff(
  prev: FactoryChartSpec,
  next: FactoryChartSpec,
  catalog: ExplorerCatalogData,
  locale: string,
): ExplorerDiffPill[] {
  const c = COPY[langOf(locale)];
  const dims = labelMap(catalog.dimensions);
  const grains = labelMap(catalog.timeGrains);
  const metrics = labelMap(catalog.metrics);
  const series = labelMap(catalog.seriesBy);
  const charts = labelMap(catalog.chartTypes);
  const pills: ExplorerDiffPill[] = [];

  if (prev.x.dimension !== next.x.dimension) {
    pills.push({ key: 'x', label: `${c.diffX} → ${dims[next.x.dimension] || next.x.dimension}` });
  }
  if (next.x.dimension === 'date' && prev.x.timeGrain !== next.x.timeGrain) {
    pills.push({ key: 'grain', label: `${c.diffGrain} → ${grains[next.x.timeGrain] || next.x.timeGrain}` });
  }
  const prevY = prev.y.map(i => i.metric).join(',');
  const nextY = next.y.map(i => i.metric).join(',');
  if (prevY !== nextY) {
    pills.push({ key: 'y', label: `${c.diffY} → ${next.y.map(i => metrics[i.metric] || i.metric).join(' + ')}` });
  }
  if (prev.seriesBy !== next.seriesBy) {
    pills.push({ key: 'series', label: `${c.diffSeries} → ${series[next.seriesBy] || next.seriesBy}` });
  }
  if (prev.chartType !== next.chartType) {
    pills.push({ key: 'chart', label: `${c.diffChart} → ${charts[next.chartType] || next.chartType}` });
  }
  if ((prev.filters.unit ?? null) !== (next.filters.unit ?? null)) {
    pills.push({ key: 'unit', label: `${c.diffUnit} → ${next.filters.unit || c.diffAll}` });
  }
  const prevSort = `${prev.sort.by === 'x' ? 'x' : 'y'}-${prev.sort.order}`;
  const nextSort = `${next.sort.by === 'x' ? 'x' : 'y'}-${next.sort.order}`;
  if (prevSort !== nextSort) {
    pills.push({ key: 'sort', label: `${c.diffSort} → ${c.sortLabels[nextSort] || nextSort}` });
  }
  if ((prev.topN ?? null) !== (next.topN ?? null)) {
    pills.push({ key: 'topN', label: `${c.diffTop} → ${next.topN ? c.diffTopN(next.topN) : c.diffAll}` });
  }
  if (Boolean(prev.filters.onlyCosted) !== Boolean(next.filters.onlyCosted)) {
    pills.push({ key: 'onlyCosted', label: `${c.diffOnlyCosted} → ${next.filters.onlyCosted ? c.diffOn : c.diffOff}` });
  }
  const prevProds = (prev.filters.productTypeIds ?? []).join(',');
  const nextProds = (next.filters.productTypeIds ?? []).join(',');
  if (prevProds !== nextProds) {
    pills.push({ key: 'products', label: `${c.diffFilter} → ${next.filters.productTypeIds?.length || c.diffAll}` });
  }
  const prevEx = (prev.filters.excludeProductTypeIds ?? []).join(',') + '|' + (prev.filters.excludeProcessNames ?? []).join(',');
  const nextEx = (next.filters.excludeProductTypeIds ?? []).join(',') + '|' + (next.filters.excludeProcessNames ?? []).join(',');
  if (prevEx !== nextEx) {
    const count = (next.filters.excludeProductTypeIds?.length ?? 0) + (next.filters.excludeProcessNames?.length ?? 0);
    pills.push({ key: 'exclude', label: `${c.diffExclude} → ${count || c.diffOff}` });
  }
  if (Boolean(prev.includeOthers) !== Boolean(next.includeOthers)) {
    pills.push({ key: 'includeOthers', label: `${c.diffOthers} → ${next.includeOthers ? c.diffOn : c.diffOff}` });
  }
  if ((prev.compareMode ?? 'none') !== (next.compareMode ?? 'none')) {
    const mode = next.compareMode ?? 'none';
    pills.push({ key: 'compareMode', label: `${c.diffCompare} → ${c.compareLabels[mode] || mode}` });
  }
  return pills;
}

export function formatExecutiveBrief(analysis: ExplorerAnalysis, title?: string): string {
  const lines: string[] = [];
  if (title) lines.push(title);
  if (analysis.headline) lines.push(analysis.headline);
  if (analysis.kpis.length) {
    lines.push(analysis.kpis.map(k => `${k.label}: ${k.formattedValue}${k.subLabel ? ` (${k.subLabel})` : ''}`).join(' | '));
  }
  for (const f of analysis.findings) {
    lines.push(`- [${f.badge}] ${f.text}`);
  }
  return lines.join('\n');
}

const STORY_COPY: Record<Lang, {
  badgePeak: string; badgeRunnerUp: string; badgeLow: string; badgeOverview: string;
  catPeak: (lbl: string, val: string, mult?: string, share?: string) => string;
  catSecond: (lbl: string, val: string, pctOfTop: string) => string;
  catLow: (lbl: string, val: string, pctOfAvg?: string) => string;
  timePeak: (lbl: string, val: string, mult?: string) => string;
  timeLow: (lbl: string, val: string, pctOfAvg?: string) => string;
  scatterPeak: (lbl: string, xVal: string, yVal: string) => string;
  scatterLow: (lbl: string, xVal: string, yVal: string) => string;
}> = {
  zh: {
    badgePeak: '榜首', badgeRunnerUp: '次席对比', badgeLow: '低谷关注', badgeOverview: '整体分布',
    catPeak: (lbl, val, mult, share) => {
      const extras = [mult ? `为均值的 ${mult} 倍` : '', share ? `占当前总量 ${share}` : ''].filter(Boolean).join('，');
      return `「${lbl}」以 ${val} 居首${extras ? `，${extras}` : ''}。`;
    },
    catSecond: (lbl, val, pct) => `第二名「${lbl}」${val}，相当于榜首的 ${pct}。`,
    catLow: (lbl, val, pct) => `最低为「${lbl}」${val}${pct ? `（仅为均值的 ${pct}）` : ''}，建议重点排查原因。`,
    timePeak: (lbl, val, mult) => `${lbl} 达到峰值 ${val}${mult ? `，为期间均值的 ${mult} 倍` : ''}。`,
    timeLow: (lbl, val, pct) => `${lbl} 处于低谷 ${val}${pct ? `（为期间均值的 ${pct}）` : ''}，可核对当日排产。`,
    scatterPeak: (lbl, x, y) => `头部标杆「${lbl}」：横轴 ${x}，纵轴 ${y}。`,
    scatterLow: (lbl, x, y) => `重点关注「${lbl}」：横轴 ${x}，纵轴 ${y}。`,
  },
  en: {
    badgePeak: 'Leader', badgeRunnerUp: '#2 Gap', badgeLow: 'Lowest', badgeOverview: 'Overview',
    catPeak: (lbl, val, mult, share) => {
      const extras = [mult ? `${mult}× the average` : '', share ? `${share} of total` : ''].filter(Boolean).join(', ');
      return `${lbl} leads at ${val}${extras ? ` (${extras})` : ''}.`;
    },
    catSecond: (lbl, val, pct) => `#2 ${lbl} is ${val}, ${pct} of the leader.`,
    catLow: (lbl, val, pct) => `Lowest: ${lbl} at ${val}${pct ? ` (${pct} of avg)` : ''} — worth checking.`,
    timePeak: (lbl, val, mult) => `${lbl} peaked at ${val}${mult ? ` (${mult}× the period average)` : ''}.`,
    timeLow: (lbl, val, pct) => `${lbl} dipped to ${val}${pct ? ` (${pct} of average)` : ''}.`,
    scatterPeak: (lbl, x, y) => `Top point ${lbl}: X ${x}, Y ${y}.`,
    scatterLow: (lbl, x, y) => `Watchpoint ${lbl}: X ${x}, Y ${y}.`,
  },
  it: {
    badgePeak: 'Leader', badgeRunnerUp: '2° posto', badgeLow: 'Minimo', badgeOverview: 'Panoramica',
    catPeak: (lbl, val, mult, share) => {
      const extras = [mult ? `${mult}× la media` : '', share ? `${share} del totale` : ''].filter(Boolean).join(', ');
      return `${lbl} guida con ${val}${extras ? ` (${extras})` : ''}.`;
    },
    catSecond: (lbl, val, pct) => `2° posto: ${lbl} con ${val} (${pct} del leader).`,
    catLow: (lbl, val, pct) => `Minimo: ${lbl} con ${val}${pct ? ` (${pct} della media)` : ''} — da verificare.`,
    timePeak: (lbl, val, mult) => `Picco il ${lbl}: ${val}${mult ? ` (${mult}× la media)` : ''}.`,
    timeLow: (lbl, val, pct) => `Minimo il ${lbl}: ${val}${pct ? ` (${pct} della media)` : ''}.`,
    scatterPeak: (lbl, x, y) => `Punto guida ${lbl}: X ${x}, Y ${y}.`,
    scatterLow: (lbl, x, y) => `Attenzione a ${lbl}: X ${x}, Y ${y}.`,
  },
};

export function buildExplorerStoryBeats(
  data: ExplorerQueryData | undefined,
  analysis: ExplorerAnalysis,
  spec: FactoryChartSpec | undefined,
  catalog: ExplorerCatalogData | undefined,
  locale: string,
): ExplorerStoryBeat[] {
  if (!data || data.status !== 'ok' || !data.echartsOption || !spec || !catalog) return [];
  const sc = STORY_COPY[langOf(locale)];
  const opt = data.echartsOption as {
    xAxis?: { data?: unknown[] } | Array<{ data?: unknown[] }>;
    series?: Array<{ type?: string; data?: unknown[]; isComparison?: boolean }>;
  };
  const series = (opt.series ?? []).filter(s => !s.isComparison);
  if (!series.length) return [];

  const primaryId = spec.y[0]?.metric ?? '';
  const primaryUnit = resolveUnit(primaryId, spec, catalog);
  const isRate = primaryUnit === '%' || primaryId.endsWith('_rate');
  const chartType = spec.chartType === 'auto' ? (series[0]?.type ?? 'bar') : spec.chartType;
  const beats: ExplorerStoryBeat[] = [];

  if (chartType === 'scatter') {
    const secUnit = resolveUnit(spec.y[1]?.metric ?? '', spec, catalog);
    const rawPts = (series[0]?.data ?? []) as Array<{ name?: string; xValue?: string; value?: unknown[] }>;
    const peakKpi = analysis.kpis.find(k => k.id === 'peak');
    const lowKpi = analysis.kpis.find(k => k.id === 'low');
    if (peakKpi?.xIndex != null && Array.isArray(rawPts[peakKpi.xIndex]?.value)) {
      const vals = rawPts[peakKpi.xIndex].value as number[];
      beats.push({
        id: 'peak',
        badge: sc.badgePeak,
        caption: sc.scatterPeak(peakKpi.subLabel, formatWithUnit(vals[0], primaryUnit), formatWithUnit(vals[1], secUnit)),
        xIndex: peakKpi.xIndex,
        storyId: 'peak',
      });
    }
    if (lowKpi?.xIndex != null && lowKpi.xIndex !== peakKpi?.xIndex && Array.isArray(rawPts[lowKpi.xIndex]?.value)) {
      const vals = rawPts[lowKpi.xIndex].value as number[];
      beats.push({
        id: 'low',
        badge: sc.badgeLow,
        caption: sc.scatterLow(lowKpi.subLabel, formatWithUnit(vals[0], primaryUnit), formatWithUnit(vals[1], secUnit)),
        xIndex: lowKpi.xIndex,
        storyId: 'low',
      });
    }
    if (analysis.headline) {
      beats.push({ id: 'overview', badge: sc.badgeOverview, caption: analysis.headline });
    }
    for (const f of analysis.findings) {
      if (beats.length >= 5) break;
      if (f.kind === 'secondary') {
        beats.push({ id: f.id, badge: f.badge, caption: f.text, xIndex: f.xIndex, storyId: f.id });
      }
    }
    return beats.slice(0, 5);
  }

  if (chartType === 'heatmap') return [];

  const xAxisObj = Array.isArray(opt.xAxis) ? opt.xAxis[0] : opt.xAxis;
  const xLabels = (xAxisObj?.data ?? []).map(item =>
    item && typeof item === 'object' && 'value' in item ? String((item as { value: unknown }).value) : String(item ?? ''),
  );
  const xKeys = data.xKeys ?? xLabels;
  const primarySeriesList = spec.seriesBy === 'cost_component' ? series : [series[0]];
  const points = xLabels.map((lbl, i) => {
    const vals = primarySeriesList.map(s => numeric(s.data?.[i])).filter((v): v is number => v != null);
    return vals.length ? { index: i, key: xKeys[i] ?? lbl, label: lbl, value: vals.reduce((a, b) => a + b, 0) } : null;
  }).filter((p): p is { index: number; key: string; label: string; value: number } => p != null);

  if (!points.length) return [];

  const totalAll = points.reduce((a, p) => a + p.value, 0);
  const pool = points.filter(p => p.key !== '__others__');
  const rankPool = pool.length ? pool : points;
  const avg = rankPool.reduce((a, p) => a + p.value, 0) / rankPool.length;
  const sorted = [...rankPool].sort((a, b) => b.value - a.value);
  const peak = sorted[0];
  const second = sorted[1];
  const low = sorted[sorted.length - 1];
  const isTime = spec.x.dimension === 'date';

  const multStr = avg > 0 && peak.value > 0 ? new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(peak.value / avg) : undefined;
  const lowPctStr = avg > 0 ? fmtPct((low.value / avg) * 100) : undefined;
  const shareStr = !isRate && totalAll > 0 ? fmtPct((peak.value / totalAll) * 100) : undefined;

  if (isTime) {
    beats.push({
      id: 'peak',
      badge: sc.badgePeak,
      caption: sc.timePeak(peak.label, formatWithUnit(peak.value, primaryUnit), multStr),
      xIndex: peak.index,
      storyId: 'peak',
    });
    if (low.index !== peak.index) {
      beats.push({
        id: 'low',
        badge: sc.badgeLow,
        caption: sc.timeLow(low.label, formatWithUnit(low.value, primaryUnit), lowPctStr),
        xIndex: low.index,
        storyId: 'low',
      });
    }
  } else {
    beats.push({
      id: 'peak',
      badge: sc.badgePeak,
      caption: sc.catPeak(peak.label, formatWithUnit(peak.value, primaryUnit), multStr, shareStr),
      xIndex: peak.index,
      storyId: 'peak',
    });
    if (second && sorted.length >= 3 && peak.value > 0) {
      beats.push({
        id: 'runner-up',
        badge: sc.badgeRunnerUp,
        caption: sc.catSecond(second.label, formatWithUnit(second.value, primaryUnit), fmtPct((second.value / peak.value) * 100)),
        xIndex: second.index,
      });
    }
    if (low.index !== peak.index) {
      beats.push({
        id: 'low',
        badge: sc.badgeLow,
        caption: sc.catLow(low.label, formatWithUnit(low.value, primaryUnit), lowPctStr),
        xIndex: low.index,
        storyId: 'low',
      });
    }
  }

  for (const f of analysis.findings) {
    if (beats.length >= 5) break;
    if (f.id === 'spread') continue;
    beats.push({ id: f.id, badge: f.badge, caption: f.text, xIndex: f.xIndex, storyId: f.id });
  }
  return beats.slice(0, 5);
}
