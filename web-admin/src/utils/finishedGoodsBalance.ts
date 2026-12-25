/** 成品实物余量 = 生产入库 − 已发货 − 抽样消耗; 可用量再减预留。口径与后端 FinishedGoodsBatch 一致, 页面不再各写一份减法。 */
export interface FinishedGoodsQuantities {
  producedQuantity?: unknown;
  shippedQuantity?: unknown;
  sampleConsumedQuantity?: unknown;
  reservedQuantity?: unknown;
  status?: unknown;
}

const QUARANTINED_OR_HELD_STATUSES = new Set([
  'DEFECTIVE',
  'FROZEN',
  'QUARANTINED',
  'HOLD',
  'PENDING_INSPECTION',
]);

const NON_SHIPPABLE_NON_QUARANTINED_STATUSES = new Set([
  'EXPIRED',
  'REVERSED',
  'DEPLETED',
]);

function number(value: unknown): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function isQuarantinedOrHeldStatus(status: unknown): boolean {
  return QUARANTINED_OR_HELD_STATUSES.has(String(status || '').trim().toUpperCase());
}

/** 抽样消耗: 后端没有抽样时不返回这个字段, 就是 0。 */
export function sampledQuantity(batch: FinishedGoodsQuantities): number {
  return number(batch.sampleConsumedQuantity);
}

export function finishedGoodsPhysical(batch: FinishedGoodsQuantities): number {
  return number(batch.producedQuantity) - number(batch.shippedQuantity) - sampledQuantity(batch);
}

export function finishedGoodsAvailable(batch: FinishedGoodsQuantities): number {
  return finishedGoodsPhysical(batch) - number(batch.reservedQuantity);
}

/** B780: 隔离/冻结/待放行等非可发批次的可用库存显示 0（绝不误报为可发数量）。 */
export function finishedGoodsShippableAvailable(batch: FinishedGoodsQuantities): number {
  const status = String(batch.status || '').trim().toUpperCase();
  if (isQuarantinedOrHeldStatus(status) || NON_SHIPPABLE_NON_QUARANTINED_STATUSES.has(status)) {
    return 0;
  }
  return Math.max(0, finishedGoodsAvailable(batch));
}

/** B780: 隔离/冻结库存列 — 仅在批次处于隔离/冻结/扣留/待放行状态时显示对应余量。 */
export function finishedGoodsQuarantinedQuantity(batch: FinishedGoodsQuantities): number {
  if (!isQuarantinedOrHeldStatus(batch.status)) return 0;
  return Math.max(0, finishedGoodsAvailable(batch));
}
