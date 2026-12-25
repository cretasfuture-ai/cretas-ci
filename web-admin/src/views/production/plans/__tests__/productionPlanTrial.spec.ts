import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  buildTrialPayloadFields,
  createDefaultTrialFields,
  effectiveCreateSourceType,
  formatPlanTrialSample,
  formatTrialSampleLabel,
  isTrialWithoutSalesOrder,
  normalizeTrialToggle,
  shouldSubmitAsSoDriven,
} from '../productionPlanTrial';

const listSource = readFileSync(resolve(__dirname, '../list.vue'), 'utf8');

describe('production plan trial mode helpers', () => {
  it('defaults to normal non-trial mode with no sample linked', () => {
    expect(createDefaultTrialFields()).toEqual({
      isTrial: false,
      trialSampleId: '',
    });
    expect(shouldSubmitAsSoDriven({
      sourceType: 'CUSTOMER_ORDER',
      sourceOrderId: '',
      isTrial: false,
      trialSampleId: '',
    })).toBe(true);
    expect(effectiveCreateSourceType({
      sourceType: 'CUSTOMER_ORDER',
      sourceOrderId: '',
      isTrial: false,
      trialSampleId: '',
    })).toBe('CUSTOMER_ORDER');
  });

  it('allows creating a trial plan without any sales order', () => {
    const form = {
      sourceType: 'CUSTOMER_ORDER' as const,
      sourceOrderId: '',
      isTrial: true,
      trialSampleId: 'SMP-001',
    };
    expect(isTrialWithoutSalesOrder(form)).toBe(true);
    expect(shouldSubmitAsSoDriven(form)).toBe(false);
    expect(effectiveCreateSourceType(form)).toBe('MANUAL');
    expect(buildTrialPayloadFields(form)).toEqual({
      isTrial: true,
      trialSampleId: 'SMP-001',
    });
  });

  it('keeps sales-order flow when a trial plan explicitly selects an order', () => {
    const form = {
      sourceType: 'CUSTOMER_ORDER' as const,
      sourceOrderId: 'SO-123',
      isTrial: true,
      trialSampleId: '',
    };
    expect(isTrialWithoutSalesOrder(form)).toBe(false);
    expect(shouldSubmitAsSoDriven(form)).toBe(true);
    expect(effectiveCreateSourceType(form)).toBe('CUSTOMER_ORDER');
    expect(buildTrialPayloadFields(form)).toEqual({
      isTrial: true,
      trialSampleId: null,
    });
  });

  it('clears the selected sample immediately when trial mode is unchecked', () => {
    expect(normalizeTrialToggle(true, 'SMP-001')).toEqual({
      isTrial: true,
      trialSampleId: 'SMP-001',
    });
    expect(normalizeTrialToggle(false, 'SMP-001')).toEqual({
      isTrial: false,
      trialSampleId: '',
    });
    expect(buildTrialPayloadFields({ isTrial: false, trialSampleId: 'SMP-001' })).toEqual({
      isTrial: false,
      trialSampleId: null,
    });
  });

  it('formats sample labels for searchable select and detail readback', () => {
    expect(formatTrialSampleLabel({ id: '1', sampleCode: 'SP-01', name: '黑椒牛肉试样' }))
      .toBe('SP-01 - 黑椒牛肉试样');
    expect(formatTrialSampleLabel({ id: '2', sampleCode: 'SP-02' })).toBe('SP-02');
    expect(formatPlanTrialSample({ trialSampleCode: 'SP-01', trialSampleName: '黑椒牛肉试样' }, '未关联研发样品'))
      .toBe('SP-01 - 黑椒牛肉试样');
    expect(formatPlanTrialSample({}, '未关联研发样品')).toBe('未关联研发样品');
  });
});

describe('production plan list.vue trial UI wiring', () => {
  it('wires checkbox, searchable optional sample selector, and detail readback', () => {
    expect(listSource).toContain('data-testid="production-plan-is-trial"');
    expect(listSource).toContain('data-testid="production-plan-trial-sample"');
    expect(listSource).toContain(':filter-method="loadTrialSamples"');
    expect(listSource).toContain('clearable');
    expect(listSource).toContain('data-testid="production-plan-detail-trial-flag"');
    expect(listSource).toContain('data-testid="production-plan-detail-trial-sample"');
    expect(listSource).toContain('handleTrialToggle(Boolean($event))');
    expect(listSource).toContain(':required="!planForm.isTrial"');
    expect(listSource).toContain('shouldSubmitAsSoDriven(planForm.value)');
    expect(listSource).toContain('buildTrialPayloadFields(planForm.value)');
  });
});
