export type AllocationErrorCode =
  | 'NEGATIVE_FREIGHT'
  | 'NEGATIVE_MISC'
  | 'NEGATIVE_WEIGHT'
  | 'ZERO_TOTAL_WEIGHT';

export interface AllocationLineInput {
  itemId: number | string;
  weightKg: number | string | null | undefined;
  quantity?: number | string | null;
  quantityToPriceFactor?: number | string | null;
  lineAmount?: number | string | null;
}

export interface AllocationLineResult {
  itemId: number | string;
  weightKg: number | null;
  allocatedFreightCost: number;
  allocatedMiscCost: number;
  allocatedCostTotal: number;
  landedUnitCost: number | null;
}

export interface AllocationPreviewResult {
  freightCost: number;
  miscCost: number;
  allocatedCostTotal: number;
  allocatedSum: number;
  totalWeightKg: number;
  balanced: boolean;
  absorberItemId: number | string | null;
  errorCode: AllocationErrorCode | null;
  lines: AllocationLineResult[];
}

const HUNDRED = 100n;
const TEN_THOUSAND = 10000n;
const ONE_TRILLION = 10n ** 12n;

function toFiniteNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

/**
 * Parse a decimal string/number into a scaled BigInt rounded HALF_UP.
 * Avoids IEEE-754 rounding drift when mirroring backend BigDecimal logic.
 */
function toScaledBigInt(value: unknown, scale: number): bigint | null {
  const num = toFiniteNumber(value);
  if (num === null) return null;
  const factor = 10n ** BigInt(scale);
  const raw = num.toFixed(scale + 8);
  const negative = raw.startsWith('-');
  const abs = negative ? raw.slice(1) : raw;
  const [intPart, fracPart = ''] = abs.split('.');
  const padded = fracPart.padEnd(scale + 1, '0');
  const kept = padded.slice(0, scale);
  const nextDigit = Number(padded[scale] ?? '0');
  let scaled = BigInt(intPart) * factor + BigInt(kept || '0');
  if (nextDigit >= 5) {
    scaled += 1n;
  }
  return negative ? -scaled : scaled;
}

function fromScaledBigInt(value: bigint, scale: number): number {
  const factor = 10 ** scale;
  return Number(value) / factor;
}

function roundHalfUpDiv(numerator: bigint, denominator: bigint): bigint {
  if (denominator === 0n) return 0n;
  const negative = (numerator < 0n) !== (denominator < 0n);
  const absNum = numerator < 0n ? -numerator : numerator;
  const absDen = denominator < 0n ? -denominator : denominator;
  const quotient = absNum / absDen;
  const remainder = absNum % absDen;
  const rounded = remainder * 2n >= absDen ? quotient + 1n : quotient;
  return negative ? -rounded : rounded;
}

function compareIdsAsc(a: number | string, b: number | string): number {
  const aNum = Number(a);
  const bNum = Number(b);
  if (Number.isFinite(aNum) && Number.isFinite(bNum) && String(a).trim() !== '' && String(b).trim() !== '') {
    if (aNum < bNum) return -1;
    if (aNum > bNum) return 1;
    return 0;
  }
  const aStr = String(a);
  const bStr = String(b);
  if (aStr < bStr) return -1;
  if (aStr > bStr) return 1;
  return 0;
}

/**
 * Unit-to-kg prefill for explicit mass units ONLY (`kg`, `g`, `t`).
 * Never guesses conversion ratios for count/packaging units such as 箱/件/袋.
 */
export function prefillWeightKg(quantity: unknown, unit: unknown): number | null {
  const qty = toFiniteNumber(quantity);
  if (qty === null || qty <= 0) return null;
  const normalizedUnit = String(unit ?? '').trim().toLowerCase();
  let kg: number | null = null;
  if (normalizedUnit === 'kg') {
    kg = qty;
  } else if (normalizedUnit === 'g') {
    kg = qty / 1000;
  } else if (normalizedUnit === 't') {
    kg = qty * 1000;
  }
  if (kg === null) return null;
  const scaled = toScaledBigInt(kg, 4);
  return scaled === null ? null : fromScaledBigInt(scaled, 4);
}

