// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { i18n, loadLocaleModule } from '@/i18n';
import ShiftTemplateCreator from '../ShiftTemplateCreator.vue';

const api = vi.hoisted(() => ({
  getShiftTemplateAccess: vi.fn(), listShiftTemplates: vi.fn(), createShiftTemplate: vi.fn(),
}));
const toast = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() }));
vi.mock('@/api/hrShiftAssignment', () => api);
vi.mock('../../hrFeedback', () => ({ useHrFeedback: () => ({ notify: toast, confirmBox: vi.fn(), alertBox: vi.fn(), promptBox: vi.fn() }) }));


const field = {
  props: ['modelValue'],
  template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
};
function render() {
  return mount(ShiftTemplateCreator, {
    props: { factoryId: 'QA074' },
    global: { plugins: [i18n], stubs: {
      CompatButton: { template: '<button><slot /></button>' },
      CompatTag: { template: '<span><slot /></span>' },
      CompatDialog: { props: ['modelValue'], template: '<div v-if="modelValue"><slot/><slot name="footer"/></div>' },
      CompatForm: { template: '<form><slot/></form>', methods: { validate: async () => true, clearValidate() {} } },
      CompatFormItem: { template: '<div><slot/></div>' }, CompatInput: field,
    } },
  });
}

beforeEach(() => {
  vi.resetAllMocks();
  api.getShiftTemplateAccess.mockResolvedValue({ success: true, data: { canWrite: true } });
  api.listShiftTemplates.mockResolvedValue({ success: true, data: [] });
});

describe('shift template creator', () => {
  it('loads the HR catalog on a fresh scheduling entry', async () => {
    await loadLocaleModule('scheduling');
    expect(i18n.global.te('hr.shiftTemplate.createButton')).toBe(false);
    const wrapper = render();
    await vi.waitFor(() => expect(wrapper.find('button').exists()).toBe(true));
    expect(i18n.global.te('hr.shiftTemplate.createButton')).toBe(true);
    expect(wrapper.text()).not.toContain('hr.shiftTemplate.');
    await wrapper.get('button').trigger('click');
    expect(wrapper.text()).not.toContain('hr.shiftTemplate.');
    wrapper.unmount();
  });

  it.each(['hr/attendance/shift-calendar.vue', 'scheduling/index.vue'])('wires the same component into %s', path => {
    const source = readFileSync(resolve(process.cwd(), 'src/views', path), 'utf8');
    expect(source).toMatch(/import ShiftTemplateCreator from .*ShiftTemplateCreator\.vue/);
    expect(source).toContain('<ShiftTemplateCreator :factory-id="factoryId"');
  });

  it('does not fetch templates for denied users', async () => {
    api.getShiftTemplateAccess.mockResolvedValue({ success: true, data: { canWrite: false } });
    const wrapper = render();
    await flushPromises();
    expect(wrapper.find('button').exists()).toBe(false);
    expect(api.listShiftTemplates).not.toHaveBeenCalled();
  });

  it.each([true, false])('writes once and distinguishes readback success=%s', async ok => {
    const wrapper = render();
    await flushPromises();
    await wrapper.get('button').trigger('click');
    const body = { shiftCode: 'N1', shiftName: 'Night', startTime: '22:00', endTime: '06:00' };
    const inputs = wrapper.findAll('input');
    for (const [idx, value] of Object.values(body).entries()) await inputs[idx].setValue(value);
    const saved = { id: 'n1', ...body };
    api.createShiftTemplate.mockResolvedValue({ success: true, data: saved });
    if (ok) api.listShiftTemplates.mockResolvedValue({ success: true, data: [saved] });
    else api.listShiftTemplates.mockRejectedValue(new Error('read failed'));
    const submit = wrapper.findAll('button')[2];
    await Promise.all([submit.trigger('click'), submit.trigger('click')]);
    await flushPromises();
    expect(api.createShiftTemplate).toHaveBeenCalledTimes(1);
    expect(api.createShiftTemplate).toHaveBeenCalledWith('QA074', body);
    expect(wrapper.emitted('created')).toHaveLength(1);
    expect(toast.error).not.toHaveBeenCalled();
    if (ok) expect(wrapper.text()).toContain('N1 · Night');
    else expect(toast.warning).toHaveBeenCalled();
    await wrapper.setProps({ factoryId: null });
    expect(wrapper.text()).not.toContain('Night');
    expect(wrapper.find('button').exists()).toBe(false);
  });
});
