/**
 * B484 helper: concise deficit / surplus readout for `计划与实际产量` findings
 * when actual !== planned and the unit is uniform.
 */

const ALREADY_HAS_VARIANCE_RE = /还差|超出|比计划少|比计划多|短缺|盈余/;

function formatCompactNumber(value: number): string {
  const rounded = Number(Math.abs(value).toFixed(2));
  return Number.isInteger(rounded) ? String(rounded) : String(rounded);
}

/**
 * Returns e.g. `还差 2 盒` / `超出 5 kg` when `actual !== planned` and unit is valid.
 * Returns `''` when inputs are invalid, non-finite, empty unit, or exact match.
 */
export function formatPlanVarianceReadout(
  actual: number | null | undefined,
  planned: number | null | undefined,
  unit?: string | null,
): string {
  if (typeof actual !== 'number' || typeof planned !== 'number') return '';
  if (!Number.isFinite(actual) || !Number.isFinite(planned)) return '';
  const diff = actual - planned;
  if (Math.abs(diff) < 1e-9) return '';
  const cleanUnit = (unit ?? '').trim();
  const suffix = cleanUnit ? ` ${cleanUnit}` : '';
  const formatted = formatCompactNumber(diff);
  return diff < 0 ? `还差 ${formatted}${suffix}` : `超出 ${formatted}${suffix}`;
}

/**
 * Parses `实际 X / 计划 Y<unit>` from a finding string and appends `，还差 Z <unit>`
 * or `，超出 Z <unit>` when not already present.
 */
export function enrichPlanFindingWithVariance(text: string, fallbackUnit?: string | null): string {
  if (!text || ALREADY_HAS_VARIANCE_RE.test(text)) return text;
  const match = text.match(/实际\s*([+-]?[\d,]+(?:\.\d+)?)\s*\/\s*计划\s*([+-]?[\d,]+(?:\.\d+)?)\s*([^，,。%\s]*)/);
  if (!match) return text;
  const actual = Number(match[1].replaceAll(',', ''));
  const planned = Number(match[2].replaceAll(',', ''));
  const unit = (match[3] || fallbackUnit || '').trim();
  const readout = formatPlanVarianceReadout(actual, planned, unit);
  return readout ? `${text}，${readout}` : text;
}
