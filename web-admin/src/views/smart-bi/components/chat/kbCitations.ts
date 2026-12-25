import type { KbCitation } from '@/api/smartbi/intent-chat';

/**
 * Only permit absolute http(s) URLs for external citation links.
 * Rejects javascript:, data:, vbscript:, relative paths, and control chars.
 */
export function safeCitationUrl(raw?: string | null): string | null {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed || /[\u0000-\u001f\u007f]/.test(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    if (!parsed.hostname) return null;
    return parsed.href;
  } catch {
    return null;
  }
}

export function formatCitationArticles(articles?: string[] | string | null): string {
  if (Array.isArray(articles)) {
    return articles.map(item => String(item).trim()).filter(Boolean).join('、');
  }
  if (typeof articles === 'string') return articles.trim();
  return '';
}

export function citationDisplayTitle(citation: KbCitation, fallbackLabel = '依据'): string {
  const title = typeof citation.title === 'string' ? citation.title.trim() : '';
  if (title) return title;
  const source = typeof citation.source === 'string' ? citation.source.trim() : '';
  if (source) return source;
  return citation.n != null ? `${fallbackLabel} ${citation.n}` : fallbackLabel;
}

export function normalizeKbCitations(raw: unknown): KbCitation[] {
  if (!Array.isArray(raw)) return [];
  const out: KbCitation[] = [];
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue;
    const obj = item as Record<string, unknown>;
    const citation: KbCitation = {};
    if (typeof obj.id === 'string' || typeof obj.id === 'number') citation.id = obj.id;
    if (typeof obj.n === 'number' && Number.isFinite(obj.n)) citation.n = obj.n;
    if (typeof obj.title === 'string' && obj.title.trim()) citation.title = obj.title.trim();
    if (typeof obj.source === 'string' && obj.source.trim()) citation.source = obj.source.trim();
    if (typeof obj.sourceUrl === 'string') {
      const safe = safeCitationUrl(obj.sourceUrl);
      if (safe) citation.sourceUrl = safe;
    }
    if (Array.isArray(obj.articles)) {
      const articles = obj.articles
        .map(a => (typeof a === 'string' || typeof a === 'number' ? String(a).trim() : ''))
        .filter(Boolean);
      if (articles.length) citation.articles = articles;
    } else if (typeof obj.articles === 'string' && obj.articles.trim()) {
      citation.articles = obj.articles.trim();
    }
    if (typeof obj.excerpt === 'string' && obj.excerpt.trim()) citation.excerpt = obj.excerpt.trim();
    if (citation.title || citation.source || citation.excerpt || citation.articles || citation.sourceUrl || citation.id != null) {
      out.push(citation);
    }
  }
  return out;
}