function allocateCentsByWeight(
  amountCents: bigint,
  positiveEntries: Array<{ itemId: number | string; weightScaled: bigint }>,
  totalWeightScaled: bigint,
  absorberIdx: number,
): bigint[] {
  const n = positiveEntries.length;
  const result = new Array<bigint>(n).fill(0n);
  if (amountCents === 0n) return result;

  let othersSum = 0n;
  for (let i = 0; i < n; i++) {
    if (i === absorberIdx) continue;
    const share = roundHalfUpDiv(amountCents * positiveEntries[i].weightScaled, totalWeightScaled);
    result[i] = share;
    othersSum += share;
  }
  const absorberShare = amountCents - othersSum;
  if (absorberShare >= 0n) {
    result[absorberIdx] = absorberShare;
    return result;
  }

  // Fallback: floor to cents + largest-fractional-remainder distribution
  let floorSum = 0n;
  const remainders = new Array<bigint>(n).fill(0n);
  const order = new Array<number>(n);
  for (let i = 0; i < n; i++) {
    const num = amountCents * positiveEntries[i].weightScaled;
    const exact = (num * ONE_TRILLION) / totalWeightScaled;
    const floored = exact / ONE_TRILLION;
    result[i] = floored;
    floorSum += floored;
    remainders[i] = exact - floored * ONE_TRILLION;
    order[i] = i;
  }
  const remainingCents = Number(amountCents - floorSum);
  order.sort((i, j) => {
    if (remainders[j] !== remainders[i]) return remainders[j] > remainders[i] ? 1 : -1;
    if (positiveEntries[j].weightScaled !== positiveEntries[i].weightScaled) {
      return positiveEntries[j].weightScaled > positiveEntries[i].weightScaled ? 1 : -1;
    }
    return compareIdsAsc(positiveEntries[j].itemId, positiveEntries[i].itemId);
  });
  for (let k = 0; k < remainingCents && k < n; k++) {
    result[order[k]] += 1n;
  }
  return result;
}

function computeLandedUnitCost(
  line: AllocationLineInput,
  lineAllocatedCents: bigint,
): number | null {
  const lineAmountCents = toScaledBigInt(line.lineAmount, 2);
  const qty = toFiniteNumber(line.quantity);
  if (lineAmountCents === null || qty === null || qty <= 0) return null;
  const rawFactor = toFiniteNumber(line.quantityToPriceFactor);
  const factor = rawFactor !== null && rawFactor > 0 ? rawFactor : 1;
  const effectiveQty = qty * factor;
  if (!Number.isFinite(effectiveQty) || effectiveQty <= 0) return null;
  const totalAmountYuan = fromScaledBigInt(lineAmountCents + lineAllocatedCents, 2);
  const landedScaled = toScaledBigInt(totalAmountYuan / effectiveQty, 4);
  return landedScaled === null ? null : fromScaledBigInt(landedScaled, 4);
}

/**
 * Compute deterministic weight-based purchase order cost allocation preview
 * mirroring backend PurchaseServiceImpl.allocateOrderCosts.
 */
