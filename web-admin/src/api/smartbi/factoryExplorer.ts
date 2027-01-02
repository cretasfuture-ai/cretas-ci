import { pythonFetch, PYTHON_LLM_TIMEOUT_MS } from './common';

export type ExplorerDatasetKind = 'production' | 'cost';
export type ExplorerAxis = 'auto' | 'left' | 'right';
export type ExplorerSeriesType = 'auto' | 'bar' | 'line';
export type ExplorerCompareMode = 'none' | 'previous_period' | 'yoy';
export type ExplorerFocusTarget = 'none' | 'peak' | 'low' | 'others';
export interface ExplorerViewOptions {
  horizontal?: boolean;
  showDataLabels?: boolean;
  showMeanLine?: boolean;
  enableZoom?: boolean;
  percentStack?: boolean;
  showPareto?: boolean;
  targetLine?: number | null;
  targetLabel?: string | null;
}
export interface ExplorerDriverItem {
  key: string;
  label: string;
  value: number;
  sharePct: number | null;
}
export interface ExplorerDriverGroup {
  dimension: string;
  label: string;
  filterable: boolean;
  items: ExplorerDriverItem[];
}
export interface ExplorerExplainData {
  status: 'ok' | 'empty' | 'forbidden' | 'needs_action';
  message?: string;
  xValue?: string;
  metric?: string;
  metricLabel?: string;
  unit?: string;
  bucketValue?: number | null;
  overallAverage?: number | null;
  ratioToAverage?: number | null;
  shareOfTotalPct?: number | null;
  rowCount?: number;
  headline?: string;
  drivers?: ExplorerDriverGroup[];
  costScope?: ExplorerCostScope | null;
}
export interface ExplorerSharedView {
  id: string;
  name: string;
  spec: FactoryChartSpec;
  viewOptions?: ExplorerViewOptions;
  shared?: boolean;
  createdAt: number;
}
export interface ExplorerHistoryTurn {
  role: 'user' | 'assistant';
  text: string;
}
export interface ExplorerOption { id: string; label: string }
export interface ExplorerMetric extends ExplorerOption {
  requiresPrice: boolean;
  unitSensitive: boolean;
  unit: string;
}
export interface FactoryChartSpec {
  version: number;
  dataset: string;
  x: { dimension: string; timeGrain: string };
  y: Array<{ metric: string; axis: ExplorerAxis; seriesType: ExplorerSeriesType }>;
  seriesBy: string;
  chartType: string;
  filters: {
    startDate?: string | null;
    endDate?: string | null;
    unit?: string | null;
    productTypeIds: string[];
    excludeProductTypeIds?: string[];
    processNames: string[];
    excludeProcessNames?: string[];
    onlyCosted: boolean;
  };
  sort: { by: string; order: 'asc' | 'desc' };
  topN: number | null;
  includeOthers?: boolean;
  compareMode?: ExplorerCompareMode;
}

export type ExplorerPatch = Partial<Omit<FactoryChartSpec, 'x' | 'filters' | 'sort' | 'y'>> & {
  x?: Partial<FactoryChartSpec['x']>;
  filters?: Partial<FactoryChartSpec['filters']>;
  sort?: Partial<FactoryChartSpec['sort']>;
  y?: Array<{ metric: string; axis?: ExplorerAxis; seriesType?: ExplorerSeriesType }>;
};
export interface ExplorerCatalogData {
  dataset: string;
  locale: string;
  canViewPrice: boolean;
  datasets: ExplorerOption[];
  dimensions: ExplorerOption[];
  metrics: ExplorerMetric[];
  seriesBy: ExplorerOption[];
  chartTypes: ExplorerOption[];
  timeGrains: ExplorerOption[];
  units: Array<{ unit: string; rowCount: number }>;
  products: Array<{ code: string; name: string; rowCount?: number }>;
  processes: string[];
  presets: Array<ExplorerOption & { spec: FactoryChartSpec }>;
  defaultSpec: FactoryChartSpec;
  costScope?: ExplorerCostScope | null;
}
export interface ExplorerComparisonSummary {
  mode: ExplorerCompareMode;
  startDate: string;
  endDate: string;
  hasData: boolean;
  currentTotal: number | null;
  previousTotal: number | null;
  deltaPct: number | null;
  currentBuckets?: number;
  previousBuckets?: number;
}
export interface ExplorerCoverage {
  totalRows?: number;
  validRows?: number;
  excludedUncosted?: number;
  note?: string;
}
export interface ExplorerCostScope { status: string; note?: string; reason?: string }
export interface ExplorerTable {
  columns: Array<{ key: string; label: string; format?: string }>;
  rows: Array<Record<string, unknown>>;
  costScope?: ExplorerCostScope | null;
}
export interface ExplorerQueryData {
  status: 'ok' | 'empty' | 'needs_action' | 'forbidden';
  code?: string | null;
  message?: string;
  resolvedSpec?: FactoryChartSpec;
  echartsOption?: Record<string, unknown> | null;
  xKeys?: string[];
  seriesKeys?: Array<string | null>;
  costScope?: ExplorerCostScope | null;
  comparison?: ExplorerComparisonSummary | null;
  suggestedActions?: Array<ExplorerOption & { patch: ExplorerPatch }>;
  columns?: Array<{ key: string; label: string; format?: string }>;
  rows?: Array<Record<string, unknown>>;
  coverage?: ExplorerCoverage | null;
}
export interface ExplorerAiEditData {
  mode?: 'edit' | 'answer';
  patch: ExplorerPatch;
  viewPatch?: ExplorerViewOptions;
  summary: string;
  unsupportedReason: string | null;
  focus?: ExplorerFocusTarget;
  focusKey?: string | null;
  result: ExplorerQueryData | null;
}
export interface ExplorerDrilldownData extends ExplorerTable {
  totalCount: number;
  truncated: boolean;
}
export interface ExplorerResponse<T> { success: boolean; data: T | null; message: string }

