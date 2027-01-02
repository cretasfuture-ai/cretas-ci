import { describe, expect, it, vi } from 'vitest';
import { getFactoryCostStructure, getFactoryYieldTrend } from '../factoryGold';
import { pythonFetch } from '../common';

vi.mock('../common', () => ({ pythonFetch: vi.fn(), PYTHON_LLM_TIMEOUT_MS: 300000 }));

describe.each([getFactoryCostStructure, getFactoryYieldTrend])('%s product query', read => {
  it.each([
    { ids: undefined, expected: {} },
    { ids: [], expected: {} },
    { ids: ['', '  '], expected: {} },
    { ids: ['', 'a', 'a'], expected: { productTypeId: 'a', productTypeIds: 'a' } },
    { ids: ['a', 'b+c', '', 'a'], expected: { productTypeIds: 'a,b+c' } },
    { ids: ['a'], single: 'x', expected: { productTypeId: 'x', productTypeIds: 'a' } },
  ])('serializes $ids', async ({ ids, single, expected }) => {
    await read({ factoryId: 'F', startDate: '2026-01-01', productTypeId: single, productTypeIds: ids });
    const url = new URL(vi.mocked(pythonFetch).mock.lastCall![0], 'https://fixture.invalid');
    expect(Object.fromEntries(url.searchParams)).toEqual({ factory_id: 'F', startDate: '2026-01-01', ...expected });
  });
});
