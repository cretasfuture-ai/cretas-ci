<script setup lang="ts">
import { computed, getCurrentInstance, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { MagicStick, Promotion, RefreshRight, ArrowDown, ArrowUp } from '@element-plus/icons-vue';
import { useAuthStore } from '@/store/modules/auth';
import { useAppStore } from '@/store/modules/app';
import { executeIntent, type IntentExecuteResponse } from '@/api/smartbi/intent-chat';
import { renderAiMarkdown } from '@/utils/aiMarkdown';
import InteractiveBiChart from '@/views/smart-bi/components/chat/InteractiveBiChart.vue';
import {
  defaultChartViewState,
  parseChartFollowUpCommand,
  type BiChartConfig,
  type ChartViewState,
} from '@/views/smart-bi/components/chat/chartModifier';

interface DockSuggestion {
  label: string;
  question: string;
}

interface DockNavigateAction {
  label: string;
  destination: string;
}

interface DockMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  suggestions?: DockSuggestion[];
  chartConfig?: BiChartConfig;
  chartViewState?: ChartViewState;
  navigateAction?: DockNavigateAction;
  isError?: boolean;
}

const { t } = useI18n();
const authStore = useAuthStore();
const appStore = useAppStore();
const instance = getCurrentInstance();

const dockRef = ref<HTMLElement | null>(null);
const scrollRef = ref<HTMLElement | null>(null);
const inputRef = ref<HTMLInputElement | null>(null);

const draft = ref('');
const messages = ref<DockMessage[]>([]);
const sessionId = ref<string | undefined>(undefined);
const loading = ref(false);
const expanded = ref(false);
const isTranslucent = ref(false);

const factoryId = computed(() => authStore.factoryId);
const canShow = computed(
  () => Boolean(factoryId.value) && !authStore.isPlatform && !authStore.isFactoryViewReadOnly,
);

// Offset horizontally so the dock stays centered within the main workspace area
// and never collides with the bottom-right .config-assistant-launch button.
const dockStyle = computed(() => ({
  '--dock-sidebar-offset': appStore.isMobile ? '0px' : `${appStore.currentSidebarWidth}px`,
}));

let msgSeq = 0;
function nextMessageId(): string {
  msgSeq += 1;
  return `dock-msg-${msgSeq}`;
}

function restoreOpacity(): void {
  isTranslucent.value = false;
}

function handleOutsidePointerDown(event: Event): void {
  const target = event.target as Node | null;
  if (!dockRef.value || !target) return;
  if (!dockRef.value.contains(target)) {
    isTranslucent.value = true;
  }
}

function extractChartConfig(res: IntentExecuteResponse): BiChartConfig | undefined {
  const rd = res.resultData as Record<string, unknown> | null | undefined;
  const inner = (rd?.data && typeof rd.data === 'object') ? rd.data as Record<string, unknown> : undefined;
  const candidate = (rd?.chartConfig ?? inner?.chartConfig) as Record<string, unknown> | undefined;
  if (candidate && candidate.option && typeof candidate.option === 'object') {
    return candidate as unknown as BiChartConfig;
  }
  return undefined;
}

function extractNavigateAction(res: IntentExecuteResponse): DockNavigateAction | undefined {
  if (res.writeNotAllowed?.destination === 'WEB_AI_OPERATE') {
    return { label: t('common.dashboardAiDock.goOperate'), destination: '/smart-bi/query?operate=1' };
  }
  return undefined;
}

function navigateTo(destination: string): void {
  const router = instance?.appContext.config.globalProperties.$router as { push?: (p: string) => unknown } | undefined;
  if (router && typeof router.push === 'function') {
    void router.push(destination);
  } else if (typeof window !== 'undefined') {
    window.location.assign(destination);
  }
}

onMounted(() => {
  document.addEventListener('pointerdown', handleOutsidePointerDown, true);
});

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', handleOutsidePointerDown, true);
});

async function scrollToBottom(): Promise<void> {
  await nextTick();
  if (scrollRef.value) {
    scrollRef.value.scrollTop = scrollRef.value.scrollHeight;
  }
}

