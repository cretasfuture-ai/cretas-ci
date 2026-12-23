<script setup lang="ts">
import { computed, reactive, ref, onMounted, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { loadLocaleModule } from '@/i18n';
import type { FormInstance, FormItemRule, FormRules } from 'element-plus';
import { ElMessage } from 'element-plus';
import { createShiftTemplate, getShiftTemplateAccess, listShiftTemplates } from '@/api/hrShiftAssignment';

const props = defineProps<{ factoryId: string | null | undefined }>();
const emit = defineEmits<{ created: [] }>();
const { t } = useI18n();

const accessChecked = ref(false);
const templateCanWrite = ref(false);
const templateDialogVisible = ref(false);
const templateSubmitting = ref(false);
const templateFormRef = ref<FormInstance>();
const templates = ref<Array<{ id: string; shiftCode: string; shiftName: string; startTime: string; endTime: string }>>([]);
let loadSequence = 0;
const templateForm = reactive({ shiftCode: '', shiftName: '', startTime: '', endTime: '' });
const timePattern = /^([01]\d|2[0-3]):[0-5]\d$/;
const differentTime: FormItemRule = {
  validator: (_rule, value, callback) => {
    if (typeof value === 'string' && value && value === templateForm.startTime) callback(new Error(t('hr.shiftTemplate.timeMustDiffer')));
    else callback();
  },
  trigger: 'blur',
};
const templateRules = computed<FormRules>(() => ({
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
    ElMessage.warning(t('hr.shiftTemplate.permissionDenied'));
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
    ElMessage.warning(t('hr.shiftTemplate.permissionDenied'));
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
      ElMessage.success(t('hr.shiftTemplate.created'));
      emit('created');
      try {
        const templatesResponse = await listShiftTemplates(savedFactoryId);
        if (savedFactoryId === props.factoryId && savedSequence === loadSequence && templatesResponse.success && templatesResponse.data) {
          templates.value = templatesResponse.data;
        }
      } catch {
        if (savedSequence === loadSequence) ElMessage.warning(t('hr.shiftTemplate.refreshFailed'));
      }
    } else if (!response.success) {
      ElMessage.error(response.message || t('hr.shiftTemplate.createFailed'));
    }
  } catch {
    if (savedSequence === loadSequence) ElMessage.error(t('hr.shiftTemplate.createFailed'));
  } finally {
    templateSubmitting.value = false;
  }
}
</script>

<template>
  <div class="shift-template-tools">
    <el-button v-if="accessChecked && templateCanWrite" type="success" @click="open">
      {{ t('hr.shiftTemplate.createButton') }}
    </el-button>
    <el-tag v-for="template in templates" :key="template.id" size="small" type="info">
      {{ template.shiftCode }} · {{ template.shiftName }} ({{ template.startTime.slice(0, 5) }}-{{ template.endTime.slice(0, 5) }})
    </el-tag>
  </div>
  <el-dialog v-if="localeReady" v-model="templateDialogVisible" :title="t('hr.shiftTemplate.dialogTitle')" width="min(520px, 94vw)" @closed="resetForm">
    <el-form ref="templateFormRef" :model="templateForm" :rules="templateRules" label-width="110px">
      <el-form-item :label="t('hr.shiftTemplate.codeLabel')" prop="shiftCode">
        <el-input v-model="templateForm.shiftCode" :placeholder="t('hr.shiftTemplate.codePlaceholder')" maxlength="30" show-word-limit />
      </el-form-item>
      <el-form-item :label="t('hr.shiftTemplate.nameLabel')" prop="shiftName">
        <el-input v-model="templateForm.shiftName" :placeholder="t('hr.shiftTemplate.namePlaceholder')" maxlength="100" show-word-limit />
      </el-form-item>
      <el-form-item :label="t('hr.shiftTemplate.startLabel')" prop="startTime">
        <el-time-picker v-model="templateForm.startTime" format="HH:mm" value-format="HH:mm" :placeholder="t('hr.shiftTemplate.timePlaceholder')" style="width:100%" />
      </el-form-item>
      <el-form-item :label="t('hr.shiftTemplate.endLabel')" prop="endTime">
        <el-time-picker v-model="templateForm.endTime" format="HH:mm" value-format="HH:mm" :placeholder="t('hr.shiftTemplate.timePlaceholder')" style="width:100%" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="templateDialogVisible = false">{{ t('hr.shiftTemplate.cancel') }}</el-button>
      <el-button type="primary" :loading="templateSubmitting" @click="submit">{{ t('hr.shiftTemplate.save') }}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.shift-template-tools { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; max-width: 100%; max-height: 96px; overflow: auto; max-width: 560px; }
</style>
