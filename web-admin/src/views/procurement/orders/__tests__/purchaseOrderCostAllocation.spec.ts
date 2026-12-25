import { describe, expect, it } from 'vitest';
import { calculateWeightAllocation, prefillWeightKg } from '../purchaseOrderCostAllocation';

describe('purchaseOrderCostAllocation', () => {
  it('prefills kg, g, and t units strictly and never guesses for packaging units', () => {
    expect(prefillWeightKg(12.5, 'kg')).toBe(12.5);
    expect(prefillWeightKg(12.5, 'KG')).toBe(12.5);
    expect(prefillWeightKg(2500, 'g')).toBe(2.5);
    expect(prefillWeightKg(1.2, 't')).toBe(1200);

    expect(prefillWeightKg(10, '箱')).toBeNull();
    expect(prefillWeightKg(10, '件')).toBeNull();
    expect(prefillWeightKg(10, '袋')).toBeNull();
    expect(prefillWeightKg(10, '瓶')).toBeNull();
    expect(prefillWeightKg(0, 'kg')).toBeNull();
    expect(prefillWeightKg(-5, 'kg')).toBeNull();
  });

  it('splits freight and misc evenly for equal weights', () => {
    const result = calculateWeightAllocation(100, 50, [
      { itemId: 1, weightKg: 10, quantity: 10, quantityToPriceFactor: 1, lineAmount: 200 },
      { itemId: 2, weightKg: 10, quantity: 10, quantityToPriceFactor: 1, lineAmount: 100 },
    ]);

    expect(result.errorCode).toBeNull();
    expect(result.balanced).toBe(true);
    expect(result.allocatedCostTotal).toBe(150);
    expect(result.allocatedSum).toBe(150);
    expect(result.lines[0].allocatedFreightCost).toBe(50);
    expect(result.lines[0].allocatedMiscCost).toBe(25);
    expect(result.lines[0].allocatedCostTotal).toBe(75);
    expect(result.lines[0].landedUnitCost).toBe(27.5);
    expect(result.lines[1].landedUnitCost).toBe(17.5);
  });

  it('reconciles 3-way 1/3 split with highest-id remainder absorber', () => {
    const result = calculateWeightAllocation(100, 10, [
      { itemId: 3, weightKg: 10, quantity: 10, quantityToPriceFactor: 1, lineAmount: 100 },
      { itemId: 1, weightKg: 10, quantity: 10, quantityToPriceFactor: 1, lineAmount: 100 },
      { itemId: 2, weightKg: 10, quantity: 10, quantityToPriceFactor: 1, lineAmount: 100 },
    ]);

    expect(result.errorCode).toBeNull();
    expect(result.balanced).toBe(true);
    expect(result.absorberItemId).toBe(3);

    const byId = new Map(result.lines.map((l) => [l.itemId, l]));
    expect(byId.get(1)?.allocatedFreightCost).toBe(33.33);
    expect(byId.get(2)?.allocatedFreightCost).toBe(33.33);
    expect(byId.get(3)?.allocatedFreightCost).toBe(33.34);
    expect(byId.get(1)?.allocatedMiscCost).toBe(3.33);
    expect(byId.get(2)?.allocatedMiscCost).toBe(3.33);
    expect(byId.get(3)?.allocatedMiscCost).toBe(3.34);
    expect(result.allocatedSum).toBe(110);
  });

  it('picks largest weight line as remainder absorber and applies quantityToPriceFactor to landed unit cost', () => {
    const result = calculateWeightAllocation(1, 0, [
      { itemId: 1, weightKg: 5, quantity: 2, quantityToPriceFactor: 10, lineAmount: 100 },
      { itemId: 2, weightKg: 1, quantity: 5, quantityToPriceFactor: 1, lineAmount: 50 },
      { itemId: 3, weightKg: 1, quantity: 5, quantityToPriceFactor: 1, lineAmount: 50 },
    ]);

    expect(result.errorCode).toBeNull();
    expect(result.balanced).toBe(true);
    expect(result.absorberItemId).toBe(1);
    expect(result.lines[0].allocatedFreightCost).toBe(0.72);
    expect(result.lines[1].allocatedFreightCost).toBe(0.14);
    expect(result.lines[2].allocatedFreightCost).toBe(0.14);
    expect(result.lines[0].landedUnitCost).toBe(5.036);
  });

  it('skips zero and null weight lines cleanly', () => {
    const result = calculateWeightAllocation(80, 20, [
      { itemId: 1, weightKg: 25, quantity: 10, quantityToPriceFactor: 1, lineAmount: 200 },
      { itemId: 2, weightKg: 0, quantity: 5, quantityToPriceFactor: 1, lineAmount: 5 },
      { itemId: 3, weightKg: null, quantity: 100, quantityToPriceFactor: 1, lineAmount: 10 },
    ]);

    expect(result.errorCode).toBeNull();
    expect(result.balanced).toBe(true);
    expect(result.lines[0].allocatedCostTotal).toBe(100);
    expect(result.lines[1].allocatedCostTotal).toBe(0);
    expect(result.lines[2].allocatedCostTotal).toBe(0);
  });

  it('rejects positive extra cost when total weight is zero', () => {
    const result = calculateWeightAllocation(50, 0, [
      { itemId: 1, weightKg: 0, quantity: 10, lineAmount: 100 },
      { itemId: 2, weightKg: null, quantity: 5, lineAmount: 50 },
    ]);

    expect(result.errorCode).toBe('ZERO_TOTAL_WEIGHT');
    expect(result.balanced).toBe(false);
  });

  it('clears allocation cleanly when freight and misc are both zero', () => {
    const result = calculateWeightAllocation(0, 0, [
      { itemId: 1, weightKg: 12, quantity: 10, lineAmount: 100 },
    ]);

    expect(result.errorCode).toBeNull();
    expect(result.balanced).toBe(true);
    expect(result.allocatedCostTotal).toBe(0);
    expect(result.lines[0].weightKg).toBe(12);
    expect(result.lines[0].allocatedCostTotal).toBe(0);
    expect(result.lines[0].landedUnitCost).toBeNull();
  });

  it('rejects negative freight, misc, or weight inputs', () => {
    expect(calculateWeightAllocation(-1, 0, [{ itemId: 1, weightKg: 1 }]).errorCode).toBe('NEGATIVE_FREIGHT');
    expect(calculateWeightAllocation(0, -1, [{ itemId: 1, weightKg: 1 }]).errorCode).toBe('NEGATIVE_MISC');
    expect(calculateWeightAllocation(10, 0, [{ itemId: 1, weightKg: -2 }]).errorCode).toBe('NEGATIVE_WEIGHT');
  });
});
