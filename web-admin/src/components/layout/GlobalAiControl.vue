<script setup lang="ts">
import { canStartDemo } from '@/demo/demoCapability';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { i18n } from '@/i18n';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore, type ModuleName } from '@/store/modules/permission';
import { nativePlayback } from '@/demo/f006NativeRuntime';
import { sandboxSession } from '@/demo/f006Sandbox';
import {
  pageAgentState as state, installPageAgent, startGlobalPageAgent,
  pauseGlobalPageAgent, continueGlobalPageAgent, nextGlobalPageModule, endGlobalPageAgent,
} from '@/ai/pageAgentRuntime';
import CompatAlert from '@/components/compat/CompatAlert.vue';
import CompatButton from '@/components/compat/CompatButton.vue';
import CompatCheckbox from '@/components/compat/CompatCheckbox.vue';
import CompatDialog from '@/components/compat/CompatDialog.vue';
import CompatInput from '@/components/compat/CompatInput.vue';
import CompatPopover from '@/components/compat/CompatPopover.vue';

const props = defineProps<{ bootstrapReady: boolean }>();
const router = useRouter();
const { t } = i18n.global;
const auth = useAuthStore();
const permissions = usePermissionStore();
const open = ref(false);
const prompt = ref('');
const answer = ref('');
const sandbox = ref(true);
const localError = ref('');
let dispose: (() => void) | undefined;
const toolbar = ref<HTMLElement>();
let resize: ResizeObserver | undefined;
const canSandbox = computed(() => canStartDemo(auth.factoryId, auth.user?.id, auth.currentRole));
const canUse = computed(() => canSandbox.value && ['procurement', 'sales', 'warehouse', 'inventory', 'production'].some(module => permissions.canWrite(module as ModuleName)));
const hasTask = computed(() => state.active || state.scope !== null || state.phase === 'preparing' || state.phase === 'ending');
const scopeMatches = computed(() => !state.scope || state.scope.factoryId === auth.factoryId && state.scope.actorId === String(auth.user?.id) && (!state.scope.role || state.scope.role === auth.currentRole));
const waiting = computed(() => state.phase === 'awaiting-next');
const canContinue = computed(() => state.active && !state.uncertain && ['paused', 'needs-input', 'error'].includes(state.phase));
const busy = computed(() => state.businessPending || state.phase === 'preparing' || state.phase === 'ending');
const statusLabel = computed(() => ({
  idle: t('common.globalAiControl.phase.idle'),
  preparing: t('common.globalAiControl.phase.preparing'),
  planning: t('common.globalAiControl.phase.planning'),
  preview: t('common.globalAiControl.phase.preview'),
  acting: t('common.globalAiControl.phase.acting'),
  paused: t('common.globalAiControl.phase.paused'),
  submitting: t('common.globalAiControl.phase.submitting'),
  'awaiting-next': t('common.globalAiControl.phase.awaitingNext'),
  'needs-input': t('common.globalAiControl.phase.needsInput'),
  complete: t('common.globalAiControl.phase.complete'),
  error: t('common.globalAiControl.phase.error'),
  ending: t('common.globalAiControl.phase.ending'),
}[state.phase]));
const scopeLabel = computed(() => (state.scope?.sandboxId || state.phase === 'preparing' ? t('common.globalAiControl.scope.sandbox') : t('common.globalAiControl.scope.live')));
const events = computed(() => [...state.events].reverse());
function showStart(): void { localError.value = ''; prompt.value = ''; sandbox.value = canSandbox.value || Boolean(sandboxSession.value); open.value = true; }
async function start(): Promise<void> {
  localError.value = '';
  try { await startGlobalPageAgent(prompt.value, canSandbox.value && sandbox.value); open.value = false; }
  catch (error) { localError.value = error instanceof Error ? error.message : t('common.globalAiControl.error.startFailed'); }
}
function continueTask(): void {
  continueGlobalPageAgent(answer.value);
  answer.value = '';
}
async function end(clear = Boolean(state.scope?.sandboxId)): Promise<void> {
  localError.value = '';
  try { await endGlobalPageAgent(clear); }
  catch (error) { localError.value = error instanceof Error ? error.message : t('common.globalAiControl.error.endFailed'); }
}
function sizeToolbar(): void {
  const active = hasTask.value && !nativePlayback.enabled;
  document.body.classList.toggle('global-page-agent-active', active);
  if (active && toolbar.value) document.body.style.setProperty('--page-agent-height', `${Math.ceil(toolbar.value.getBoundingClientRect().height)}px`);
  else document.body.style.removeProperty('--page-agent-height');
}
watch([hasTask, () => state.phase], sizeToolbar, { flush: 'post' });
onMounted(() => {
  dispose = installPageAgent(router);
  if (typeof ResizeObserver !== 'undefined') { resize = new ResizeObserver(sizeToolbar); if (toolbar.value) resize.observe(toolbar.value); }
  sizeToolbar();
});
onBeforeUnmount(() => { resize?.disconnect(); dispose?.(); document.body.classList.remove('global-page-agent-active'); document.body.style.removeProperty('--page-agent-height'); });
</script>

