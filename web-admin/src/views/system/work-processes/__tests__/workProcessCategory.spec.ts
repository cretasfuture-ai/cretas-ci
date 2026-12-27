import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { formatProcessCategory } from '../workProcessCategory';
import zhCN from '@/locales/zh-CN/production.json';
import enUS from '@/locales/en-US/production.json';
import itIT from '@/locales/it-IT/production.json';

function makeT(dict: Record<string, string>) {
  return (key: string) => dict[key] ?? key;
}

describe('work process category & status i18n (B369 Tab 1)', () => {
  it('localizes known Chinese and enum category values across zh-CN, en-US, and it-IT', () => {
    const cases: Array<[string, string, string, string]> = [
      ['前处理', '前处理', 'Pre-processing', 'Pre-lavorazione'],
      ['预处理', '预处理', 'Pre-treatment', 'Pre-trattamento'],
      ['加工', '加工', 'Processing', 'Lavorazione'],
      ['NORMAL', '加工', 'Processing', 'Lavorazione'],
      ['SEASONING', '调味', 'Seasoning', 'Condimento'],
      ['PACKAGING', '包装', 'Packaging', 'Confezionamento'],
      ['包装', '包装', 'Packaging', 'Confezionamento'],
      ['COOKING', '熟制', 'Cooking', 'Cottura'],
      ['INJECTION', '注射', 'Injection', 'Iniezione'],
      ['preprocess', '前处理', 'Pre-processing', 'Pre-lavorazione'],
    ];

    for (const [raw, zh, en, itLabel] of cases) {
      expect(formatProcessCategory(raw, makeT(zhCN)), `zh-CN ${raw}`).toBe(zh);
      expect(formatProcessCategory(raw, makeT(enUS)), `en-US ${raw}`).toBe(en);
      expect(formatProcessCategory(raw, makeT(itIT)), `it-IT ${raw}`).toBe(itLabel);
    }
  });

  it('keeps unknown custom category names unchanged', () => {
    expect(formatProcessCategory('Custom Oven Line A', makeT(enUS))).toBe('Custom Oven Line A');
    expect(formatProcessCategory('烘烤线A', makeT(itIT))).toBe('烘烤线A');
    expect(formatProcessCategory('', makeT(enUS))).toBe('');
    expect(formatProcessCategory(null, makeT(enUS))).toBe('');
  });

  it('uses state labels for status badges/filters and verb labels for row actions', () => {
    expect(enUS['production.work_processes_index.status_enabled']).toBe('Enabled');
    expect(enUS['production.work_processes_index.status_disabled']).toBe('Disabled');
    expect(itIT['production.work_processes_index.status_enabled']).toBe('Attivo');
    expect(itIT['production.work_processes_index.status_disabled']).toBe('Disattivo');

    expect(enUS['production.work_processes_index.text_f4f0ead1116b']).toBe('Enable');
    expect(enUS['production.work_processes_index.text_7df5c456c765']).toBe('Disable');
    expect(itIT['production.work_processes_index.text_f4f0ead1116b']).toBe('Attiva');
    expect(itIT['production.work_processes_index.text_7df5c456c765']).toBe('Disattiva');

    const source = readFileSync(resolve(import.meta.dirname, '../index.vue'), 'utf8');
    expect(source).toContain("t('production.work_processes_index.status_enabled')");
    expect(source).toContain("t('production.work_processes_index.status_disabled')");
    expect(source).toContain('processCategoryLabel(row.processCategory)');
    expect(source).toContain('processCategoryLabel(cat)');
    expect(source).toContain('processCategoryLabel(category)');
  });
});
