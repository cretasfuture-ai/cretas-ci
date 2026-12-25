<template>
  <CompatDrawer
    :model-value="visible"
    :title="`工序时限 · ${processName || '未命名工序'}`"
    direction="rtl"
    size="480px"
    append-to-body
    :before-close="handleBeforeClose"
    data-testid="time-limit-drawer"
    @update:model-value="(value: boolean) => !value && handleBeforeClose(() => emit('update:visible', false))"
  >
    <div class="time-limit-drawer">
      <p class="time-limit-drawer__scope" data-testid="time-limit-drawer-scope">
        给投入的料定一个「最多放多久」。不打开就是不限时。
        默认超时只警告：照常投料，系统记一条超时记录供复盘。
        本厂在「业务阈值」把「工序时限超时拦不拦领用」设为 1（超时拦截）后，超时的料才不能领用，要质检员复检放行或判不合格。
      </p>
      <section
        v-for="(port, index) in ports"
        :key="port.portId"
        class="time-limit-card"
        :class="{ 'is-enabled': drafts[index]?.enabled }"
        :data-testid="`time-limit-port-${port.portId}`"
      >
        <template v-if="drafts[index]">
          <div class="time-limit-card__head">
            <span class="time-limit-card__name" :title="port.materialName">{{ port.materialName || `投入 ${index + 1}` }}</span>
            <CompatSwitch
              :model-value="drafts[index].enabled"
              :disabled="!canWrite"
              inline-prompt
              active-text="限时"
              inactive-text="不限"
              :aria-label="`${port.materialName || `投入 ${index + 1}`} 是否限时`"
              data-testid="time-limit-enabled"
              @update:model-value="(value) => { drafts[index].enabled = Boolean(value); }"
            />
          </div>
          <CompatForm v-if="drafts[index].enabled" class="time-limit-card__form" label-width="156px" label-position="left" size="small">
            <CompatFormItem label="时限(分钟)" required>
              <CompatInputNumber
                class="time-limit-card__control"
                :model-value="drafts[index].maxMinutes"
                :disabled="!canWrite"
                :min="1"
                :precision="0"
                :controls="false"
                data-testid="time-limit-max"
                @update:model-value="(value) => { drafts[index].maxMinutes = value ?? null; }"
              />
            </CompatFormItem>
            <CompatFormItem label="临近提醒(分钟)">
              <CompatInputNumber
                class="time-limit-card__control"
                :model-value="drafts[index].warnMinutes"
                :disabled="!canWrite"
                :min="1"
                :precision="0"
                :controls="false"
                placeholder="不提醒就留空"
                data-testid="time-limit-warn"
                @update:model-value="(value) => { drafts[index].warnMinutes = value ?? null; }"
              />
            </CompatFormItem>
            <CompatFormItem label="起算点">
              <CompatSelect v-model="drafts[index].startEvent" class="time-limit-card__control" :disabled="!canWrite" :teleported="false" data-testid="time-limit-start">
                <CompatOption v-for="option in startEventOptions(port.raw)" :key="option.value" :label="option.label" :value="option.value" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="允许冷藏暂停">
              <CompatSwitch
                :model-value="drafts[index].pauseAllowed"
                :disabled="!canWrite"
                data-testid="time-limit-pause"
                @update:model-value="(value) => { drafts[index].pauseAllowed = Boolean(value); }"
              />
            </CompatFormItem>
            <CompatFormItem v-if="drafts[index].pauseAllowed" label="最多暂停(分钟)">
              <CompatInputNumber
                class="time-limit-card__control"
                :model-value="drafts[index].maxPauseMinutes"
                :disabled="!canWrite"
                :min="1"
                :precision="0"
                :controls="false"
                placeholder="不封顶就留空"
                data-testid="time-limit-max-pause"
                @update:model-value="(value) => { drafts[index].maxPauseMinutes = value ?? null; }"
              />
            </CompatFormItem>
            <CompatFormItem label="混批">
              <CompatSelect v-model="drafts[index].mixRule" class="time-limit-card__control" :disabled="!canWrite" :teleported="false" data-testid="time-limit-mix">
                <CompatOption v-for="option in MIX_RULE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="拆批">
              <CompatSelect v-model="drafts[index].splitRule" class="time-limit-card__control" :disabled="!canWrite" :teleported="false" data-testid="time-limit-split">
                <CompatOption v-for="option in SPLIT_RULE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="回料">
              <CompatSelect v-model="drafts[index].reworkRule" class="time-limit-card__control" :disabled="!canWrite" :teleported="false" data-testid="time-limit-rework">
                <CompatOption v-for="option in REWORK_RULE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="回料时限(分钟)">
              <CompatInputNumber
                class="time-limit-card__control"
                :model-value="drafts[index].reworkMaxMinutes"
                :disabled="!canWrite"
                :min="1"
                :precision="0"
                :controls="false"
                placeholder="留空同上面的时限"
                data-testid="time-limit-rework-max"
                @update:model-value="(value) => { drafts[index].reworkMaxMinutes = value ?? null; }"
              />
            </CompatFormItem>
            <CompatFormItem label="复检放行有效期(分钟)">
              <CompatInputNumber
                class="time-limit-card__control"
                :model-value="drafts[index].recheckValidMinutes"
                :disabled="!canWrite"
                :min="1"
                :precision="0"
                :controls="false"
                placeholder="留空就是放行后不再限时"
                data-testid="time-limit-recheck"
                @update:model-value="(value) => { drafts[index].recheckValidMinutes = value ?? null; }"
              />
            </CompatFormItem>
          </CompatForm>
          <p v-if="problems[index]" class="time-limit-card__problem" data-testid="time-limit-problem">{{ problems[index] }}</p>
        </template>
      </section>
    </div>

    <template #footer>
      <CompatButton data-testid="time-limit-cancel" @click="handleBeforeClose(() => emit('update:visible', false))">取消</CompatButton>
      <CompatButton
        type="primary"
        :disabled="!canWrite || hasProblem"
        data-testid="time-limit-save"
        @click="save"
      >保存</CompatButton>
    </template>
  </CompatDrawer>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import {
  CompatButton,
  CompatDrawer,
  CompatForm,
  CompatFormItem,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatSwitch,
} from '@/components/compat';
import { useSystemFeedback } from '../../systemFeedback';
import type { WorkflowPortTimeLimit } from '@/api/processTimeLimit';
import {
  MIX_RULE_OPTIONS,
  REWORK_RULE_OPTIONS,
  SPLIT_RULE_OPTIONS,
  draftFromLimit,
  limitFromDraft,
  startEventOptions,
  timeLimitProblem,
  type TimeLimitDraft,
  type TimeLimitPortRow,
} from './workflowTimeLimit';

