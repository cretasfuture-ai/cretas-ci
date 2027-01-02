import { describe, expect, it, vi } from 'vitest';
import { pythonFetch, PYTHON_LLM_TIMEOUT_MS } from './common';
import {
  aiEditFactoryExplorer, drilldownFactoryExplorer, getFactoryExplorerCatalog, queryFactoryExplorer,
  type FactoryChartSpec,
} from './factoryExplorer';

vi.mock('./common', () => ({ pythonFetch: vi.fn(), PYTHON_LLM_TIMEOUT_MS: 300000 }));
const root = '/api/smartbi/factory/explorer';
const factoryId = 'F /&';
const spec: FactoryChartSpec = {
  version: 1,
  dataset: 'native_production', x: { dimension: 'date', timeGrain: 'week' },
  y: [{ metric: 'output', axis: 'left', seriesType: 'auto' }], seriesBy: 'none', chartType: 'bar',
  filters: { unit: 'kg', productTypeIds: ['A'], processNames: [], onlyCosted: false },
  sort: { by: 'x', order: 'asc' }, topN: null,
};

describe('factory explorer wire contract', () => {
  it('encodes tenant and dates and omits an unspecified dataset', () => {
    const dates = { factoryId, startDate: '2026-01-01', endDate: '2026-01-31' };
    const url = root + '/catalog?factory_id=F+%2F%26&startDate=2026-01-01&endDate=2026-01-31';
    getFactoryExplorerCatalog(dates);
    expect(pythonFetch).toHaveBeenLastCalledWith(url, { method: 'GET' });
    getFactoryExplorerCatalog({ ...dates, dataset: spec.dataset });
    expect(pythonFetch).toHaveBeenLastCalledWith(url + '&dataset=native_production', { method: 'GET' });
  });

  it('posts the complete spec including nulls', () => {
    queryFactoryExplorer({ factoryId, spec });
    expect(pythonFetch).toHaveBeenLastCalledWith(root + '/query', {
      method: 'POST', body: JSON.stringify({ factoryId, spec }),
    });
  });

  it('uses the model timeout and sends currentSpec with locale', () => {
    const body = { factoryId, currentSpec: spec, instruction: 'Top 5', locale: 'it-IT' };
    aiEditFactoryExplorer(body);
    expect(pythonFetch).toHaveBeenLastCalledWith(root + '/ai-edit', {
      method: 'POST', body: JSON.stringify(body), timeoutMs: PYTHON_LLM_TIMEOUT_MS,
    });
  });

  it.each([undefined, null, 'Line 1'])('serializes the raw drilldown bucket and series %s', seriesValue => {
    drilldownFactoryExplorer({ factoryId, spec, xValue: '2026-W01', seriesValue });
    expect(pythonFetch).toHaveBeenLastCalledWith(root + '/drilldown', {
      method: 'POST', body: JSON.stringify({ factoryId, spec, xValue: '2026-W01', seriesValue }),
    });
  });
});
