import { describe, expect, it } from 'vitest';
import { resolveBatchAttachmentTarget } from '../batchAttachmentTarget';

describe('resolveBatchAttachmentTarget', () => {
  it('maps SALES_ORDER_CUSTOMER_SUPPLIED to CUSTOMER_SUPPLIED_RECEIPT + sourceDocId', () => {
    expect(resolveBatchAttachmentTarget({
      id: 'batch-1',
      sourceDocType: 'SALES_ORDER_CUSTOMER_SUPPLIED',
      sourceDocId: 'req-42',
    })).toEqual({
      entityType: 'CUSTOMER_SUPPLIED_RECEIPT',
      entityId: 'req-42',
    });
  });

  it('maps PURCHASE_RECEIVE to PURCHASE_RECEIPT + sourceDocId', () => {
    expect(resolveBatchAttachmentTarget({
      id: 'batch-2',
      sourceDocType: 'PURCHASE_RECEIVE',
      sourceDocId: 'rcv-7',
    })).toEqual({
      entityType: 'PURCHASE_RECEIPT',
      entityId: 'rcv-7',
    });
  });

  it('falls back to INVENTORY + batch.id for arrival notices and missing sourceDocId', () => {
    expect(resolveBatchAttachmentTarget({
      id: 'batch-3',
      sourceDocType: 'CUSTOMER_MATERIAL_ARRIVAL',
      sourceDocId: 'notice-1',
    })).toEqual({
      entityType: 'INVENTORY',
      entityId: 'batch-3',
    });

    expect(resolveBatchAttachmentTarget({
      id: 'batch-4',
      sourceDocType: 'SALES_ORDER_CUSTOMER_SUPPLIED',
      sourceDocId: '',
    })).toEqual({
      entityType: 'INVENTORY',
      entityId: 'batch-4',
    });
  });

  it('returns null when neither sourceDocId nor batch id exists', () => {
    expect(resolveBatchAttachmentTarget(null)).toBeNull();
    expect(resolveBatchAttachmentTarget({ id: '', sourceDocType: 'PURCHASE_RECEIVE', sourceDocId: null })).toBeNull();
  });
});
