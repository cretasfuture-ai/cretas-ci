interface ExportableChart {
  chartType: string;
  success?: boolean;
  echartsOption?: Record<string, unknown>;
}

interface ChartAnnotation { text: string; x: number; y: number; color?: string }

/** Shared by visible and exported charts so user notes survive report export. */
export function withChartAnnotations(
  option: Record<string, unknown>, annotations: readonly ChartAnnotation[],
): Record<string, unknown> {
  if (!annotations.length) return option;
  const existing = option.graphic || [];
  return { ...option, graphic: [
    ...(Array.isArray(existing) ? existing : [existing]),
    ...annotations.flatMap(ann => [
      { type: 'circle', shape: { r: 4, cx: 0, cy: 0 }, left: `${ann.x}%`, top: `${ann.y}%`,
        style: { fill: ann.color || '#e6a23c', stroke: '#fff', lineWidth: 1.5 }, silent: true, z: 100 },
      { type: 'text', left: `${ann.x + 1}%`, top: `${ann.y - 1}%`,
        style: { text: ann.text, fontSize: 11, fill: ann.color || '#e6a23c', fontWeight: 'bold',
          backgroundColor: 'rgba(255,255,255,0.92)', padding: [3, 8], borderRadius: 4,
          borderColor: ann.color || '#e6a23c', borderWidth: 1,
          shadowColor: 'rgba(0,0,0,0.1)', shadowBlur: 4 }, silent: true, z: 100 },
    ]),
  ] };
}

/** Export all valid dashboard charts, regardless of which tab is mounted. */
export function collectExportChartImages<T extends ExportableChart>(
  charts: readonly T[], render: (chart: T) => string,
): Record<string, string> {
  const images: Record<string, string> = {};
  for (const chart of charts) {
    if (chart.success === false || !chart.echartsOption || !Object.keys(chart.echartsOption).length) continue;
    const image = render(chart);
    if (!image) throw new Error(`无法导出图表：${chart.chartType}`);
    images[chart.chartType] = image;
  }
  return images;
}

export interface ExportPeriodMeta {
  year: number;
  period_type?: string;
  start_month?: number;
  end_month?: number;
}

function isFullQuarter(startMonth?: number, endMonth?: number): boolean {
  return typeof startMonth === 'number'
    && typeof endMonth === 'number'
    && startMonth >= 1 && endMonth <= 12
    && startMonth % 3 === 1
    && endMonth === startMonth + 2;
}

/**
 * B705: Derive canonical export period_type from the active dashboard period.
 * A single-quarter selection (e.g. Q4 = months 10..12) sends 'quarter' instead of
 * defaulting to 'year' or 'month_range', so PDF/PPT covers and filenames match Q4.
 */
export function resolveExportPeriodType(period: ExportPeriodMeta): string {
  const raw = period.period_type;
  if (raw === 'all') return 'all';
  const start = period.start_month;
  const end = period.end_month;
  if (start === 1 && end === 12) return 'year';
  if (typeof start === 'number' && typeof end === 'number') {
    if (start === end) return 'month';
    if (isFullQuarter(start, end)) return 'quarter';
    return 'month_range';
  }
  return raw || 'year';
}

export function formatExportPeriodLabel(period: ExportPeriodMeta): string {
  const type = resolveExportPeriodType(period);
  if (type === 'all') return '全部历史';
  if (type === 'quarter' && typeof period.start_month === 'number') {
    return `${period.year}年Q${(period.start_month + 2) / 3}`;
  }
  if (type === 'month' && typeof period.start_month === 'number') {
    return `${period.year}年${period.start_month}月`;
  }
  if (type === 'year') return `${period.year}年度`;
  if (typeof period.start_month === 'number' && typeof period.end_month === 'number') {
    return `${period.year}年${period.start_month}-${period.end_month}月`;
  }
  return `${period.year}年度`;
}

export function buildExportFilename(prefix: string, ext: string, period: ExportPeriodMeta): string {
  const type = resolveExportPeriodType(period);
  if (type === 'all') return `${prefix}_全部历史.${ext}`;
  if (type === 'quarter' && typeof period.start_month === 'number') {
    return `${prefix}_${period.year}年Q${(period.start_month + 2) / 3}.${ext}`;
  }
  if (type === 'month' && typeof period.start_month === 'number') {
    return `${prefix}_${period.year}年${period.start_month}月.${ext}`;
  }
  if (type === 'year') return `${prefix}_${period.year}年.${ext}`;
  if (typeof period.start_month === 'number' && typeof period.end_month === 'number') {
    return `${prefix}_${period.year}年${period.start_month}-${period.end_month}月.${ext}`;
  }
  return `${prefix}_${period.year}.${ext}`;
}

/**
 * Parse Content-Disposition filename (prefers RFC 5987 filename*=UTF-8''...,
 * falls back to filename="..."). Sanitizes any path separators.
 */
export function parseContentDispositionFilename(header: string | null | undefined): string | null {
  if (!header) return null;
  const utf8Match = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/i.exec(header);
  if (utf8Match?.[1]) {
    try {
      const decoded = decodeURIComponent(utf8Match[1].trim()).replace(/[/\\]/g, '_');
      if (decoded) return decoded;
    } catch {
      // fall through to ASCII filename
    }
  }
  const plainMatch = /filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;]+)/i.exec(header);
  const raw = (plainMatch?.[1] || plainMatch?.[2] || '').trim().replace(/[/\\]/g, '_');
  return raw || null;
}
