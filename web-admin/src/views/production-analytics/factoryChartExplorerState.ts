import type {
  ExplorerCatalogData, ExplorerCompareMode, ExplorerOption, ExplorerPatch, FactoryChartSpec,
} from '@/api/smartbi/factoryExplorer';

export const OTHERS_KEY = '__others__';

export function applySpecPatch(base: FactoryChartSpec, patch: ExplorerPatch): FactoryChartSpec {
  const filters = { ...base.filters, ...patch.filters };
  return {
    ...base, ...patch,
    x: { ...base.x, ...patch.x },
    filters: {
      ...filters,
      productTypeIds: filters.productTypeIds ?? [],
      excludeProductTypeIds: filters.excludeProductTypeIds ?? [],
      processNames: filters.processNames ?? [],
      excludeProcessNames: filters.excludeProcessNames ?? [],
      onlyCosted: Boolean(filters.onlyCosted),
    },
    sort: { ...base.sort, ...patch.sort },
    includeOthers: patch.includeOthers ?? base.includeOthers ?? false,
    compareMode: patch.compareMode ?? base.compareMode ?? 'none',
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
  const { dataset, x, y, seriesBy, chartType, filters, sort, topN, includeOthers, compareMode } = spec;
  const { unit, productTypeIds, excludeProductTypeIds, processNames, excludeProcessNames, onlyCosted } = filters;
  return {
    dataset, x: x.dimension, timeGrain: x.timeGrain, y, seriesBy, chartType, unit,
    sort, topN, includeOthers: Boolean(includeOthers), compareMode: compareMode ?? 'none',
    productTypeIds, excludeProductTypeIds: excludeProductTypeIds ?? [],
    processNames, excludeProcessNames: excludeProcessNames ?? [], onlyCosted,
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
  const allowedProductCodes = new Set(catalog.products.map(p => p.code));
  const allowedProcesses = new Set(catalog.processes);
  const filters = {
    ...spec.filters,
    productTypeIds: (spec.filters.productTypeIds ?? []).filter(id => allowedProductCodes.has(id)),
    excludeProductTypeIds: (spec.filters.excludeProductTypeIds ?? []).filter(id => allowedProductCodes.has(id)),
    processNames: (spec.filters.processNames ?? []).filter(id => allowedProcesses.has(id)),
    excludeProcessNames: (spec.filters.excludeProcessNames ?? []).filter(id => allowedProcesses.has(id)),
    onlyCosted: catalog.dataset !== spec.dataset ? defaults.filters.onlyCosted : Boolean(spec.filters.onlyCosted),
  };
  if (filters.unit != null && !catalog.units.some(unit => unit.unit === filters.unit)) filters.unit = null;
  const by = spec.sort.by;
  const sort = by === 'x' || by === 'y' || y.some(item => item.metric === by)
    ? spec.sort : { by: 'x', order: 'asc' as const };
  const compareMode: ExplorerCompareMode =
    spec.compareMode === 'previous_period' || spec.compareMode === 'yoy' ? spec.compareMode : 'none';
  return applySpecPatch(spec, {
    version: 1,
    dataset: catalog.dataset, x, y, filters, sort,
    seriesBy: choose(catalog.seriesBy, spec.seriesBy, defaults.seriesBy),
    chartType: choose(catalog.chartTypes, spec.chartType, defaults.chartType),
    includeOthers: Boolean(spec.includeOthers),
    compareMode,
  });
}

const COST_COMPONENTS = new Set(['material_cost', 'labor_cost', 'equipment_cost', 'other_cost']);

/**
 * Show Me intelligent chart-type switching: auto-completes missing metrics or
 * splits so switching chart types lands on a valid, meaningful view immediately.
 */
export function smartChartTypePatch(
  spec: FactoryChartSpec,
  nextChartType: string,
  catalog: ExplorerCatalogData,
): ExplorerPatch {
  const patch: ExplorerPatch = { chartType: nextChartType };
  const metricIds = catalog.metrics.map(m => m.id);
  const hasMetric = (id: string) => metricIds.includes(id);
  const hasSeries = (id: string) => catalog.seriesBy.some(s => s.id === id);
  const isRate = (id: string) => id.endsWith('_rate');
  const selected = spec.y.map(item => item.metric);

  if (nextChartType === 'scatter') {
    if (spec.seriesBy === 'cost_component') patch.seriesBy = 'none';
    if (spec.includeOthers) patch.includeOthers = false;
    if (spec.compareMode && spec.compareMode !== 'none') patch.compareMode = 'none';
    if (spec.y.length < 2) {
      const preferred = ['weighted_yield_rate', 'defect_rate', 'unit_cost', ...metricIds]
        .find(id => hasMetric(id) && !selected.includes(id));
      if (preferred) {
        patch.y = [...spec.y, { metric: preferred, axis: 'auto', seriesType: 'auto' }];
      }
    }
    if (spec.x.dimension === 'date' && catalog.dimensions.some(d => d.id === 'product')) {
      patch.x = { dimension: 'product' };
    }
    return patch;
  }

  if (nextChartType === 'heatmap') {
    if (spec.y.length > 1) {
      patch.y = [spec.y[0]];
      if (spec.sort.by !== 'x' && spec.sort.by !== 'y' && spec.sort.by !== spec.y[0].metric) {
        patch.sort = { by: 'x', order: 'asc' };
      }
    }
    if (spec.seriesBy === 'none') {
      const fallback = spec.x.dimension === 'date' ? 'product' : 'month';
      patch.seriesBy = hasSeries(fallback) ? fallback : catalog.seriesBy.find(s => s.id !== 'none')?.id ?? 'none';
    }
    if (spec.includeOthers) patch.includeOthers = false;
    if (spec.compareMode && spec.compareMode !== 'none') patch.compareMode = 'none';
    return patch;
  }

  if (nextChartType === 'stacked_bar') {
    const canStackAsIs = !selected.some(m => isRate(m) || m === 'unit_cost') && (
      spec.seriesBy !== 'none'
      || selected.length === 1
      || selected.every(m => COST_COMPONENTS.has(m))
      || (selected.length === 2 && selected.includes('good_qty') && selected.includes('defect_qty'))
    );
    if (!canStackAsIs) {
      if (hasSeries('cost_component') && hasMetric('total_cost')) {
        patch.seriesBy = 'cost_component';
        patch.y = [{ metric: 'total_cost', axis: 'auto', seriesType: 'auto' }];
        patch.sort = { by: 'x', order: 'asc' };
      } else {
        const additive = selected.find(m => !isRate(m) && m !== 'unit_cost')
          ?? metricIds.find(m => !isRate(m) && m !== 'unit_cost');
        if (additive) {
          patch.y = [{ metric: additive, axis: 'auto', seriesType: 'auto' }];
          if (spec.seriesBy === 'cost_component') patch.seriesBy = 'none';
          if (spec.sort.by !== 'x' && spec.sort.by !== 'y' && spec.sort.by !== additive) {
            patch.sort = { by: 'x', order: 'asc' };
          }
        }
      }
    }
    return patch;
  }

  // Switching away from cost_component-restricted views or non-date views cleanly
  if (nextChartType !== 'bar' && nextChartType !== 'line' && nextChartType !== 'combo') {
    if (spec.compareMode && spec.compareMode !== 'none') patch.compareMode = 'none';
  }
  return patch;
}
