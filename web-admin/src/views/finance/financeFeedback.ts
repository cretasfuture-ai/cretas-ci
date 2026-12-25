import { onScopeDispose } from 'vue';
import { useToast } from '@nuxt/ui/composables/useToast';
import { useOverlay } from '@nuxt/ui/composables/useOverlay';
import { useT } from '@/i18n-pilot/useT';
import CompatMessageDialog from '@/components/compat/CompatMessageDialog.vue';
import type { BoxMode, BoxOptions, BoxResult, Text } from '@/components/compat/messageContracts';

type ToastLevel = 'success' | 'error' | 'warning' | 'info';
type ToastInput = string | { message: string; duration?: number; showClose?: boolean; grouping?: boolean };

export function useFinanceFeedback() {
  const toast = useToast();
  const overlay = useOverlay();
  const { t } = useT();
  const active = new Set<() => void>();
  onScopeDispose(() => {
    for (const close of active) close();
  });

  function showToast(level: ToastLevel, input: ToastInput) {
    const options = typeof input === 'string' ? { message: input } : input;
    const duration = options.duration ?? (level === 'error' ? 0 : 3000);
    toast.add({
      id: options.grouping ? `${level}:${options.message}` : undefined,
      description: options.message,
      color: level,
      duration: duration === 0 ? Infinity : duration,
      progress: duration !== 0,
      close: options.showClose ?? level === 'error',
    });
  }

  async function openBox(
    mode: BoxMode,
    message: Text,
    titleOrOptions?: string | BoxOptions,
    optionsArg?: BoxOptions,
  ): Promise<BoxResult> {
    const title = typeof titleOrOptions === 'string'
      ? titleOrOptions
      : t('common.compatdialog.title_dffaa1bf7965');
    const options = typeof titleOrOptions === 'object' ? titleOrOptions : optionsArg ?? {};
    const instance = overlay.create(CompatMessageDialog, {
      destroyOnClose: true,
      props: { mode, title, message, options },
    });
    const close = () => instance.close({ action: 'close', value: '' } satisfies BoxResult);
    active.add(close);
    try {
      const result = (await instance.open()) as BoxResult;
      result.action = result.action === 'close' && !options.distinguishCancelAndClose
        ? 'cancel'
        : result.action;
      if (result.action !== 'confirm') throw result.action;
      return result;
    } finally {
      active.delete(close);
    }
  }

  type BoxArgs = [Text, (string | BoxOptions)?, BoxOptions?];
  return {
    notify: {
      success: (input: ToastInput) => showToast('success', input),
      error: (input: ToastInput) => showToast('error', input),
      warning: (input: ToastInput) => showToast('warning', input),
      info: (input: ToastInput) => showToast('info', input),
    },
    confirmBox: (...args: BoxArgs) => openBox('confirm', ...args).then((r) => r.action),
    alertBox: (...args: BoxArgs) => openBox('alert', ...args).then((r) => r.action),
    promptBox: (...args: BoxArgs) => openBox('prompt', ...args),
  };
}
