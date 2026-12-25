import { describe, expect, it, vi } from 'vitest';
import { createMemoryHistory, createRouter } from 'vue-router';

vi.mock('@/views/quality/qualityFeedback', () => ({
  useQualityFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));

import { appRoutes } from '../index';

describe('B323 /process-time-limits/events route alias', () => {
  it('redirects /process-time-limits/events to /quality/release?tab=timeout preserving query params', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: appRoutes,
    });

    await router.push('/process-time-limits/events?batchId=B-100');
    expect(router.currentRoute.value.path).toBe('/quality/release');
    expect(router.currentRoute.value.query).toEqual({
      batchId: 'B-100',
      tab: 'timeout',
    });
  });
});
