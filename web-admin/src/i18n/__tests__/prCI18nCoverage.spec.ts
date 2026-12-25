import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { i18n, preloadAllLocales } from '@/i18n';
import { navigationLabel } from '@/i18n/navigation';
import { demoCapability } from '@/demo/demoCapability';
import { getF006DemoMenu } from '@/components/layout/f006DemoMenu';
import type { MenuItem } from '@/components/layout/menuConfig';
import AlertNotificationBell from '@/components/notifications/AlertNotificationBell.vue';
import enProduction from '@/locales/en-US/production.json';
import itProduction from '@/locales/it-IT/production.json';
import enNav from '@/locales/en-US/nav.json';
import itNav from '@/locales/it-IT/nav.json';

vi.mock('@/store/modules/auth', () => ({
  useAuthStore: () => ({ factoryId: 'F006', user: { id: 1309 } }),
}));
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock('@/api/notification', () => ({
  getUnreadCount: vi.fn(async () => ({ data: { count: 0 } })),
  getRecentNotifications: vi.fn(async () => ({ data: [] })),
  markNotificationRead: vi.fn(async () => ({})),
  markAllNotificationsReadForUser: vi.fn(async () => ({})),
}));

const HAN = /[\u4e00-\u9fff]/;

function collectLabels(items: readonly MenuItem[]): string[] {
  return items.flatMap((item) => [
    item.title,
    ...(item.groupLabel ? [item.groupLabel] : []),
    ...(item.children ? collectLabels(item.children) : []),
  ]);
}

afterEach(() => {
  i18n.global.locale.value = 'zh-CN';
  demoCapability.value = null;
});

describe('PR-C EN/IT i18n coverage (B884, B256, B078)', () => {
  it('translates every F006 demo menu title and group label in en-US and it-IT (B256)', async () => {
    await preloadAllLocales();
    demoCapability.value = { factoryId: 'F006', actorId: 1309, canStart: true, canRecover: true };
    const labels = collectLabels(getF006DemoMenu('F006', 1309, 'factory_super_admin'));
    expect(labels.length).toBeGreaterThan(15);
    for (const [locale, catalog] of [['en-US', enNav], ['it-IT', itNav]] as const) {
      i18n.global.locale.value = locale;
      expect(Object.keys(catalog).length).toBeGreaterThan(200);
      for (const label of labels) {
        expect(navigationLabel(label), `${locale}: ${label}`).not.toMatch(HAN);
      }
    }
  });

  it('translates AlertNotificationBell header, actions, empty state and disables tooltip when open (B078)', async () => {
    await preloadAllLocales();
    const stubs = {
      'el-popover': {
        name: 'ElPopover',
        props: ['visible'],
        emits: ['update:visible', 'show'],
        template: '<div><slot name="reference" /><slot /></div>',
      },
      'el-tooltip': {
        props: ['content', 'disabled'],
        template: '<span data-testid="notif-tooltip" :data-content="content" :data-disabled="String(disabled)"><slot /></span>',
      },
      'el-badge': { template: '<div><slot /></div>' },
      'el-icon': { template: '<i><slot /></i>' },
      'el-button': { props: ['disabled'], template: '<button :disabled="disabled"><slot /></button>' },
      'el-scrollbar': { template: '<div><slot /></div>' },
    };

    for (const [locale, expected] of [
      ['en-US', { title: 'Notifications', markAll: 'Mark all read', empty: 'No notifications' }],
      ['it-IT', { title: 'Notifiche', markAll: 'Segna tutte come lette', empty: 'Nessuna notifica' }],
    ] as const) {
      i18n.global.locale.value = locale;
      const wrapper = mount(AlertNotificationBell, { global: { plugins: [i18n], stubs } });
      await flushPromises();
      expect(wrapper.text()).toContain(expected.title);
      expect(wrapper.text()).toContain(expected.markAll);
      expect(wrapper.text()).toContain(expected.empty);
      expect(wrapper.text()).not.toMatch(HAN);
      expect(wrapper.get('[data-testid="notif-tooltip"]').attributes('data-content')).toBe(expected.title);
      expect(wrapper.get('[data-testid="notif-tooltip"]').attributes('data-disabled')).toBe('false');
      wrapper.findComponent({ name: 'ElPopover' }).vm.$emit('update:visible', true);
      await flushPromises();
      expect(wrapper.get('[data-testid="notif-tooltip"]').attributes('data-disabled')).toBe('true');
      wrapper.unmount();
    }
  });

  it('provides non-Chinese workflow UI labels for B884 in both en-US and it-IT', () => {
    const keys = [
      'production.workflow_ui.status_draft',
      'production.workflow_ui.not_enabled',
      'production.workflow_ui.system_classification',
      'production.workflow_ui.add_raw_cell',
      'production.workflow_ui.undo',
      'production.workflow_ui.fit_canvas',
      'production.workflow_ui.version_history',
      'production.workflow_ui.export_excel',
      'production.workflow_ui.exit_fullscreen',
      'production.workflow_ui.pan_canvas',
      'production.workflow_ui.batch_select',
      'production.workflow_ui.auto_layout',
      'production.workflow_ui.input_materials',
      'production.workflow_ui.output_materials',
      'production.workflow_ui.unit_relations',
      'production.workflow_ui.reporting_required',
      'production.workflow_ui.pack_empty_desc',
      'production.workflow_ui.aux_add',
      'production.workflow_ui.bound',
      'production.workflow_ui.change_raw_material',
      'production.workflow_ui.add_next_process',
    ] as const;
    for (const key of keys) {
      expect(enProduction[key], `en-US ${key}`).toBeTruthy();
      expect(enProduction[key], `en-US ${key}`).not.toMatch(HAN);
      expect(itProduction[key], `it-IT ${key}`).toBeTruthy();
      expect(itProduction[key], `it-IT ${key}`).not.toMatch(HAN);
    }
  });
});
