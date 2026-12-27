import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { i18n } from '@/i18n';
import { displayWorkflowSkuLabel } from '../workflowUnits';
import zhCN from '@/locales/zh-CN/production.json';
import enUS from '@/locales/en-US/production.json';
import itIT from '@/locales/it-IT/production.json';

describe('workflow Tab 2 i18n labels (B369)', () => {
  const originalLocale = i18n.global.locale.value;
  const originalMessages = {
    'zh-CN': i18n.global.getLocaleMessage('zh-CN'),
    'en-US': i18n.global.getLocaleMessage('en-US'),
    'it-IT': i18n.global.getLocaleMessage('it-IT'),
  };

  afterEach(() => {
    i18n.global.locale.value = originalLocale;
    i18n.global.setLocaleMessage('zh-CN', originalMessages['zh-CN']);
    i18n.global.setLocaleMessage('en-US', originalMessages['en-US']);
    i18n.global.setLocaleMessage('it-IT', originalMessages['it-IT']);
  });

  it('localizes pending raw material SKU placeholder at render time without changing real SKU codes', () => {
    i18n.global.setLocaleMessage('zh-CN', { production: { workflow_ui: { pending_raw_sku: zhCN['production.workflow_ui.pending_raw_sku'] } } });
    i18n.global.setLocaleMessage('en-US', { production: { workflow_ui: { pending_raw_sku: enUS['production.workflow_ui.pending_raw_sku'] } } });
    i18n.global.setLocaleMessage('it-IT', { production: { workflow_ui: { pending_raw_sku: itIT['production.workflow_ui.pending_raw_sku'] } } });

    i18n.global.locale.value = 'zh-CN';
    expect(displayWorkflowSkuLabel('待绑定原料 SKU')).toBe('待绑定原料 SKU');
    expect(displayWorkflowSkuLabel('YL001')).toBe('YL001');

    i18n.global.locale.value = 'en-US';
    expect(displayWorkflowSkuLabel('待绑定原料 SKU')).toBe('Unbound raw material SKU');
    expect(displayWorkflowSkuLabel('YL001')).toBe('YL001');

    i18n.global.locale.value = 'it-IT';
    expect(displayWorkflowSkuLabel('待绑定原料 SKU')).toBe('SKU materia prima da associare');
    expect(displayWorkflowSkuLabel('YL001')).toBe('YL001');
  });

  it('wires localized raw badge and AI chat chip/aria-label with consistent locale keys', () => {
    const keys = [
      'production.workflow_ai.chat_label',
      'production.workflow_ai.open_history',
      'production.workflow_ui.pending_raw_sku',
      'production.workflow_ui.cell_mark_raw',
    ] as const;
    for (const key of keys) {
      expect(zhCN[key], `zh-CN ${key}`).toBeTruthy();
      expect(enUS[key], `en-US ${key}`).toBeTruthy();
      expect(itIT[key], `it-IT ${key}`).toBeTruthy();
    }
    expect(zhCN['production.workflow_ui.cell_mark_raw']).toBe('原');
    expect(enUS['production.workflow_ui.cell_mark_raw']).toBe('RM');
    expect(itIT['production.workflow_ui.cell_mark_raw']).toBe('MP');

    const nodeSource = readFileSync(resolve(import.meta.dirname, '../WorkflowMaterialNode.vue'), 'utf8');
    expect(nodeSource).toContain("t('production.workflow_ui.cell_mark_raw')");
    expect(nodeSource).toContain('displayWorkflowSkuLabel(code)');

    const chatSource = readFileSync(
      resolve(import.meta.dirname, '../../../components/WorkProcessAIChatPanel.vue'),
      'utf8',
    );
    expect(chatSource).toContain(":aria-label=\"t('production.workflow_ai.open_history')\"");
    expect(chatSource).toContain("t('production.workflow_ai.chat_label')");
  });
});
