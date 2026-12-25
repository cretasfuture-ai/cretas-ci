import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  finishedGoodsAvailable,
  finishedGoodsQuarantinedQuantity,
  finishedGoodsShippableAvailable,
  isQuarantinedOrHeldStatus,
} from '@/utils/finishedGoodsBalance';

describe('B780 成品隔离/冻结库存与可用库存口径', () => {
  it('不良品已隔离 (DEFECTIVE) 批次: 可用库存为 0（绝不显示 8），隔离/冻结库存显示 8', () => {
    const row = {
      producedQuantity: 8,
      shippedQuantity: 0,
      reservedQuantity: 0,
      status: 'DEFECTIVE',
    };
    expect(isQuarantinedOrHeldStatus(row.status)).toBe(true);
    expect(finishedGoodsAvailable(row)).toBe(8);
    expect(finishedGoodsShippableAvailable(row)).toBe(0);
    expect(finishedGoodsQuarantinedQuantity(row)).toBe(8);
  });

  it.each(['QUARANTINED', 'HOLD', 'FROZEN', 'PENDING_INSPECTION'])(
    '%s 批次: 可用库存为 0，隔离/冻结库存显示实际扣留余量',
    (status) => {
      const row = {
        producedQuantity: 15,
        shippedQuantity: 3,
        reservedQuantity: 2,
        status,
      };
      expect(finishedGoodsShippableAvailable(row)).toBe(0);
      expect(finishedGoodsQuarantinedQuantity(row)).toBe(10);
    },
  );

  it('正常可发货 (AVAILABLE) 批次: 可用库存显示余量，隔离/冻结库存为 0', () => {
    const row = {
      producedQuantity: 20,
      shippedQuantity: 5,
      reservedQuantity: 3,
      status: 'AVAILABLE',
    };
    expect(isQuarantinedOrHeldStatus(row.status)).toBe(false);
    expect(finishedGoodsShippableAvailable(row)).toBe(12);
    expect(finishedGoodsQuarantinedQuantity(row)).toBe(0);
  });

  it('已过期 (EXPIRED) / 已撤回 (REVERSED) 批次: 不可发货，可用库存为 0，不计入隔离库存', () => {
    for (const status of ['EXPIRED', 'REVERSED']) {
      const row = { producedQuantity: 5, shippedQuantity: 0, reservedQuantity: 0, status };
      expect(finishedGoodsShippableAvailable(row)).toBe(0);
      expect(finishedGoodsQuarantinedQuantity(row)).toBe(0);
    }
  });

  it('list.vue 使用 finishedGoodsShippableAvailable 渲染可用库存并包含独立「隔离/冻结库存」列', () => {
    const source = readFileSync(resolve(import.meta.dirname, '../list.vue'), 'utf8');
    expect(source).toContain('finishedGoodsShippableAvailable(row)');
    expect(source).toContain('finishedGoodsQuarantinedQuantity(row)');
    expect(source).toContain("t('warehouse.fgStock.quarantinedStock')");
    expect(source).toContain('data-testid="fg-quarantined-qty"');
  });
});
