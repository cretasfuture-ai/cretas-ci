import { describe, expect, it, vi, beforeEach } from 'vitest';

const authHeaders = vi.fn(async () => ({ Authorization: 'Bearer test' }));
vi.mock('../common', async () => {
  const actual = await vi.importActual<typeof import('../common')>('../common');
  return { ...actual, getPythonAuthHeaders: authHeaders, PYTHON_SMARTBI_URL: 'http://smartbi.test' };
});

describe('upload selection proof', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    authHeaders.mockResolvedValue({ Authorization: 'Bearer test' });
  });

  it('posts the clicked upload id with the current auth headers and returns the opaque proof', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(
      JSON.stringify({ success: true, uploadSelectionToken: 'opaque-proof', expiresInSeconds: 300 }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    ));
    const { issueUploadSelectionToken } = await import('../analysis');
    await expect(issueUploadSelectionToken(42)).resolves.toBe('opaque-proof');
    expect(fetchMock).toHaveBeenCalledWith('http://smartbi.test/api/chat/upload-source-token', expect.objectContaining({
      method: 'POST',
      headers: expect.objectContaining({ Authorization: 'Bearer test' }),
      body: JSON.stringify({ uploadId: 42 }),
    }));
  });

  it('fails closed when the server refuses proof issuance', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(
      JSON.stringify({ detail: { code: 'GOLD_UPLOAD_SELECTION_REQUIRED' } }), { status: 403 },
    ));
    const { issueUploadSelectionToken } = await import('../analysis');
    await expect(issueUploadSelectionToken(42)).rejects.toThrow();
  });

  it('bounds waiting even if the transport never settles', async () => {
    const { issueUploadSelectionToken } = await import('../analysis');
    vi.useFakeTimers();
    try {
      const request = vi.spyOn(globalThis, 'fetch').mockImplementation(() => new Promise<Response>(() => {}));
      const rejected = expect(issueUploadSelectionToken(42)).rejects.toThrow('UPLOAD_SELECTION_TIMEOUT');
      await vi.advanceTimersByTimeAsync(4000);
      await rejected;
      expect(request.mock.calls[0][1]?.signal?.aborted).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
});
