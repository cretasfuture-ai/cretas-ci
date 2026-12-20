import { describe, expect, it } from 'vitest';
import { splitFifo } from '../fifoRecommendation';

describe('FIFO allocation and hold notices', () => {
  const skippedHolds = [{ message: 'Batch A unknown.', hint: 'Check unit.' }];
  const batch = { batchId: 'B', recommendedQuantity: 2 };

  it('leaves the allocation table empty for diagnostics alone', () => {
    expect(splitFifo([{ skippedHolds }])).toEqual({ batches: [], notice: 'Batch A unknown. Check unit.' });
  });

  it('keeps a real batch carrying diagnostics and excludes missing IDs', () => {
    const mixed = { ...batch, skippedHolds };
    expect(splitFifo([mixed, { batchId: ' ' }, { batchId: null }])).toEqual({
      batches: [mixed], notice: 'Batch A unknown. Check unit.',
    });
  });

  it('preserves ordinary recommendations', () => {
    expect(splitFifo([batch])).toEqual({ batches: [batch], notice: '' });
  });
});
