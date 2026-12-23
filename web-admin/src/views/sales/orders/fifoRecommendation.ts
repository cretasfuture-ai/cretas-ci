export function splitFifo<T extends Record<string, unknown>>(rows: T[]) {
  // The first real batch can also carry diagnostics for other batches.
  const messages = new Set<string>();
  for (const row of rows) {
    if (!Array.isArray(row.skippedHolds)) continue;
    for (const hold of row.skippedHolds) {
      for (const text of [hold?.message, hold?.hint]) {
        if (typeof text === 'string' && text.trim()) messages.add(text.trim());
      }
    }
  }
  const batches = rows.filter(({ batchId }) =>
    typeof batchId === 'string' ? batchId.trim() !== '' : Number.isFinite(batchId),
  );
  return { batches, notice: [...messages].join(' ') };
}