const { confirmBox } = useSystemFeedback();
const props = defineProps<{
  visible: boolean;
  canWrite: boolean;
  processName: string;
  ports: TimeLimitPortRow[];
}>();

const emit = defineEmits<{
  'update:visible': [visible: boolean];
  /** portId → 配置; null = 不限时。 */
  save: [limits: Record<string, WorkflowPortTimeLimit | null>];
}>();

const drafts = ref<TimeLimitDraft[]>([]);
const initialSnapshot = ref('');
const snapshot = () => JSON.stringify(drafts.value);

watch(() => props.visible, (visible) => {
  if (!visible) return;
  drafts.value = props.ports.map((port) => draftFromLimit(port.limit, port.raw));
  initialSnapshot.value = snapshot();
}, { immediate: true });

const problems = computed(() => drafts.value.map((draft, index) => (draft.enabled
  ? timeLimitProblem({
    maxMinutes: draft.maxMinutes,
    warnMinutes: draft.warnMinutes,
    startEvent: draft.startEvent,
    maxPauseMinutes: draft.pauseAllowed ? draft.maxPauseMinutes : null,
    reworkMaxMinutes: draft.reworkMaxMinutes,
    recheckValidMinutes: draft.recheckValidMinutes,
  }, props.ports[index]?.raw ?? false)
  : null)));
const hasProblem = computed(() => problems.value.some((problem) => problem != null));

function save(): void {
  if (hasProblem.value) return;
  emit('save', Object.fromEntries(props.ports.map((port, index) => [port.portId, limitFromDraft(drafts.value[index])])));
  initialSnapshot.value = snapshot();
  emit('update:visible', false);
}

function handleBeforeClose(done: () => void): void {
  if (snapshot() === initialSnapshot.value) { done(); return; }
  confirmBox('工序时限有未保存的修改，确认放弃？', '放弃修改', {
    type: 'warning', confirmButtonText: '放弃', cancelButtonText: '继续编辑',
  }).then(() => done()).catch(() => { /* 继续编辑 */ });
}
</script>

<style scoped>
.time-limit-drawer { display: flex; flex-direction: column; gap: 12px; }
.time-limit-drawer__scope { margin: 0; color: #667085; font-size: 12px; line-height: 1.6; }
.time-limit-card { padding: 8px 10px; border: 1px solid #e6ebf2; border-radius: 8px; background: #fff; }
/* 已开不只靠颜色: 开关本身 + 左侧色条 + 展开的表单。 */
.time-limit-card.is-enabled { border-color: var(--cs-primary); border-left-width: 4px; }
.time-limit-card__head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.time-limit-card__name {
  flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  color: #1f2d3d; font-size: 13px; font-weight: 700;
}
.time-limit-card__form { margin-top: 8px; }
.time-limit-card__control { width: 100%; }
.time-limit-card__control :deep(input) { text-align: left; }
.time-limit-card__problem { margin: 4px 0 0; color: #c0392b; font-size: 12px; }
</style>
