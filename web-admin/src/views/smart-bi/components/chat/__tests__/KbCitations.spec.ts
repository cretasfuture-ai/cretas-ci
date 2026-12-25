import { describe, expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import { defineComponent } from 'vue';
import KbCitations from '../KbCitations.vue';
import ChatBubble from '../ChatBubble.vue';
import {
  formatCitationArticles,
  normalizeKbCitations,
  safeCitationUrl,
} from '../kbCitations';
import type { ChatTurn } from '@/types/smartbi-chat';

const UPopoverStub = defineComponent({
  props: { open: Boolean },
  emits: ['update:open'],
  template: '<div class="u-popover-stub"><slot /><div class="u-popover-content"><slot name="content" /></div></div>',
});

const stubs = {
  UIcon: { props: ['name'], template: '<i :data-icon="name" />' },
  UBadge: { template: '<span class="u-badge-stub"><slot /></span>' },
  UButton: {
    emits: ['click'],
    template: '<button type="button" v-bind="$attrs" @click="$emit(\'click\', $event)"><slot /></button>',
  },
  UPopover: UPopoverStub,
  CompatAlert: { props: ['title', 'description'], template: '<div class="compat-alert">{{ title }} {{ description }}</div>' },
};

describe('kbCitations helpers', () => {
  it('allows only absolute http/https URLs and blocks unsafe schemes', () => {
    expect(safeCitationUrl('https://www.samr.gov.cn/doc/123')).toBe('https://www.samr.gov.cn/doc/123');
    expect(safeCitationUrl('http://example.com/path?a=1')).toBe('http://example.com/path?a=1');
    expect(safeCitationUrl('javascript:alert(1)')).toBeNull();
    expect(safeCitationUrl('JAVASCRIPT:alert(1)')).toBeNull();
    expect(safeCitationUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(safeCitationUrl('vbscript:msgbox(1)')).toBeNull();
    expect(safeCitationUrl('/relative/path')).toBeNull();
    expect(safeCitationUrl('https://example.com/\nline')).toBeNull();
    expect(safeCitationUrl('')).toBeNull();
    expect(safeCitationUrl(null)).toBeNull();
  });

  it('normalizes PR #186 citations and strips unsafe sourceUrl', () => {
    const normalized = normalizeKbCitations([
      {
        id: 42108,
        n: 1,
        title: '食品召回管理办法',
        source: '国家市场监督管理总局',
        sourceUrl: 'javascript:alert(1)',
        articles: ['第九条', '第十一条'],
        excerpt: '一级召回应在24小时内启动。',
      },
      {
        id: 99,
        n: 2,
        title: 'GB 2760',
        sourceUrl: 'https://gb.example.org/2760',
        articles: '第3条',
      },
      null,
      {},
    ]);
    expect(normalized).toHaveLength(2);
    expect(normalized[0].sourceUrl).toBeUndefined();
    expect(normalized[0].excerpt).toBe('一级召回应在24小时内启动。');
    expect(normalized[1].sourceUrl).toBe('https://gb.example.org/2760');
    expect(formatCitationArticles(normalized[0].articles)).toBe('第九条、第十一条');
    expect(formatCitationArticles(normalized[1].articles)).toBe('第3条');
  });
});

describe('KbCitations & ChatBubble citation rendering', () => {
  it('renders clickable chips with title, articles, verbatim excerpt, and validated external link', async () => {
    const wrapper = mount(KbCitations, {
      props: {
        citations: [
          {
            id: 1,
            n: 1,
            title: '食品召回管理办法',
            source: '国家市场监督管理总局',
            sourceUrl: 'https://www.samr.gov.cn/recall',
            articles: ['第九条', '第十一条'],
            excerpt: '一级召回应当在24小时内启动。',
          },
          {
            id: 2,
            n: 2,
            title: '恶意链接示例',
            sourceUrl: 'javascript:alert(1)',
            excerpt: '不应出现外部跳转链接。',
          },
        ],
      },
      global: { stubs },
    });

    expect(wrapper.get('[data-testid="kb-citation-chip-0"]').text()).toContain('[1]');
    expect(wrapper.get('[data-testid="kb-citation-chip-0"]').text()).toContain('食品召回管理办法');
    expect(wrapper.get('[data-testid="kb-citation-chip-0"]').text()).toContain('第九条、第十一条');
    expect(wrapper.get('[data-testid="kb-citation-popover-0"]').text()).toContain('一级召回应当在24小时内启动。');

    const safeLink = wrapper.get('[data-testid="kb-citation-link-0"]');
    expect(safeLink.attributes('href')).toBe('https://www.samr.gov.cn/recall');
    expect(safeLink.attributes('target')).toBe('_blank');
    expect(safeLink.attributes('rel')).toBe('noopener noreferrer');

    expect(wrapper.find('[data-testid="kb-citation-link-1"]').exists()).toBe(false);

    // Collapsible toggle hides/shows the chips list
    const toggle = wrapper.get('[data-testid="kb-citations-toggle"]');
    expect(toggle.attributes('aria-expanded')).toBe('true');
    await toggle.trigger('click');
    expect(toggle.attributes('aria-expanded')).toBe('false');
  });

  it('passes turn.citations through ChatBubble for AI turns only', () => {
    const turn: ChatTurn = {
      id: 't-1',
      role: 'ai',
      content: '一级召回需在24小时内启动 [1]',
      timestamp: Date.now(),
      citations: [
        { id: 42108, n: 1, title: '食品召回管理办法', sourceUrl: 'https://www.samr.gov.cn/recall' },
      ],
    };
    const aiWrapper = mount(ChatBubble, { props: { turn, variant: 'standard' }, global: { stubs } });
    expect(aiWrapper.find('[data-testid="kb-citations"]').exists()).toBe(true);
    expect(aiWrapper.text()).toContain('食品召回管理办法');

    const userWrapper = mount(ChatBubble, {
      props: { turn: { ...turn, role: 'user' }, variant: 'standard' },
      global: { stubs },
    });
    expect(userWrapper.find('[data-testid="kb-citations"]').exists()).toBe(false);
  });
});
