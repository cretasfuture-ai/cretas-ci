<script setup lang="ts">
import { ref } from 'vue';
import type { KbCitation } from '@/api/smartbi/intent-chat';
import { useT } from '@/i18n-pilot/useT';
import { citationDisplayTitle, formatCitationArticles, safeCitationUrl } from './kbCitations';

const props = withDefaults(defineProps<{
  citations: KbCitation[];
  defaultExpanded?: boolean;
}>(), {
  defaultExpanded: true,
});

const { t } = useT();
const expanded = ref(props.defaultExpanded);
const openKey = ref<string | null>(null);

function citationKey(citation: KbCitation, index: number): string {
  return `${citation.id ?? citation.n ?? index}-${index}`;
}

function toggleExpanded() {
  expanded.value = !expanded.value;
  if (!expanded.value) openKey.value = null;
}

function setPopoverOpen(key: string, value: boolean) {
  if (value) openKey.value = key;
  else if (openKey.value === key) openKey.value = null;
}

function safeUrl(citation: KbCitation): string | null {
  return safeCitationUrl(citation.sourceUrl);
}
</script>

<template>
  <section v-if="citations.length" class="kb-citations" data-testid="kb-citations">
    <button
      type="button"
      class="kb-citations-toggle"
      :aria-expanded="expanded"
      data-testid="kb-citations-toggle"
      @click="toggleExpanded"
    >
      <UIcon name="i-lucide-book-open" class="kb-citations-icon" />
      <span>{{ t('common.ask.citations.heading', { count: citations.length }) }}</span>
      <UIcon :name="expanded ? 'i-lucide-chevron-up' : 'i-lucide-chevron-down'" class="kb-citations-chevron" />
    </button>

    <div v-show="expanded" class="kb-citations-list">
      <UPopover
        v-for="(citation, idx) in citations"
        :key="citationKey(citation, idx)"
        :open="openKey === citationKey(citation, idx)"
        @update:open="setPopoverOpen(citationKey(citation, idx), $event)"
      >
        <UButton
          size="xs"
          color="neutral"
          variant="soft"
          class="kb-citation-chip"
          :data-testid="`kb-citation-chip-${idx}`"
        >
          <span v-if="citation.n != null" class="kb-citation-num">[{{ citation.n }}]</span>
          <span class="kb-citation-title">{{ citationDisplayTitle(citation, t('common.ask.citations.fallbackLabel')) }}</span>
          <UBadge
            v-if="formatCitationArticles(citation.articles)"
            size="xs"
            color="primary"
            variant="subtle"
            class="kb-citation-articles"
          >
            {{ formatCitationArticles(citation.articles) }}
          </UBadge>
        </UButton>

        <template #content>
          <div class="kb-citation-popover" :data-testid="`kb-citation-popover-${idx}`">
            <div class="kb-citation-popover-title">
              <span v-if="citation.n != null">[{{ citation.n }}] </span>
              {{ citationDisplayTitle(citation, t('common.ask.citations.fallbackLabel')) }}
            </div>
            <div v-if="citation.source" class="kb-citation-popover-meta">
              <strong>{{ t('common.ask.citations.source') }}</strong>
              <span>{{ citation.source }}</span>
            </div>
            <div v-if="formatCitationArticles(citation.articles)" class="kb-citation-popover-meta">
              <strong>{{ t('common.ask.citations.articles') }}</strong>
              <span>{{ formatCitationArticles(citation.articles) }}</span>
            </div>
            <blockquote v-if="citation.excerpt" class="kb-citation-excerpt">
              {{ citation.excerpt }}
            </blockquote>
            <a
              v-if="safeUrl(citation)"
              :href="safeUrl(citation)!"
              target="_blank"
              rel="noopener noreferrer"
              class="kb-citation-link"
              :data-testid="`kb-citation-link-${idx}`"
            >
              <span>{{ t('common.ask.citations.openSource') }}</span>
              <UIcon name="i-lucide-external-link" class="kb-citation-link-icon" />
            </a>
          </div>
        </template>
      </UPopover>
    </div>
  </section>
</template>

<style scoped>
.kb-citations {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--cs-border, #e2e8f0);
}
.kb-citations-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 0;
  border: 0;
  background: transparent;
  color: var(--cs-muted, #64748b);
  font-size: 12px;
  cursor: pointer;
}
.kb-citations-toggle:hover {
  color: var(--cs-primary, #1b65a8);
}
.kb-citations-icon,
.kb-citations-chevron {
  width: 14px;
  height: 14px;
}
.kb-citations-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.kb-citation-chip {
  max-width: 100%;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
}
.kb-citation-num {
  font-weight: 600;
  color: var(--cs-primary, #1b65a8);
}
.kb-citation-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 240px;
}
.kb-citation-articles {
  flex-shrink: 0;
}
.kb-citation-popover {
  max-width: 360px;
  padding: 12px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--cs-text, #1e293b);
}
.kb-citation-popover-title {
  font-weight: 600;
  margin-bottom: 6px;
}
.kb-citation-popover-meta {
  display: flex;
  gap: 6px;
  font-size: 12px;
  color: var(--cs-muted, #64748b);
  margin-bottom: 4px;
}
.kb-citation-excerpt {
  margin: 8px 0;
  padding: 8px 10px;
  border-left: 3px solid var(--cs-primary, #1b65a8);
  background: var(--cs-surface-subtle, #f8fafc);
  font-size: 12px;
  white-space: pre-wrap;
  max-height: 200px;
  overflow-y: auto;
}
.kb-citation-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--cs-primary, #1b65a8);
  text-decoration: none;
}
.kb-citation-link:hover {
  text-decoration: underline;
}
.kb-citation-link-icon {
  width: 13px;
  height: 13px;
}
</style>
