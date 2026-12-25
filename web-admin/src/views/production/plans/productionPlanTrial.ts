export interface TrialSampleOption {
  id: string;
  sampleCode?: string;
  name?: string;
  status?: string;
  specification?: string;
  productTypeId?: string;
}

export interface TrialPlanFormSlice {
  sourceType: 'CUSTOMER_ORDER' | 'SAFETY_STOCK';
  sourceOrderId?: string;
  isTrial: boolean;
  trialSampleId?: string;
}

export function createDefaultTrialFields() {
  return {
    isTrial: false,
    trialSampleId: '',
  };
}

export function normalizeTrialToggle(nextChecked: boolean, currentSampleId?: string) {
  const checked = Boolean(nextChecked);
  return {
    isTrial: checked,
    trialSampleId: checked ? String(currentSampleId || '').trim() : '',
  };
}

export function isTrialWithoutSalesOrder(form: TrialPlanFormSlice): boolean {
  return Boolean(form.isTrial) && !String(form.sourceOrderId || '').trim();
}

export function shouldSubmitAsSoDriven(form: TrialPlanFormSlice): boolean {
  return form.sourceType === 'CUSTOMER_ORDER' && !isTrialWithoutSalesOrder(form);
}

export function effectiveCreateSourceType(
  form: TrialPlanFormSlice,
): 'CUSTOMER_ORDER' | 'SAFETY_STOCK' | 'MANUAL' {
  if (form.sourceType === 'CUSTOMER_ORDER' && isTrialWithoutSalesOrder(form)) {
    return 'MANUAL';
  }
  return form.sourceType;
}

export function buildTrialPayloadFields(form: { isTrial: boolean; trialSampleId?: string }) {
  if (!form.isTrial) {
    return { isTrial: false, trialSampleId: null };
  }
  const trimmed = String(form.trialSampleId || '').trim();
  return {
    isTrial: true,
    trialSampleId: trimmed || null,
  };
}

export function formatTrialSampleLabel(sample: TrialSampleOption): string {
  const code = String(sample.sampleCode || '').trim();
  const name = String(sample.name || '').trim();
  if (code && name) return `${code} - ${name}`;
  return code || name || sample.id;
}

export function formatPlanTrialSample(
  plan: { trialSampleId?: string | null; trialSampleCode?: string | null; trialSampleName?: string | null },
  unlinkedLabel: string,
): string {
  const code = String(plan.trialSampleCode || '').trim();
  const name = String(plan.trialSampleName || '').trim();
  if (code && name) return `${code} - ${name}`;
  if (code || name) return code || name;
  const id = String(plan.trialSampleId || '').trim();
  return id || unlinkedLabel;
}
