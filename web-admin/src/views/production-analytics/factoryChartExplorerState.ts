import type {
  ExplorerCatalogData, ExplorerOption, ExplorerPatch, FactoryChartSpec,
} from '@/api/smartbi/factoryExplorer';

export function applySpecPatch(base: FactoryChartSpec, patch: ExplorerPatch): FactoryChartSpec {
  return {
    ...base, ...patch,
    x: { ...base.x, ...patch.x },
    filters: { ...base.filters, ...patch.filters },
    sort: { ...base.sort, ...patch.sort },
    y: (patch.y ?? base.y).map(item => ({
      metric: item.metric,
      axis: item.axis ?? 'auto',
      seriesType: item.seriesType ?? 'auto',
    })),
  };
}

// Object key order is immaterial, but the first metric determines the sort.
function canonical(value: unknown) {
  return JSON.stringify(value, (_, item) =>
    item && typeof item === 'object' && !Array.isArray(item)
      ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]]))
      : item);
}

export function pushSpecHistory(history: FactoryChartSpec[], spec: FactoryChartSpec, limit = 15): FactoryChartSpec[] {
  if (limit <= 0) return [];
  if (canonical(history.at(-1)) === canonical(spec)) return history.slice(-limit);
  const snapshot: FactoryChartSpec = JSON.parse(JSON.stringify(spec));
  return [...history, snapshot].slice(-limit);
}

function controls(spec: FactoryChartSpec) {
  const { dataset, x, y, seriesBy, chartType, filters, sort, topN } = spec;
  const { unit, productTypeIds, processNames, onlyCosted } = filters;
  return {
    dataset, x: x.dimension, timeGrain: x.timeGrain, y, seriesBy, chartType, unit,
    sort, topN, productTypeIds, processNames, onlyCosted,
  };
}
export type ExplorerControl = keyof ReturnType<typeof controls>;

export function diffChangedControls(prev: FactoryChartSpec, next: FactoryChartSpec): ExplorerControl[] {
  const before = controls(prev);
  const after = controls(next);
  return (Object.keys(before) as ExplorerControl[]).filter(key => canonical(before[key]) !== canonical(after[key]));
}

export function sanitizeSpecForCatalog(spec: FactoryChartSpec, catalog: ExplorerCatalogData): FactoryChartSpec {
  const defaults = catalog.defaultSpec;
  const valid = (list: ExplorerOption[], id?: string | null) => list.some(item => item.id === id);
  const choose = (list: ExplorerOption[], value: string, fallback: string) =>
    valid(list, value) ? value : valid(list, fallback) ? fallback : list[0]?.id ?? fallback;
  const dimension = choose(catalog.dimensions, spec.x.dimension, defaults.x.dimension);
  const x = { ...spec.x, dimension };
  if (dimension === 'date' && catalog.timeGrains.length) {
    x.timeGrain = choose(catalog.timeGrains, x.timeGrain || 'day', defaults.x.timeGrain || 'day');
  } else if (!x.timeGrain) {
    x.timeGrain = defaults.x.timeGrain || 'day';
  }
  const y = spec.y.filter(item => valid(catalog.metrics, item.metric)).slice(0, 3);
  if (!y.length) y.push(...defaults.y.filter(item => valid(catalog.metrics, item.metric)).slice(0, 3));
  const first = catalog.metrics[0];
  if (!y.length && first) y.push({ metric: first.id, axis: 'auto', seriesType: 'auto' });
  const filters = {
    ...spec.filters,
    productTypeIds: (spec.filters.productTypeIds ?? []).filter(id => catalog.products.some(p => p.code === id)),
    processNames: (spec.filters.processNames ?? []).filter(id => catalog.processes.includes(id)),
    onlyCosted: catalog.dataset !== spec.dataset ? defaults.filters.onlyCosted : Boolean(spec.filters.onlyCosted),
  };
  if (filters.unit != null && !catalog.units.some(unit => unit.unit === filters.unit)) filters.unit = null;
  const by = spec.sort.by;
  const sort = by === 'x' || by === 'y' || y.some(item => item.metric === by)
    ? spec.sort : { by: 'x', order: 'asc' as const };
  return applySpecPatch(spec, {
    version: 1,
    dataset: catalog.dataset, x, y, filters, sort,
    seriesBy: choose(catalog.seriesBy, spec.seriesBy, defaults.seriesBy),
    chartType: choose(catalog.chartTypes, spec.chartType, defaults.chartType),
  });
}
