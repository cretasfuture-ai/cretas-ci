import type { CostStructureData, CostVisibility, ProductCostCompareData, ProductCostItem } from '@/api/smartbi/factoryGold';
import { isProcessSecretRow } from '@/utils/processSecretField';

export interface ProductBar {
  label: string;
  values: number[];
}

export function hiddenCost(row: unknown): boolean {
  if (!row || typeof row !== 'object') return false;
  const { priceMasked, secretMasked, costScope } = row as CostVisibility;
  return !!(priceMasked || secretMasked || isProcessSecretRow(row)
    || (costScope && !['FULL', 'ALLOWED_PRODUCTS_ONLY'].includes(costScope.status)));
}

const withheld: Pick<ProductCostItem, 'totalCost' | 'totalMaterialCost' | 'totalLaborCost'
  | 'totalEquipmentCost' | 'totalOtherCost'> = {
  totalCost: null, totalMaterialCost: null, totalLaborCost: null, totalEquipmentCost: null, totalOtherCost: null,
};

// Scrub once, before the table, KPIs, tooltips and either period's insights consume the data.
export function visibleCosts(data: CostStructureData | null): CostStructureData | null {
  if (!data) return null;
  const blocked = hiddenCost(data);
  const rows = data.rows.map(row => blocked || hiddenCost(row) ? { ...row, ...withheld } : row);
  const hideSummary = blocked || hiddenCost(data.summary) || data.rows.some(hiddenCost);
  return { ...data, rows, summary: hideSummary ? { ...data.summary, ...withheld } : data.summary } as CostStructureData;
}

export function visibleProducts(data: ProductCostCompareData | null) {
  return (data?.products ?? []).map<ProductCostItem>(p => hiddenCost(data) || hiddenCost(p)
    ? { ...p, ...withheld, costPerUnit: null } : p);
}

interface OrderCosts extends CostVisibility {
  productName?: string;
  rawMaterialCost?: number | null;
  laborCost?: number | null;
  seasoningCost?: number | null;
  packagingCost?: number | null;
  totalCost?: number | null;
}

interface GroupCosts extends CostVisibility {
  productName: string;
  unit: string;
  eligibleCount?: number;
  sumMaterialCost: number | null;
  sumLaborCost: number | null;
}

export function orderCostBars(rows: readonly OrderCosts[]): ProductBar[] {
  const sums = new Map<string, ProductBar & { total: number }>();
  for (const row of rows) {
    const label = row.productName?.trim();
    const parts = [row.rawMaterialCost, row.laborCost, row.seasoningCost, row.packagingCost];
    if (!label || hiddenCost(row) || row.totalCost == null || !Number.isFinite(row.totalCost)
      || !parts.every((n): n is number => Number.isFinite(n))) continue;
    const bar = sums.get(label) ?? { label, total: 0, values: [0, 0, 0, 0] };
    bar.total += row.totalCost;
    parts.forEach((v, i) => { bar.values[i] += v; });
    sums.set(label, bar);
  }
  return [...sums.values()].sort((a, b) => b.total - a.total).slice(0, 10);
}

export function groupCostBars(groups: readonly GroupCosts[]): ProductBar[] {
  return groups.flatMap(g => {
    const { sumMaterialCost: material, sumLaborCost: labor } = g;
    if (hiddenCost(g) || g.eligibleCount === 0 || material == null || labor == null || !Number.isFinite(material + labor)) return [];
    return [{ label: g.unit ? g.productName + ' (' + g.unit + ')' : g.productName,
      values: [material, labor], total: material + labor }];
  }).sort((a, b) => b.total - a.total).slice(0, 10);
}