function extractReplyText(res: IntentExecuteResponse): string {
  const formatted = typeof res.formattedText === 'string' ? res.formattedText.trim() : '';
  if (formatted) return formatted;
  const msg = typeof res.message === 'string' ? res.message.trim() : '';
  if (msg) return msg;
  return t('common.dashboardAiDock.emptyReply');
}

function extractSuggestions(res: IntentExecuteResponse): DockSuggestion[] {
  const out: DockSuggestion[] = [];
  const seen = new Set<string>();
  const push = (label: string, question: string) => {
    const q = question.trim();
    const l = label.trim() || q;
    if (!q || seen.has(q)) return;
    seen.add(q);
    out.push({ label: l, question: q });
  };
  if (Array.isArray(res.followUps)) {
    for (const item of res.followUps) {
      if (item && typeof item.question === 'string') {
        push(typeof item.label === 'string' ? item.label : item.question, item.question);
      }
    }
  }
  if (Array.isArray(res.suggestedActions)) {
    for (const action of res.suggestedActions) {
      const label = action?.actionName?.trim();
      if (label) push(label, label);
    }
  }
  if (Array.isArray(res.clarificationQuestions)) {
    for (const q of res.clarificationQuestions) {
      const label = q?.trim();
      if (label) push(label, label);
    }
  }
  return out.slice(0, 3);
}

function tryChartFollowUp(text: string): boolean {
  let lastChartMsg: DockMessage | undefined;
  for (let i = messages.value.length - 1; i >= 0; i -= 1) {
    const m = messages.value[i];
    if (m.role === 'assistant' && m.chartConfig?.option) {
      lastChartMsg = m;
      break;
    }
  }
  if (!lastChartMsg?.chartConfig) return false;
  const followUp = parseChartFollowUpCommand(text, lastChartMsg.chartConfig);
  if (!followUp) return false;

  const baseState = lastChartMsg.chartViewState ?? defaultChartViewState(lastChartMsg.chartConfig);
  const nextState: ChartViewState = { ...baseState, ...followUp.patch };
  const clonedChart = JSON.parse(JSON.stringify(lastChartMsg.chartConfig)) as BiChartConfig;

  messages.value.push({ id: nextMessageId(), role: 'user', text });
  messages.value.push({
    id: nextMessageId(),
    role: 'assistant',
    text: followUp.summary,
    chartConfig: clonedChart,
    chartViewState: nextState,
  });
  return true;
}

async function sendPrompt(overrideText?: string): Promise<void> {
  const text = (overrideText ?? draft.value).trim();
  if (!text || loading.value || !factoryId.value) return;

  restoreOpacity();
  expanded.value = true;
  if (!overrideText) draft.value = '';

  if (tryChartFollowUp(text)) {
    await scrollToBottom();
    return;
  }

  messages.value.push({ id: nextMessageId(), role: 'user', text });
  loading.value = true;
  await scrollToBottom();

  try {
    const res = await executeIntent(factoryId.value, text, {
      sessionId: sessionId.value,
      mode: 'READ',
    });
    if (res.sessionId) sessionId.value = res.sessionId;
    const msgId = nextMessageId();
    const chartConfig = extractChartConfig(res);
    messages.value.push({
      id: msgId,
      role: 'assistant',
      text: extractReplyText(res),
      suggestions: extractSuggestions(res),
      chartConfig,
      chartViewState: chartConfig ? defaultChartViewState(chartConfig) : undefined,
      navigateAction: extractNavigateAction(res),
    });
  } catch (err: unknown) {
    const errMsg = (err as { response?: { data?: { message?: string } }; message?: string })?.response?.data?.message
      || (err as { message?: string })?.message
      || t('common.dashboardAiDock.requestFailed');
    messages.value.push({
      id: nextMessageId(),
      role: 'assistant',
      text: errMsg,
      isError: true,
    });
  } finally {
    loading.value = false;
    await scrollToBottom();
  }
}