export function calculateWeightAllocation(
  freightInput: unknown,
  miscInput: unknown,
  items: AllocationLineInput[],
): AllocationPreviewResult {
  const freightCentsRaw = toScaledBigInt(freightInput ?? 0, 2) ?? 0n;
  const miscCentsRaw = toScaledBigInt(miscInput ?? 0, 2) ?? 0n;

  const emptyLines = (): AllocationLineResult[] =>
    items.map((item): AllocationLineResult => ({
      itemId: item.itemId,
      weightKg: toFiniteNumber(item.weightKg),
      allocatedFreightCost: 0,
      allocatedMiscCost: 0,
      allocatedCostTotal: 0,
      landedUnitCost: null,
    }));

  if (freightCentsRaw < 0n) {
    return {
      freightCost: fromScaledBigInt(freightCentsRaw, 2),
      miscCost: fromScaledBigInt(miscCentsRaw, 2),
      allocatedCostTotal: 0,
      allocatedSum: 0,
      totalWeightKg: 0,
      balanced: false,
      absorberItemId: null,
      errorCode: 'NEGATIVE_FREIGHT',
      lines: emptyLines(),
    };
  }
  if (miscCentsRaw < 0n) {
    return {
      freightCost: fromScaledBigInt(freightCentsRaw, 2),
      miscCost: fromScaledBigInt(miscCentsRaw, 2),
      allocatedCostTotal: 0,
      allocatedSum: 0,
      totalWeightKg: 0,
      balanced: false,
      absorberItemId: null,
      errorCode: 'NEGATIVE_MISC',
      lines: emptyLines(),
    };
  }

  const parsedWeights = new Map<number | string, bigint | null>();
  let totalWeightScaled = 0n;
  for (const item of items) {
    const wScaled = item.weightKg === null || item.weightKg === undefined || item.weightKg === ''
      ? null
      : toScaledBigInt(item.weightKg, 4);
    if (wScaled !== null && wScaled < 0n) {
      return {
        freightCost: fromScaledBigInt(freightCentsRaw, 2),
        miscCost: fromScaledBigInt(miscCentsRaw, 2),
        allocatedCostTotal: fromScaledBigInt(freightCentsRaw + miscCentsRaw, 2),
        allocatedSum: 0,
        totalWeightKg: 0,
        balanced: false,
        absorberItemId: null,
        errorCode: 'NEGATIVE_WEIGHT',
        lines: emptyLines(),
      };
    }
    parsedWeights.set(item.itemId, wScaled);
    if (wScaled !== null && wScaled > 0n) {
      totalWeightScaled += wScaled;
    }
  }

  const totalExtraCents = freightCentsRaw + miscCentsRaw;
  if (totalExtraCents === 0n) {
    return {
      freightCost: 0,
      miscCost: 0,
      allocatedCostTotal: 0,
      allocatedSum: 0,
      totalWeightKg: Number(totalWeightScaled) / Number(TEN_THOUSAND),
      balanced: true,
      absorberItemId: null,
      errorCode: null,
      lines: items.map((item): AllocationLineResult => {
        const w = parsedWeights.get(item.itemId) ?? null;
        return {
          itemId: item.itemId,
          weightKg: w === null ? null : fromScaledBigInt(w, 4),
          allocatedFreightCost: 0,
          allocatedMiscCost: 0,
          allocatedCostTotal: 0,
          landedUnitCost: null,
        };
      }),
    };
  }

  const positiveEntries = items
    .map((item) => ({
      itemId: item.itemId,
      weightScaled: parsedWeights.get(item.itemId) ?? 0n,
    }))
    .filter((entry) => entry.weightScaled > 0n)
    .sort((a, b) => compareIdsAsc(a.itemId, b.itemId));

  if (positiveEntries.length === 0 || totalWeightScaled <= 0n) {
    return {
      freightCost: fromScaledBigInt(freightCentsRaw, 2),
      miscCost: fromScaledBigInt(miscCentsRaw, 2),
      allocatedCostTotal: fromScaledBigInt(totalExtraCents, 2),
      allocatedSum: 0,
      totalWeightKg: 0,
      balanced: false,
      absorberItemId: null,
      errorCode: 'ZERO_TOTAL_WEIGHT',
      lines: emptyLines(),
    };
  }

  let absorberIdx = 0;
  for (let i = 1; i < positiveEntries.length; i++) {
    const candidate = positiveEntries[i];
    const current = positiveEntries[absorberIdx];
    if (
      candidate.weightScaled > current.weightScaled
      || (candidate.weightScaled === current.weightScaled && compareIdsAsc(candidate.itemId, current.itemId) > 0)
    ) {
      absorberIdx = i;
    }
  }

  const freightShares = allocateCentsByWeight(freightCentsRaw, positiveEntries, totalWeightScaled, absorberIdx);
  const miscShares = allocateCentsByWeight(miscCentsRaw, positiveEntries, totalWeightScaled, absorberIdx);
  const positiveIndexMap = new Map<number | string, number>();
  positiveEntries.forEach((entry, idx) => positiveIndexMap.set(entry.itemId, idx));

  let allocatedSumCents = 0n;
  const lines: AllocationLineResult[] = items.map((item) => {
    const posIdx = positiveIndexMap.get(item.itemId);
    const wScaled = parsedWeights.get(item.itemId) ?? null;
    const freightCents = posIdx !== undefined ? freightShares[posIdx] : 0n;
    const miscCents = posIdx !== undefined ? miscShares[posIdx] : 0n;
    const totalCents = freightCents + miscCents;
    allocatedSumCents += totalCents;
    return {
      itemId: item.itemId,
      weightKg: wScaled === null ? null : fromScaledBigInt(wScaled, 4),
      allocatedFreightCost: fromScaledBigInt(freightCents, 2),
      allocatedMiscCost: fromScaledBigInt(miscCents, 2),
      allocatedCostTotal: fromScaledBigInt(totalCents, 2),
      landedUnitCost: computeLandedUnitCost(item, totalCents),
    };
  });

  return {
    freightCost: Number(freightCentsRaw) / Number(HUNDRED),
    miscCost: Number(miscCentsRaw) / Number(HUNDRED),
    allocatedCostTotal: Number(totalExtraCents) / Number(HUNDRED),
    allocatedSum: Number(allocatedSumCents) / Number(HUNDRED),
    totalWeightKg: Number(totalWeightScaled) / Number(TEN_THOUSAND),
    balanced: allocatedSumCents === totalExtraCents,
    absorberItemId: positiveEntries[absorberIdx].itemId,
    errorCode: null,
    lines,
  };
}
