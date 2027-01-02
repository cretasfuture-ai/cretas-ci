import { createPinia, setActivePinia } from 'pinia';
import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import { nextTick } from 'vue';
import WorkspaceTabs from '@/components/layout/WorkspaceTabs.vue';
import { whenLocaleReady } from '@/i18n';
import { navigationLabel } from '@/i18n/navigation';
import { setExplicitLocale } from '@/i18n/preferences';
import router from '@/router';
import { useWorkspaceStore } from '@/store/modules/workspace';

it('renders the resolved storage route title in the active workspace language', async () => {
  setActivePinia(createPinia());
  const workspace = useWorkspaceStore();
  const { path, fullPath, meta } = router.resolve('/warehouse/storage-locations');
  const title = String(meta.title);
  workspace.openRoute({ path, fullPath, title });
  const wrapper = mount(WorkspaceTabs, {
    global: { plugins: [router], stubs: { ElButton: true, ElTooltip: true } },
  });
  try {
    for (const [locale, expected] of [
      ['zh-CN', '储存位置与现场盘点'],
      ['en-US', 'Storage locations and stocktaking'],
      ['it-IT', 'Ubicazioni di magazzino e inventario'],
    ] as const) {
      setExplicitLocale(locale);
      await whenLocaleReady();
      await nextTick();
      expect(navigationLabel(title)).toBe(expected);
      expect(wrapper.get('.workspace-tab-text').text()).toBe(expected);
      if (locale !== 'zh-CN') expect(wrapper.html()).not.toMatch(/\p{Script=Han}/u);
    }
  } finally {
    wrapper.unmount();
    workspace.$dispose();
    setExplicitLocale();
  }
});
