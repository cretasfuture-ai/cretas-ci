import { describe, expect, it } from 'vitest';
import { enrichPlanFindingWithVariance, formatPlanVarianceReadout } from '../planVariance';

describe('planVariance (B484)', () => {
  it('formats concise deficit and surplus readouts with uniform unit', () => {
    expect(formatPlanVarianceReadout(18, 20, '盒')).toBe('还差 2 盒');
    expect(formatPlanVarianceReadout(25.5, 20, 'kg')).toBe('超出 5.5 kg');
    expect(formatPlanVarianceReadout(20, 20, '盒')).toBe('');
    expect(formatPlanVarianceReadout(18, 20, '')).toBe('还差 2');
    expect(formatPlanVarianceReadout(null, 20, '盒')).toBe('');
    expect(formatPlanVarianceReadout(Number.NaN, 20, '盒')).toBe('');
  });

  it('enriches plan findings without duplicating existing variance wording', () => {
    expect(enrichPlanFindingWithVariance('实际 18 / 计划 20盒，达成 90%')).toBe('实际 18 / 计划 20盒，达成 90%，还差 2 盒');
    expect(enrichPlanFindingWithVariance('实际 25 / 计划 20kg，达成 125%')).toBe('实际 25 / 计划 20kg，达成 125%，超出 5 kg');
    expect(enrichPlanFindingWithVariance('实际 20 / 计划 20盒，达成 100%')).toBe('实际 20 / 计划 20盒，达成 100%');
    expect(enrichPlanFindingWithVariance('实际 18 / 计划 20盒，达成 90%，还差 2 盒')).toBe('实际 18 / 计划 20盒，达成 90%，还差 2 盒');
    expect(enrichPlanFindingWithVariance('实际 18 / 计划 20盒，达成 90%，比计划少 2 盒')).toBe('实际 18 / 计划 20盒，达成 90%，比计划少 2 盒');
    expect(enrichPlanFindingWithVariance('仅含已报告材料与人工成本')).toBe('仅含已报告材料与人工成本');
  });
});
