import { readdirSync, readFileSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { compileStyle, parse } from '@vue/compiler-sfc';
import { describe, expect, it } from 'vitest';

const SRC_ROOT = resolve(import.meta.dirname, '../../..');

function walkVueFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules' || entry.name === '__tests__') continue;
      out.push(...walkVueFiles(full));
    } else if (entry.name.endsWith('.vue')) {
      out.push(full);
    }
  }
  return out;
}

function findTrailingSelectorsAfterGlobal(css: string): string[] {
  const stripped = css.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\r\n]*/g, '');
  const hits: string[] = [];
  let idx = 0;
  while ((idx = stripped.indexOf(':global(', idx)) !== -1) {
    let depth = 0;
    let end = idx + ':global('.length;
    depth = 1;
    while (end < stripped.length && depth > 0) {
      if (stripped[end] === '(') depth++;
      else if (stripped[end] === ')') depth--;
      end++;
    }
    const rest = stripped.slice(end).trimStart();
    if (rest.length > 0 && rest[0] !== '{' && rest[0] !== ',') {
      const snippet = stripped.slice(idx, Math.min(stripped.length, end + 60)).replace(/\s+/g, ' ').trim();
      hits.push(snippet);
    }
    idx = end;
  }
  return hits;
}

describe('scoped :global(...) trailing selector regression (wave5)', () => {
  it('compiles AIQuery.vue desktop :has(...) input-area padding rules intact', () => {
    const file = resolve(SRC_ROOT, 'views/smart-bi/AIQuery.vue');
    const { descriptor } = parse(readFileSync(file, 'utf8'), { filename: file });
    const compiled = descriptor.styles.map((style) => compileStyle({
      source: style.content,
      filename: file,
      id: 'data-v-ai-query-test',
      scoped: !!style.scoped,
      preprocessLang: style.lang as 'scss' | undefined,
    }).code).join('\n');

    expect(compiled).toMatch(/\.app-layout:has\(\.config-assistant-launch\)\s+\.ai-query-page\s+\.input-area/);
    expect(compiled).toMatch(/\.app-layout:has\(\.inline-cs\)\s+\.ai-query-page\s+\.input-area/);
    expect(compiled).not.toMatch(/\.app-layout:has\(\.inline-cs\)\s*\{[^}]*padding-right/);
  });

  it('keeps dark/light theme component selectors intact instead of leaking onto html/:root', () => {
    const cases: Array<{ rel: string; expectMatch: RegExp; forbidMatch: RegExp }> = [
      {
        rel: 'components/common/ListEmptyExplain.vue',
        expectMatch: /html\[data-theme='dark'\]\s+\.list-empty-explain\.is-illustrated\[data-v-/,
        forbidMatch: /html\[data-theme='dark'\]\s*\{/,
      },
      {
        rel: 'components/dashboard/DashboardAdmin.vue',
        expectMatch: /html\[data-theme=dark\]\s+\.dashboard-admin\[data-v-/,
        forbidMatch: /html\[data-theme=dark\]\s*\{/,
      },
      {
        rel: 'components/dashboard/DashboardDefault.vue',
        expectMatch: /html\[data-theme=dark\]\s+\.modules-card\[data-v-/,
        forbidMatch: /html\[data-theme=dark\]\s*\{/,
      },
      {
        rel: 'components/smartbi/ChartSkeleton.vue',
        expectMatch: /\[data-theme="dark"\]\s+\.shimmer\[data-v-/,
        forbidMatch: /\[data-theme="dark"\]\s*\{/,
      },
      {
        rel: 'components/smartbi/SmartBIEmptyState.vue',
        expectMatch: /\[data-theme=dark\]\s+\.smartbi-empty-state\[data-v-/,
        forbidMatch: /\[data-theme=dark\]\s*\{/,
      },
      {
        rel: 'views/crew/CrewHome.vue',
        expectMatch: /html\[data-theme='dark'\]\s+\.crew-home\[data-v-/,
        forbidMatch: /html\[data-theme='dark'\]\s*\{/,
      },
      {
        rel: 'views/smart-bi/components/analysis/AnalysisChatPanel.vue',
        expectMatch: /:root\[data-theme='light'\]\s+\.acp-panel\[data-v-/,
        forbidMatch: /:root\[data-theme='(dark|light)'\]\s*\{/,
      },
    ];

    for (const c of cases) {
      const file = resolve(SRC_ROOT, c.rel);
      const { descriptor } = parse(readFileSync(file, 'utf8'), { filename: file });
      const compiled = descriptor.styles.map((style) => compileStyle({
        source: style.content,
        filename: file,
        id: 'data-v-theme-test',
        scoped: !!style.scoped,
        preprocessLang: style.lang as 'scss' | undefined,
      }).code).join('\n');

      expect(compiled, c.rel).toMatch(c.expectMatch);
      expect(compiled, c.rel).not.toMatch(c.forbidMatch);
    }
  });

  it('has no <style scoped> rules with trailing selectors after :global(...) across web-admin/src', () => {
    const violations: string[] = [];
    for (const file of walkVueFiles(SRC_ROOT)) {
      const src = readFileSync(file, 'utf8');
      if (!src.includes(':global(')) continue;
      const { descriptor } = parse(src, { filename: file });
      for (const style of descriptor.styles) {
        if (!style.scoped || !style.content.includes(':global(')) continue;
        for (const hit of findTrailingSelectorsAfterGlobal(style.content)) {
          violations.push(`${relative(SRC_ROOT, file)}: ${hit}`);
        }
      }
    }
    expect(violations).toEqual([]);
  });
});
