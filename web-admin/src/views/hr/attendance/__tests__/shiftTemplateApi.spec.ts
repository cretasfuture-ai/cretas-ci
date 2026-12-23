import { describe, expect, it, vi } from 'vitest';
import { createShiftTemplate, getShiftTemplateAccess } from '@/api/hrShiftAssignment';

const getMock = vi.hoisted(() => vi.fn());
const postMock = vi.hoisted(() => vi.fn());

vi.mock('@/api/request', () => ({
  get: getMock,
  post: postMock,
  del: vi.fn(),
}));

describe('shift template API contract (B074)', () => {
  it('checks server-side template write capability', async () => {
    getMock.mockResolvedValueOnce({ success: true, data: { canWrite: true } });

    const response = await getShiftTemplateAccess('F006');

    expect(getMock).toHaveBeenCalledWith('/F006/hr/attendance-shifts/template-access');
    expect(response.data.canWrite).toBe(true);
  });

  it('posts HH:mm template fields to the attendance-shifts endpoint', async () => {
    postMock.mockResolvedValueOnce({
      success: true,
      data: { id: 'shift-1', shiftCode: 'DAY', shiftName: 'Day shift' },
    });
    const payload = {
      shiftCode: 'DAY',
      shiftName: 'Day shift',
      startTime: '08:00',
      endTime: '17:00',
    };

    await createShiftTemplate('F006', payload);

    expect(postMock).toHaveBeenCalledWith('/F006/hr/attendance-shifts', payload);
  });
});
