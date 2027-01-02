import { pythonFetch, PYTHON_LLM_TIMEOUT_MS } from './common';

export type ExplorerDatasetKind = 'production' | 'cost';
export type ExplorerAxis = 'left' | 'right';
export interface ExplorerOption { id: string; label: string }
export interface ExplorerMetric extends ExplorerOption {
  format: 'qty' | 'money' | 'percent' | 'count';
  defaultAxis: ExplorerAxis;
  requiresPrice: boolean;
  unitSensitive: boolean;
}
export interface FactoryChartSpec {
  dataset: string;
  x: { dimension: string; timeGrain?: string | null };
  y: Array<{ metric: string; axis: ExplorerAxis }>;
  seriesBy: string;
  chartType: string;
  filters: {
    startDate?: string;
    endDate?: string;
    unit?: string | null;
    productTypeIds?: string[];
    processNames?: string[];
    onlyCosted?: boolean;
  };
  sort: { by: string; direction: 'asc' | 'desc' };
  topN: number | null;
}

export type ExplorerPatch = Partial<Omit<FactoryChartSpec, 'x' | 'sort'>> & {
  x?: Partial<FactoryChartSpec['x']>;
  sort?: Partial<FactoryChartSpec['sort']>;
};
export interface ExplorerCatalogData {
  dataset: string;
  datasets: Array<ExplorerOption & { kind: ExplorerDatasetKind }>;
  dimensions: Array<ExplorerOption & { supportsTimeGrain?: boolean }>;
  metrics: ExplorerMetric[];
  seriesByOptions: ExplorerOption[];
  chartTypes: ExplorerOption[];
  timeGrains: ExplorerOption[];
  units: Array<{ value: string; label: string; count: number }>;
  products: ExplorerOption[];
  processes: ExplorerOption[];
  presets: Array<ExplorerOption & { description?: string; spec: FactoryChartSpec }>;
  defaultSpec: FactoryChartSpec;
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
export interface ExplorerQueryData extends ExplorerTable {
  status: 'ok' | 'empty' | 'needs_action' | 'forbidden';
  code?: string | null;
  message: string;
  resolvedSpec: FactoryChartSpec;
  echartsOption: Record<string, unknown> | null;
  xKeys: string[];
  coverage?: ExplorerCoverage | null;
  suggestedActions: Array<ExplorerOption & { patch: ExplorerPatch }>;
}
export interface ExplorerAiEditData {
  patch: ExplorerPatch;
  summary: string;
  unsupportedReason: string | null;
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
  factoryId: string; currentSpec: FactoryChartSpec; instruction: string; locale?: string;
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
