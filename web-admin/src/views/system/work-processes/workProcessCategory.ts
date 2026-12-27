const WORK_PROCESS_CATEGORY_KEYS: Record<string, string> = {
  前处理: 'production.work_processes_index.category_preprocess',
  PREPROCESS: 'production.work_processes_index.category_preprocess',
  PRE_PROCESS: 'production.work_processes_index.category_preprocess',
  预处理: 'production.work_processes_index.category_pre_treatment',
  加工: 'production.work_processes_index.category_processing',
  PROCESSING: 'production.work_processes_index.category_processing',
  NORMAL: 'production.work_processes_index.category_processing',
  熟制: 'production.work_processes_index.category_cooking',
  COOKING: 'production.work_processes_index.category_cooking',
  注射: 'production.work_processes_index.category_injection',
  INJECTION: 'production.work_processes_index.category_injection',
  调味: 'production.work_processes_index.category_seasoning',
  SEASONING: 'production.work_processes_index.category_seasoning',
  包装: 'production.work_processes_index.category_packaging',
  PACKAGING: 'production.work_processes_index.category_packaging',
};

export function formatProcessCategory(
  value: string | null | undefined,
  t: (key: string) => string,
): string {
  const raw = String(value ?? '').trim();
  if (!raw) return '';
  const key = WORK_PROCESS_CATEGORY_KEYS[raw] ?? WORK_PROCESS_CATEGORY_KEYS[raw.toUpperCase()];
  return key ? t(key) : raw;
}