<template>
  <Teleport to="body" :disabled="!hasTask">
  <section v-if="(canUse || hasTask) && !nativePlayback.enabled" ref="toolbar" class="global-ai-control" :class="{ 'is-active': hasTask }" data-ai-page-agent data-testid="global-ai-control" :data-agent-phase="state.phase" :data-agent-step="state.moduleStep" :data-agent-pending="state.businessPending" :aria-busy="busy">
    <template v-if="!scopeMatches">
      <strong>{{ t('common.globalAiControl.scopeChanged') }}</strong>
      <CompatButton size="small" :disabled="state.businessPending" @click="end(false)">{{ t('common.globalAiControl.handBack') }}</CompatButton>
    </template>
    <template v-else-if="!hasTask">
      <strong>{{ t('common.globalAiControl.phase.idle') }}</strong>
      <span class="idle-hint">{{ t('common.globalAiControl.idleHint') }}</span>
      <CompatButton type="primary" size="small" :disabled="!props.bootstrapReady" data-testid="global-ai-open" @click="showStart">{{ t('common.globalAiControl.start') }}</CompatButton>
    </template>
    <template v-else>
      <div class="agent-status" role="status" aria-live="polite">
        <strong>{{ statusLabel }}</strong>
        <span class="agent-scope">{{ auth.factoryId }} · {{ scopeLabel }} · {{ t('common.globalAiControl.moduleStep', { step: state.moduleStep }) }}</span>
        <span class="agent-stage">{{ localError || state.error || state.stage }}<template v-if="state.remaining"> · {{ t('common.globalAiControl.seconds', { seconds: state.remaining }) }}</template></span>
      </div>
      <div class="agent-buttons">
        <CompatButton v-if="canContinue" type="primary" size="small" data-testid="global-ai-continue" @click="continueTask">{{ t('common.globalAiControl.continue') }}</CompatButton>
        <CompatButton v-else size="small" :disabled="!state.active || busy || waiting || state.phase === 'complete'" data-testid="global-ai-pause" @click="pauseGlobalPageAgent">{{ t('common.globalAiControl.pause') }}</CompatButton>
        <CompatButton type="success" size="small" :disabled="!waiting || busy || state.uncertain" data-testid="global-ai-next" @click="nextGlobalPageModule">{{ t('common.globalAiControl.nextModule') }}</CompatButton>
        <CompatPopover placement="bottom-end" :width="520" trigger="click" :teleported="false">
          <template #reference><CompatButton size="small" data-testid="global-ai-history">{{ t('common.globalAiControl.historyBtn', { count: state.events.length }) }}</CompatButton></template>
          <div data-ai-page-agent class="agent-history" :aria-label="t('common.globalAiControl.historyAria')">
            <p class="history-goal">{{ t('common.globalAiControl.historyGoal', { goal: state.goal }) }}</p>
            <ol>
              <li v-for="(event, index) in events" :key="event.at + index">
                <time>{{ new Date(event.at).toLocaleTimeString('zh-CN', { hour12: false }) }}</time>
                <span>{{ event.text }}</span>
                <small v-if="event.before !== undefined || event.after !== undefined">{{ event.before || t('common.globalAiControl.emptyValue') }} → {{ event.after || t('common.globalAiControl.emptyValue') }}</small>
              </li>
            </ol>
            <p v-if="!events.length">{{ t('common.globalAiControl.historyEmpty') }}</p>
          </div>
        </CompatPopover>
        <CompatButton v-if="!state.uncertain && (state.phase === 'error' || state.phase === 'needs-input' || state.phase === 'paused')" size="small" :disabled="busy" @click="end(false)">{{ t('common.globalAiControl.handBack') }}</CompatButton>
        <CompatButton type="warning" size="small" :loading="state.phase === 'ending'" :disabled="busy" data-testid="global-ai-end" @click="end()">{{ state.scope?.sandboxId ? t('common.globalAiControl.endClearSandbox') : t('common.globalAiControl.endOperation') }}</CompatButton>
      </div>
      <div v-if="state.phase === 'needs-input' || state.phase === 'paused'" class="agent-answer">
        <CompatInput v-model="answer" :aria-label="t('common.globalAiControl.answerAria')" :placeholder="t('common.globalAiControl.answerPlaceholder')" :maxlength="3000" @keyup.enter="continueTask" />
      </div>
    </template>
    <CompatDialog v-model="open" :title="t('common.globalAiControl.dialogTitle')" width="min(620px, 94vw)" :close-on-click-modal="false" :close-on-press-escape="state.phase !== 'preparing'" :show-close="state.phase !== 'preparing'" data-ai-page-agent append-to-body>
      <div data-ai-page-agent>
        <p class="dialog-intro">{{ t('common.globalAiControl.dialogIntro') }}</p>
        <CompatInput v-model="prompt" type="textarea" :rows="5" :maxlength="3000" show-word-limit :aria-label="t('common.globalAiControl.taskAria')" :placeholder="t('common.globalAiControl.taskPlaceholder')" :disabled="state.phase === 'preparing'" />
        <CompatCheckbox v-if="canSandbox" v-model="sandbox" disabled>{{ t('common.globalAiControl.sandboxLabel') }}</CompatCheckbox>
        <p class="scope-hint">{{ t('common.globalAiControl.sandboxHint') }}</p>
        <CompatAlert v-if="localError" :title="localError" type="error" :closable="false" />
        <p v-if="state.phase === 'preparing'" role="status">{{ state.stage }}</p>
      </div>
      <template #footer>
        <CompatButton :disabled="state.phase === 'preparing'" @click="open = false">{{ t('common.globalAiControl.cancel') }}</CompatButton>
        <CompatButton type="primary" :disabled="!prompt.trim() || !props.bootstrapReady" :loading="state.phase === 'preparing'" data-testid="global-ai-start" @click="start">{{ t('common.globalAiControl.startExec') }}</CompatButton>
      </template>
    </CompatDialog>
  </section>
  </Teleport>