function resetConversation(): void {
  restoreOpacity();
  messages.value = [];
  sessionId.value = undefined;
  draft.value = '';
  expanded.value = false;
  void nextTick(() => inputRef.value?.focus());
}

function toggleExpanded(): void {
  restoreOpacity();
  expanded.value = !expanded.value;
  if (expanded.value) {
    void scrollToBottom();
  }
}

function handleInputKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    void sendPrompt();
  }
}
</script>

<template>
  <section
    v-if="canShow"
    ref="dockRef"
    class="dashboard-ai-dock"
    :class="{ 'is-translucent': isTranslucent, 'is-expanded': expanded && (messages.length > 0 || loading) }"
    :style="dockStyle"
    :aria-label="t('common.dashboardAiDock.ariaLabel')"
    data-testid="dashboard-ai-dock"
    @pointerdown="restoreOpacity"
    @focusin="restoreOpacity"
    @mouseenter="restoreOpacity"
  >
    <!-- Floating chat bubbles above input bar -->
    <div
      v-if="expanded && (messages.length > 0 || loading)"
      class="dock-bubbles-panel"
      data-testid="dashboard-ai-dock-bubbles"
    >
      <header class="dock-panel-header">
        <span class="dock-panel-title">
          <el-icon><MagicStick /></el-icon>
          <span>{{ t('common.dashboardAiDock.title') }}</span>
          <span class="dock-mode-badge" data-testid="dock-mode-badge">{{ t('common.dashboardAiDock.readOnlyBadge') }}</span>
        </span>
        <div class="dock-panel-actions">
          <button
            type="button"
            class="dock-icon-btn"
            data-testid="dashboard-ai-dock-reset"
            @click="resetConversation"
          >
            <el-icon><RefreshRight /></el-icon>
            <span>{{ t('common.dashboardAiDock.newConversation') }}</span>
          </button>
          <button
            type="button"
            class="dock-icon-btn"
            :aria-label="t('common.dashboardAiDock.collapse')"
            data-testid="dashboard-ai-dock-collapse"
            @click="toggleExpanded"
          >
            <el-icon><ArrowDown /></el-icon>
          </button>
        </div>
      </header>

      <div ref="scrollRef" class="dock-messages-scroll" role="log" aria-live="polite">
        <div
          v-for="msg in messages"
          :key="msg.id"
          class="dock-bubble-row"
          :class="msg.role === 'user' ? 'is-user' : 'is-assistant'"
          :data-testid="msg.role === 'user' ? 'dock-bubble-user' : 'dock-bubble-assistant'"
        >
          <div class="dock-bubble" :class="{ 'is-error': msg.isError }">
            <div
              v-if="msg.role === 'assistant' && !msg.isError"
              class="dock-bubble-text ai-answer-markdown"
              v-html="renderAiMarkdown(msg.text)"
            />
            <div v-else class="dock-bubble-text">{{ msg.text }}</div>
            <div
              v-if="msg.chartConfig"
              class="dock-chart-card"
              data-testid="dock-bubble-chart"
            >
              <InteractiveBiChart
                compact
                :chart-config="msg.chartConfig"
                :view-state="msg.chartViewState"
                @update:view-state="(s) => { msg.chartViewState = s; }"
                @follow-up="(q) => sendPrompt(q)"
              />
            </div>
            <div v-if="msg.navigateAction" class="dock-nav-row">
              <button
                type="button"
                class="dock-nav-btn"
                data-testid="dock-navigate-operate"
                @click="navigateTo(msg.navigateAction.destination)"
              >
                {{ msg.navigateAction.label }}
              </button>
            </div>
            <div v-if="msg.suggestions?.length" class="dock-suggestions">
              <button
                v-for="sug in msg.suggestions"
                :key="sug.question"
                type="button"
                class="dock-suggestion-chip"
                data-testid="dock-suggestion-chip"
                @click="sendPrompt(sug.question)"
              >
                {{ sug.label }}
              </button>
            </div>
          </div>
        </div>

        <div v-if="loading" class="dock-bubble-row is-assistant" data-testid="dock-bubble-loading">
          <div class="dock-bubble is-loading">
            <span class="typing-dot" />
            <span class="typing-dot" />
            <span class="typing-dot" />
            <span class="loading-label">{{ t('common.dashboardAiDock.thinking') }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Gemini-style floating bottom pill input bar -->
    <div class="dock-input-bar" data-testid="dashboard-ai-dock-bar">
      <span class="dock-brand-icon" aria-hidden="true">
        <el-icon><MagicStick /></el-icon>
      </span>
      <input
        ref="inputRef"
        v-model="draft"
        type="text"
        class="dock-input"
        :placeholder="t('common.dashboardAiDock.placeholder')"
        :disabled="loading"
        data-testid="dashboard-ai-dock-input"
        @focus="restoreOpacity"
        @keydown="handleInputKeydown"
      />
      <button
        v-if="messages.length > 0 && !expanded"
        type="button"
        class="dock-bar-pill-btn"
        :aria-label="t('common.dashboardAiDock.expand')"
        data-testid="dashboard-ai-dock-expand"
        @click="toggleExpanded"
      >
        <el-icon><ArrowUp /></el-icon>
        <span>{{ messages.length }}</span>
      </button>
      <button
        v-if="messages.length > 0 && !expanded"
        type="button"
        class="dock-bar-pill-btn"
        data-testid="dashboard-ai-dock-bar-reset"
        @click="resetConversation"
      >
        <el-icon><RefreshRight /></el-icon>
        <span>{{ t('common.dashboardAiDock.newConversation') }}</span>
      </button>
      <button
        type="button"
        class="dock-send-btn"
        :disabled="loading || !draft.trim()"
        :aria-label="t('common.dashboardAiDock.send')"
        data-testid="dashboard-ai-dock-send"
        @click="sendPrompt()"
      >
        <el-icon><Promotion /></el-icon>
      </button>
    </div>
  </section>
</template>

<style scoped>
.dashboard-ai-dock {
  position: fixed;
  bottom: max(20px, env(safe-area-inset-bottom));
  left: calc(var(--dock-sidebar-offset, 0px) + (100vw - var(--dock-sidebar-offset, 0px)) / 2);
  transform: translateX(-50%);
  width: min(680px, calc(100vw - var(--dock-sidebar-offset, 0px) - 240px));
  max-width: 680px;
  z-index: 95;
  display: flex;
  flex-direction: column;
  gap: 10px;
  opacity: 1;
  transition: opacity 0.22s ease, backdrop-filter 0.22s ease;
}

.dashboard-ai-dock.is-translucent {
  opacity: 0.42;
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
}

.dock-bubbles-panel {
  background: color-mix(in srgb, var(--cs-surface, #ffffff) 94%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--cs-border, #dce3ec);
  border-radius: 20px;
  box-shadow: 0 14px 36px rgba(15, 23, 42, 0.14);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.dock-panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid var(--cs-border, #dce3ec);
  background: var(--cs-surface-subtle, #f7f9fc);
}

.dock-panel-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--cs-text, #1a2332);
}

.dock-mode-badge {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  color: #0369a1;
  background: #e0f2fe;
  border: 1px solid #bae6fd;
}

.dock-nav-row {
  margin-top: 8px;
}

.dock-nav-btn {
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--cs-primary, #1b65a8);
  background: var(--cs-primary, #1b65a8);
  color: #ffffff;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}

.dock-nav-btn:hover {
  opacity: 0.92;
}

.dock-panel-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.dock-icon-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--cs-muted, #526278);
  font-size: 12px;
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease;
}

.dock-icon-btn:hover {
  background: var(--cs-primary-soft, #edf4fb);
  color: var(--cs-primary, #1b65a8);
}

.dock-messages-scroll {
  max-height: 360px;
  overflow-y: auto;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.dock-bubble-row {
  display: flex;
  width: 100%;
}

.dock-bubble-row.is-user {
  justify-content: flex-end;
}

.dock-bubble-row.is-assistant {
  justify-content: flex-start;
}

.dock-bubble {
  max-width: 86%;
  padding: 11px 15px;
  border-radius: 16px;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  font-size: 14.5px;
  line-height: 1.65;
  font-variant-numeric: tabular-nums;
  word-break: break-word;
}

.dock-bubble-text:not(.ai-answer-markdown) {
  white-space: pre-wrap;
}

.dock-bubble :deep(.ai-answer-markdown) {
  font-size: 14.5px;
  line-height: 1.65;
}

.dock-chart-card {
  margin-top: 10px;
  padding: 8px;
  border-radius: 12px;
  background: var(--cs-surface, #ffffff);
  border: 1px solid var(--cs-border, #dce3ec);
}

.dock-chart-canvas {
  width: 100%;
  height: 200px;
}

.dock-bubble-row.is-user .dock-bubble {
  background: var(--cs-primary, #1b65a8);
  color: #ffffff;
  border-bottom-right-radius: 4px;
}

.dock-bubble-row.is-assistant .dock-bubble {
  background: var(--cs-surface-subtle, #f4f7fb);
  color: var(--cs-text, #1a2332);
  border: 1px solid var(--cs-border, #dce3ec);
  border-bottom-left-radius: 4px;
}

.dock-bubble.is-error {
  border-color: var(--el-color-danger-light-5, #fab6b6);
  color: var(--el-color-danger, #d93025);
}

.dock-bubble.is-loading {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.loading-label {
  font-size: 12px;
  color: var(--cs-muted, #526278);
  margin-left: 2px;
}

.typing-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--cs-primary, #1b65a8);
  opacity: 0.45;
  animation: dock-pulse 1.2s infinite ease-in-out;
}

.typing-dot:nth-child(2) { animation-delay: 0.2s; }
.typing-dot:nth-child(3) { animation-delay: 0.4s; }

@keyframes dock-pulse {
  0%, 80%, 100% { opacity: 0.3; transform: scale(0.85); }
  40% { opacity: 1; transform: scale(1.1); }
}

.dock-suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.dock-suggestion-chip {
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--cs-border, #dce3ec);
  background: var(--cs-surface, #ffffff);
  color: var(--cs-primary, #1b65a8);
  font-size: 12px;
  cursor: pointer;
}

.dock-suggestion-chip:hover {
  background: var(--cs-primary-soft, #edf4fb);
}

.dock-input-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px 8px 16px;
  background: color-mix(in srgb, var(--cs-surface, #ffffff) 96%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--cs-border, #d0dae6);
  border-radius: 999px;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.12);
}

.dock-input-bar:focus-within {
  border-color: var(--cs-primary, #1b65a8);
  box-shadow: 0 10px 30px rgba(27, 101, 168, 0.18);
}

.dock-brand-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--cs-primary, #1b65a8);
  font-size: 18px;
  flex-shrink: 0;
}

.dock-input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 14px;
  color: var(--cs-text, #1a2332);
  padding: 6px 4px;
}

.dock-input::placeholder {
  color: var(--cs-muted, #6b7c93);
}

.dock-bar-pill-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  border: 1px solid var(--cs-border, #dce3ec);
  border-radius: 999px;
  background: var(--cs-surface-subtle, #f7f9fc);
  color: var(--cs-muted, #526278);
  font-size: 12px;
  cursor: pointer;
  white-space: nowrap;
}

.dock-bar-pill-btn:hover {
  color: var(--cs-primary, #1b65a8);
  border-color: var(--cs-primary, #1b65a8);
}

.dock-send-btn {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: 0;
  background: var(--cs-primary, #1b65a8);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: opacity 0.16s ease, transform 0.16s ease;
}

.dock-send-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.dock-send-btn:not(:disabled):hover {
  transform: scale(1.04);
}

@media (max-width: 960px) {
  .dashboard-ai-dock {
    left: 50%;
    width: calc(100vw - 32px);
    bottom: max(76px, calc(64px + env(safe-area-inset-bottom)));
  }
}

@media (prefers-reduced-motion: reduce) {
  .dashboard-ai-dock,
  .dock-send-btn {
    transition: none;
  }
  .typing-dot {
    animation: none;
  }
}
</style>
