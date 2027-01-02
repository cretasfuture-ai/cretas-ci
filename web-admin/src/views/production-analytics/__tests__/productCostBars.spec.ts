import { expect, it } from 'vitest';
import { groupCostBars, orderCostBars, visibleCosts, visibleProducts } from '../productCostBars';
import type { CostStructureData, ProductCostCompareData } from '@/api/smartbi/factoryGold';

const row = { productName: 'A', totalCost: 10, rawMaterialCost: 4, laborCost: 3, seasoningCost: 2, packagingCost: 1 };
const group = { productName: 'A', unit: 'kg', sumMaterialCost: 4, sumLaborCost: 3 };
it('adds orders by name before sorting and limiting, excluding incomplete rows', () => {
  const others = Array.from({ length: 12 }, (_, i) => ({ ...row, productName: String(i), rawMaterialCost: i, totalCost: i + 6 }));
  const bars = orderCostBars([...others, row, row, { ...row, seasoningCost: null }, { ...row, totalCost: null }]);
  expect(bars).toHaveLength(10);
  expect(bars[0]).toMatchObject({ label: 'A', values: [8, 6, 4, 2] });
  expect(bars[9].label).toBe('3');
});

it('keeps zero distinct from missing costs and ranks groups by the sum', () => {
  expect(groupCostBars([{ ...group, sumMaterialCost: null }])).toEqual([]);
  expect(groupCostBars([{ ...group, sumMaterialCost: 0 }])[0].values).toEqual([0, 3]);
  const bars = groupCostBars(Array.from({ length: 13 }, (_, i) => ({ ...group, sumLaborCost: i })));
  expect(bars).toHaveLength(10);
  expect(bars[0].values).toEqual([4, 12]);
});

it.each([{ priceMasked: true }, { secretMasked: true }, { costScope: { status: 'UNAVAILABLE' } },
  { processSecret: { hiddenFields: ['totalCost'] } }, { processSecret: { visibility: 'TOTALS_ONLY' } },
])('excludes marked costs even when the payload carries numbers: %j', marker => {
  expect(orderCostBars([{ ...row, ...marker }])).toEqual([]);
  expect(groupCostBars([{ ...group, ...marker }])).toEqual([]);
  const product = { ...marker, totalCost: 99, costPerUnit: 33, totalMaterialCost: 16 };
  expect(visibleProducts({ products: [product] } as unknown as ProductCostCompareData)[0])
    .toMatchObject({ totalCost: null, costPerUnit: null, totalMaterialCost: null });
  const data = { rows: [product], summary: { totalCost: 99, batchCount: 2 } } as unknown as CostStructureData;
  expect(visibleCosts(data)).toMatchObject({ rows: [{ totalCost: null }], summary: { totalCost: null, batchCount: 2 } });
});
