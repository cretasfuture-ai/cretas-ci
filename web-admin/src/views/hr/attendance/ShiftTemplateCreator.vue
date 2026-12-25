<script setup lang="ts">
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatTag,
  type CompatFormInstance,
  type CompatFormRules,
} from '@/components/compat';
import { useHrFeedback } from '../hrFeedback';
import { computed, reactive, ref, onMounted, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { loadLocaleModule } from '@/i18n';
import { createShiftTemplate, getShiftTemplateAccess, listShiftTemplates } from '@/api/hrShiftAssignment';

const props = defineProps<{ factoryId: string | null | undefined }>();
const emit = defineEmits<{ created: [] }>();
const { t } = useI18n();
const { notify } = useHrFeedback();

const accessChecked = ref(false);
const templateCanWrite = ref(false);
const templateDialogVisible = ref(false);
const templateSubmitting = ref(false);
const templateFormRef = ref<CompatFormInstance>();
const templates = ref<Array<{ id: string; shiftCode: string; shiftName: string; startTime: string; endTime: string }>>([]);
let loadSequence = 0;
const templateForm = reactive({ shiftCode: '', shiftName: '', startTime: '', endTime: '' });
const timePattern = /^([01]\d|2[0-3]):[0-5]\d$/;
const differentTime = {
  validator: (_rule: unknown, value: unknown, callback: (error?: Error) => void) => {
    if (typeof value === 'string' && value && value === templateForm.startTime) callback(new Error(t('hr.shiftTemplate.timeMustDiffer')));
    else callback();
  },
  trigger: 'blur',
};
const templateRules = computed<CompatFormRules>(() => ({
  shiftCode: [{ required: true, message: t('hr.shiftTemplate.codeRequired'), trigger: 'blur' }],
  shiftName: [{ required: true, message: t('hr.shiftTemplate.nameRequired'), trigger: 'blur' }],
  startTime: [
    { required: true, message: t('hr.shiftTemplate.startRequired'), trigger: 'blur' },
    { pattern: timePattern, message: t('hr.shiftTemplate.timeFormat'), trigger: 'blur' },
  ],
  endTime: [
    { required: true, message: t('hr.shiftTemplate.endRequired'), trigger: 'blur' },
    { pattern: timePattern, message: t('hr.shiftTemplate.timeFormat'), trigger: 'blur' },
    differentTime,
  ],
}));

const localeReady = ref(false);
async function loadAccess() {
  const sequence = ++loadSequence;
  accessChecked.value = false;
  templateCanWrite.value = false;
  templates.value = [];
  if (!props.factoryId) return;
  try {
    const response = await getShiftTemplateAccess(props.factoryId);
    if (sequence !== loadSequence) return;
    templateCanWrite.value = response.success === true && response.data?.canWrite === true;
    if (templateCanWrite.value) {
      const templatesResponse = await listShiftTemplates(props.factoryId);
      if (sequence !== loadSequence) return;
      if (templatesResponse.success && templatesResponse.data) templates.value = templatesResponse.data;
    }
  } catch {
    if (sequence === loadSequence) templateCanWrite.value = false;
  } finally {
    if (sequence === loadSequence) accessChecked.value = true;
  }
}

onMounted(async () => {
  // The scheduling route does not preload the HR catalog.
  await loadLocaleModule('hr');
  localeReady.value = true;
  await loadAccess();
});
watch(() => props.factoryId, () => {
  templateDialogVisible.value = false;
  resetForm();
  if (localeReady.value) void loadAccess();
});

function resetForm() {
  Object.assign(templateForm, { shiftCode: '', shiftName: '', startTime: '', endTime: '' });
  templateFormRef.value?.clearValidate();
}

function open() {
  if (!templateCanWrite.value) {
    notify.warning(t('hr.shiftTemplate.permissionDenied'));
    return;
  }
  resetForm();
  templateDialogVisible.value = true;
}

async function submit() {
  if (templateSubmitting.value) return;
  const savedFactoryId = props.factoryId;
  const savedSequence = loadSequence;
  if (!templateCanWrite.value || !savedFactoryId) {
    notify.warning(t('hr.shiftTemplate.permissionDenied'));
    return;
  }
  templateSubmitting.value = true;
  const valid = await templateFormRef.value?.validate().catch(() => false);
  if (!valid) {
    templateSubmitting.value = false;
    return;
  }
  if (savedFactoryId !== props.factoryId || savedSequence !== loadSequence) {
    templateSubmitting.value = false;
    return;
  }
  try {
    const response = await createShiftTemplate(savedFactoryId, {
      shiftCode: templateForm.shiftCode.trim(),
      shiftName: templateForm.shiftName.trim(),
      startTime: templateForm.startTime,
      endTime: templateForm.endTime,
    });
    if (savedFactoryId !== props.factoryId || savedSequence !== loadSequence) return;
    if (response.success && response.data) {
      templateDialogVisible.value = false;
      notify.success(t('hr.shiftTemplate.created'));
      emit('created');
      try {
        const templatesResponse = await listShiftTemplates(savedFactoryId);
        if (savedFactoryId === props.factoryId && savedSequence === loadSequence && templatesResponse.success && templatesResponse.data) {
          templates.value = templatesResponse.data;
        }
      } catch {
        if (savedSequence === loadSequence) notify.warning(t('hr.shiftTemplate.refreshFailed'));
      }
    } else if (!response.success) {
      notify.error(response.message || t('hr.shiftTemplate.createFailed'));
    }
  } catch {
    if (savedSequence === loadSequence) notify.error(t('hr.shiftTemplate.createFailed'));
  } finally {
    templateSubmitting.value = false;
  }
}
</script>

<template>
  <div class="shift-template-tools">
    <CompatButton v-if="accessChecked && templateCanWrite" type="success" @click="open">
      {{ t('hr.shiftTemplate.createButton') }}
    </CompatButton>
    <CompatTag v-for="template in templates" :key="template.id" size="small" type="info">
      {{ template.shiftCode }} · {{ template.shiftName }} ({{ template.startTime.slice(0, 5) }}-{{ template.endTime.slice(0, 5) }})
    </CompatTag>
  </div>
  <CompatDialog v-if="localeReady" v-model="templateDialogVisible" :title="t('hr.shiftTemplate.dialogTitle')" width="min(520px, 94vw)" @closed="resetForm">
    <CompatForm ref="templateFormRef" :model="templateForm" :rules="templateRules" label-width="110px">
      <CompatFormItem :label="t('hr.shiftTemplate.codeLabel')" prop="shiftCode">
        <CompatInput v-model="templateForm.shiftCode" :placeholder="t('hr.shiftTemplate.codePlaceholder')" maxlength="30" show-word-limit />
      </CompatFormItem>
      <CompatFormItem :label="t('hr.shiftTemplate.nameLabel')" prop="shiftName">
        <CompatInput v-model="templateForm.shiftName" :placeholder="t('hr.shiftTemplate.namePlaceholder')" maxlength="100" show-word-limit />
      </CompatFormItem>
      <CompatFormItem :label="t('hr.shiftTemplate.startLabel')" prop="startTime">
        <CompatInput v-model="templateForm.startTime" type="time" :placeholder="t('hr.shiftTemplate.timePlaceholder')" style="width:100%" />
      </CompatFormItem>
      <CompatFormItem :label="t('hr.shiftTemplate.endLabel')" prop="endTime">
        <CompatInput v-model="templateForm.endTime" type="time" :placeholder="t('hr.shiftTemplate.timePlaceholder')" style="width:100%" />
      </CompatFormItem>
    </CompatForm>
    <template #footer>
      <CompatButton @click="templateDialogVisible = false">{{ t('hr.shiftTemplate.cancel') }}</CompatButton>
      <CompatButton type="primary" :loading="templateSubmitting" @click="submit">{{ t('hr.shiftTemplate.save') }}</CompatButton>
    </template>
  </CompatDialog>
</template>

<style scoped>
.shift-template-tools { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; max-width: 100%; max-height: 96px; overflow: auto; max-width: 560px; }
</style>
