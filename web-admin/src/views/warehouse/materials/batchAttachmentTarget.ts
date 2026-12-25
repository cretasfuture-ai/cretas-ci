import type { AttachmentEntityType } from '@/api/attachment';

export interface BatchAttachmentTarget {
  entityType: AttachmentEntityType;
  entityId: string;
}

export interface BatchAttachmentSourceRow {
  id?: string | number | null;
  sourceDocType?: string | null;
  sourceDocId?: string | null;
}

/**
 * Resolves the authoritative attachment owner `(entityType, entityId)` for a material batch.
 * Matches backend `MaterialBatchReceiptEnricher.resolveAttachmentTarget`.
 */
export function resolveBatchAttachmentTarget(
  row: BatchAttachmentSourceRow | null | undefined,
): BatchAttachmentTarget | null {
  if (!row) return null;
  const sourceDocType = String(row.sourceDocType || '').trim();
  const sourceDocId = row.sourceDocId == null ? '' : String(row.sourceDocId).trim();
  if (sourceDocType === 'SALES_ORDER_CUSTOMER_SUPPLIED' && sourceDocId) {
    return { entityType: 'CUSTOMER_SUPPLIED_RECEIPT', entityId: sourceDocId };
  }
  if (sourceDocType === 'PURCHASE_RECEIVE' && sourceDocId) {
    return { entityType: 'PURCHASE_RECEIPT', entityId: sourceDocId };
  }
  const id = row.id == null ? '' : String(row.id).trim();
  if (id) {
    return { entityType: 'INVENTORY', entityId: id };
  }
  return null;
}
