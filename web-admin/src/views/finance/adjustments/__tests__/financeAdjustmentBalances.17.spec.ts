vi.mock('@/views/finance/financeFeedback', () => {
  const emit = (level: string, input: string | { message: string }) => {
    const el = document.createElement('div');
    el.className = `el-message--${level}`;
    el.dataset.mockToast = '1';
    el.textContent = typeof input === 'string' ? input : input.message;
    document.body.appendChild(el);
  };
  return {
    useFinanceFeedback: () => ({
      notify: {
        success: (input: string | { message: string }) => emit('success', input),
        error: (input: string | { message: string }) => emit('error', input),
        warning: (input: string | { message: string }) => emit('warning', input),
        info: (input: string | { message: string }) => emit('info', input),
      },
      confirmBox: vi.fn().mockResolvedValue('confirm'),
      alertBox: vi.fn().mockResolvedValue('confirm'),
      promptBox: vi.fn().mockResolvedValue({ action: 'confirm', value: '' }),
    }),
  };
});
import { registerBalanceCase } from './approvalFixture';
registerBalanceCase(17);
