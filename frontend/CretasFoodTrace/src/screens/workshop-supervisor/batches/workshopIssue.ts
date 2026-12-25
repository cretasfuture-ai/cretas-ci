import type { IssueIngredient, MaterialConsumption } from '../../../services/api/materialConsumptionApiClient';
import { canonicalUnit } from '../../../utils/packagingUnitConversion';

export interface IssueLine {
  materialTypeId: string;
  materialName: string;
  unit: string;
  planned: number | null;
  consumed: number;
  remaining: number | null;
}

const WEIGHT_FACTOR_TO_BASE: Record<string, number> = {
  g: 1,
  kg: 1000,
  t: 1_000_000,
  ton: 1_000_000,
};

const VOLUME_FACTOR_TO_BASE: Record<string, number> = {
  ml: 1,
  l: 1000,
  毫升: 1,
  升: 1000,
};

function normalizeMetricUnit(unit: string): string {
  const c = canonicalUnit(unit);
  if (c === '吨') return 't';
  if (c === 'ton') return 't';
  if (c === '升') return 'l';
  if (c === '毫升') return 'ml';
  return c;
}

/**
 * Returns compatible metric units for the unit switcher (only weight/volume SI families;
 * count units like pc/box/bag keep only their own unit to avoid fabricating conversions).
 */
export function getCompatibleUnits(unit: string): string[] {
  const norm = normalizeMetricUnit(unit);
  if (WEIGHT_FACTOR_TO_BASE[norm] != null) {
    return ['g', 'kg', 't'];
  }
  if (VOLUME_FACTOR_TO_BASE[norm] != null) {
    return ['ml', 'L'];
  }
  return [unit];
}

/**
 * Converts a quantity between compatible metric units (SI exact factors).
 * Returns null when units belong to different families or are not convertible.
 */
export function convertQuantity(quantity: number, fromUnit: string, toUnit: string): number | null {
  if (!Number.isFinite(quantity)) return null;
  if (fromUnit === toUnit) return quantity;
  const fromNorm = normalizeMetricUnit(fromUnit);
  const toNorm = normalizeMetricUnit(toUnit);
  if (fromNorm === toNorm) return quantity;

  const fromWeight = WEIGHT_FACTOR_TO_BASE[fromNorm];
  const toWeight = WEIGHT_FACTOR_TO_BASE[toNorm];
  if (fromWeight != null && toWeight != null) {
    return Number(((quantity * fromWeight) / toWeight).toFixed(6));
  }

  const fromVol = VOLUME_FACTOR_TO_BASE[fromNorm];
  const toVol = VOLUME_FACTOR_TO_BASE[toNorm];
  if (fromVol != null && toVol != null) {
    return Number(((quantity * fromVol) / toVol).toFixed(6));
  }

  return null;
}

/** Display formatting without trailing zeros or scientific notation. */
export function formatConvertedQty(value: number): string {
  if (!Number.isFinite(value)) return '—';
  return value.toFixed(6).replace(/\.?0+$/, '');
}

type Actual = Pick<MaterialConsumption, 'quantity' | 'materialTypeId' | 'unit'>;
const rounded = (value: number) => Number(value.toFixed(8));

export function mergeIssueLines(items: IssueIngredient[], units: number, actuals: Actual[]): IssueLine[] {
  const rows = new Map<string, IssueLine>();
  for (const { materialTypeId, materialName, unit, standardQuantity } of items) {
    if (!materialTypeId) continue;
    const key = JSON.stringify([materialTypeId, unit]);
    const prior = rows.get(key);
    const planned = standardQuantity == null || units <= 0 || prior?.planned === null
      ? null : rounded((prior?.planned ?? 0) + standardQuantity * units);
    rows.set(key, { materialTypeId, materialName, unit, planned, consumed: 0, remaining: null });
  }
  for (const actual of actuals) {
    const row = rows.get(JSON.stringify([actual.materialTypeId, actual.unit]));
    if (row) row.consumed = rounded(row.consumed + actual.quantity);
  }
  return Array.from(rows.values(), row => ({
    ...row, remaining: row.planned == null ? null : Math.max(0, rounded(row.planned - row.consumed)),
  }));
}

interface StockLot {
  id: string;
  batchNumber: string;
  materialTypeId: string;
  status: string;
  quantityUnit?: string;
  currentQuantity?: number;
  remainingQuantity?: number;
  expireDate?: string | null;
}

export function availableLots(lots: StockLot[], line: Pick<IssueLine, 'materialTypeId' | 'unit'>, today: string) {
  // Keep MaterialBatchRepository.findAvailableBatchesFEFO order, including undated lots.
  return lots.map(lot => ({ ...lot, available: lot.currentQuantity ?? lot.remainingQuantity ?? 0 }))
    .filter(lot => lot.id && lot.materialTypeId === line.materialTypeId && lot.quantityUnit === line.unit
      && lot.status.toUpperCase() === 'AVAILABLE' && lot.available > 0
      && (!lot.expireDate || lot.expireDate >= today));
}