const root = '/api/smartbi/factory/explorer';

export function getFactoryExplorerCatalog(args: {
  factoryId: string; startDate: string; endDate: string; dataset?: string;
}) {
  const params = new URLSearchParams({
    factory_id: args.factoryId, startDate: args.startDate, endDate: args.endDate,
  });
  if (args.dataset) params.set('dataset', args.dataset);
  return pythonFetch<ExplorerResponse<ExplorerCatalogData>>(`${root}/catalog?${params}`, { method: 'GET' });
}

export function queryFactoryExplorer(args: { factoryId: string; spec: FactoryChartSpec }) {
  return pythonFetch<ExplorerResponse<ExplorerQueryData>>(root + '/query', {
    method: 'POST', body: JSON.stringify(args),
  });
}

export function aiEditFactoryExplorer(args: {
  factoryId: string;
  currentSpec: FactoryChartSpec;
  instruction: string;
  locale?: string;
  history?: ExplorerHistoryTurn[];
  viewOptions?: ExplorerViewOptions;
}) {
  return pythonFetch<ExplorerResponse<ExplorerAiEditData>>(root + '/ai-edit', {
    method: 'POST', body: JSON.stringify(args), timeoutMs: PYTHON_LLM_TIMEOUT_MS,
  });
}

export function drilldownFactoryExplorer(args: {
  factoryId: string; spec: FactoryChartSpec; xValue: string; seriesValue?: string | null;
}) {
  return pythonFetch<ExplorerResponse<ExplorerDrilldownData>>(root + '/drilldown', {
    method: 'POST', body: JSON.stringify(args),
  });
}

export function explainFactoryExplorer(args: {
  factoryId: string; spec: FactoryChartSpec; xValue: string; seriesValue?: string | null;
}) {
  return pythonFetch<ExplorerResponse<ExplorerExplainData>>(root + '/explain', {
    method: 'POST', body: JSON.stringify(args),
  });
}

export function listFactoryExplorerViews(args: { factoryId: string; dataset: string }) {
  const params = new URLSearchParams({ factory_id: args.factoryId, dataset: args.dataset });
  return pythonFetch<ExplorerResponse<ExplorerSharedView[]>>(`${root}/views?${params}`, { method: 'GET' });
}

export function saveFactoryExplorerView(args: {
  factoryId: string;
  dataset: string;
  name: string;
  spec: FactoryChartSpec;
  viewOptions?: ExplorerViewOptions;
}) {
  return pythonFetch<ExplorerResponse<ExplorerSharedView[]>>(root + '/views', {
    method: 'POST', body: JSON.stringify(args),
  });
}

export function deleteFactoryExplorerView(args: { factoryId: string; dataset: string; id: string }) {
  const params = new URLSearchParams({ factory_id: args.factoryId, dataset: args.dataset });
  return pythonFetch<ExplorerResponse<ExplorerSharedView[]>>(`${root}/views/${encodeURIComponent(args.id)}?${params}`, {
    method: 'DELETE',
  });
}