</template>

<style scoped>
.global-ai-control { display:flex; align-items:center; flex-wrap:wrap; gap:8px 16px; padding:10px 20px; background:var(--el-fill-color-light,#f5f7fa); border-bottom:1px solid var(--el-border-color-light,#e4e7ed); font-size:13px; }
.global-ai-control.is-active { position:fixed; top:0; left:0; right:0; z-index:10000; box-sizing:border-box; }
.global-ai-control>strong { color:var(--el-color-primary,var(--cs-primary)); white-space:nowrap; }
.idle-hint { color:var(--el-text-color-secondary,#909399); flex:1; }
.agent-status { display:flex; flex:1; align-items:center; flex-wrap:wrap; gap:6px 12px; min-width:220px; }
.agent-scope { color:var(--el-text-color-secondary,#909399); font-size:12px; }
.agent-stage { flex-basis:100%; line-height:1.5; overflow-wrap:anywhere; }
.agent-buttons { display:flex; gap:6px; flex-wrap:wrap; align-items:center; }
.agent-buttons :deep(.el-button + .el-button) { margin-left:0; }
.agent-answer { flex-basis:100%; max-width:800px; }
.agent-history { max-height:400px; overflow:auto; font-size:13px; }
.history-goal { margin:0 0 12px; white-space:pre-wrap; overflow-wrap:anywhere; }
.agent-history ol { margin:0; padding-left:20px; }
.agent-history li { margin:0 0 12px; }
.agent-history time { color:var(--el-text-color-secondary,#909399); margin-right:8px; }
.agent-history small { display:block; margin-top:4px; color:var(--el-text-color-secondary,#909399); overflow-wrap:anywhere; }
.dialog-intro,.scope-hint { color:var(--el-text-color-regular,#606266); line-height:1.6; }
.scope-hint { font-size:12px; }
@media(max-width:800px) { .global-ai-control { padding:10px 12px; } .agent-buttons { width:100%; } }
</style>

<style>
body.global-page-agent-active { padding-top:var(--page-agent-height,80px); }
body.global-page-agent-active .app-sidebar { top:var(--page-agent-height,80px); height:calc(100vh - var(--page-agent-height,80px)); }
body.global-page-agent-active .app-header { top:var(--page-agent-height,80px); }
body.global-page-agent-active .el-dialog.is-fullscreen { margin-top:var(--page-agent-height,80px); height:calc(100vh - var(--page-agent-height,80px)); }
body.global-page-agent-active .el-drawer { top:var(--page-agent-height,80px); height:calc(100vh - var(--page-agent-height,80px)); }
.page-agent-current-control { outline:3px solid var(--el-color-primary,var(--cs-primary))!important; outline-offset:4px; }
.global-ai-event-popover { max-width:calc(100vw - 32px); }
@media(prefers-reduced-motion:reduce) { .page-agent-current-control { scroll-behavior:auto; } }
</style>
