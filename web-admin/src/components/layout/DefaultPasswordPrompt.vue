<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { ElMessage } from 'element-plus';
import { Lock } from '@element-plus/icons-vue';
import {
  CompatAlert,
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatIcon,
  CompatInput,
} from '@/components/compat';
import { useAuthStore } from '@/store/modules/auth';
import { changePassword } from '@/api/auth';

const props = withDefaults(defineProps<{
  manualOpen?: boolean;
  autoPrompt?: boolean;
}>(), {
  manualOpen: false,
  autoPrompt: true,
});

const emit = defineEmits<{
  'update:manualOpen': [value: boolean];
}>();

const { t } = useI18n();
const authStore = useAuthStore();

const step = ref<'suggest' | 'form'>('suggest');
const submitting = ref(false);
const errorText = ref('');
const form = reactive({
  oldPassword: '',
  newPassword: '',
  confirmPassword: '',
});

const isOpen = computed({
  get: () => props.manualOpen || (props.autoPrompt && authStore.shouldPromptDefaultPassword),
  set: (value: boolean) => {
    if (!value) {
      handleDismiss();
    }
  },
});

watch(
  () => props.manualOpen,
  (open) => {
    if (open) {
      step.value = 'form';
      resetForm();
    }
  },
);

watch(
  () => authStore.shouldPromptDefaultPassword,
  (shouldPrompt) => {
    if (props.autoPrompt && shouldPrompt && !props.manualOpen) {
      step.value = 'suggest';
      resetForm();
    }
  },
  { immediate: true },
);

function resetForm() {
  form.oldPassword = '';
  form.newPassword = '';
  form.confirmPassword = '';
  errorText.value = '';
}

function handleDismiss() {
  if (props.manualOpen) {
    emit('update:manualOpen', false);
  }
  if (props.autoPrompt && authStore.shouldPromptDefaultPassword) {
    authStore.dismissDefaultPasswordPrompt();
  }
  resetForm();
}

function goToChangeForm() {
  step.value = 'form';
  resetForm();
}

async function submitChangePassword() {
  errorText.value = '';
  if (!form.oldPassword) {
    errorText.value = t('common.defaultPasswordPrompt.oldRequired');
    return;
  }
  if (!form.newPassword || form.newPassword.length < 6) {
    errorText.value = t('common.defaultPasswordPrompt.newMinLength');
    return;
  }
  if (form.newPassword !== form.confirmPassword) {
    errorText.value = t('common.defaultPasswordPrompt.confirmMismatch');
    return;
  }
  if (form.newPassword === form.oldPassword) {
    errorText.value = t('common.defaultPasswordPrompt.sameAsOld');
    return;
  }
  submitting.value = true;
  try {
    const res = await changePassword({
      oldPassword: form.oldPassword,
      newPassword: form.newPassword,
    });
    if (res.success === false) {
      errorText.value = res.message || t('common.defaultPasswordPrompt.changeFailed');
      return;
    }
    ElMessage.success(t('common.defaultPasswordPrompt.changeSuccess'));
    authStore.markPasswordChanged();
    if (props.manualOpen) emit('update:manualOpen', false);
    resetForm();
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } }; message?: string })?.response?.data?.message
      || (err as { message?: string })?.message;
    errorText.value = msg || t('common.defaultPasswordPrompt.changeFailed');
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <CompatDialog
    v-model="isOpen"
    :title="step === 'suggest' ? t('common.defaultPasswordPrompt.title') : t('common.defaultPasswordPrompt.formTitle')"
    width="min(440px, calc(100vw - 32px))"
    :close-on-click-modal="true"
    :close-on-press-escape="true"
    :show-close="true"
    append-to-body
    data-testid="default-password-prompt-dialog"
    @close="handleDismiss"
  >
    <div v-if="step === 'suggest'" class="prompt-body" data-testid="default-password-suggest-view">
      <div class="prompt-icon-badge" aria-hidden="true">
        <CompatIcon :size="22"><Lock /></CompatIcon>
      </div>
      <p class="prompt-desc">{{ t('common.defaultPasswordPrompt.description') }}</p>
    </div>

    <CompatForm v-else label-position="top" class="password-form" data-testid="default-password-form-view" @submit.prevent="submitChangePassword">
      <CompatAlert
        v-if="errorText"
        :title="errorText"
        type="error"
        :closable="false"
        show-icon
        class="mb-3"
        data-testid="default-password-error"
      />
      <CompatFormItem :label="t('common.defaultPasswordPrompt.oldPassword')" required>
        <CompatInput
          v-model="form.oldPassword"
          type="password"
          show-password
          autocomplete="current-password"
          :placeholder="t('common.defaultPasswordPrompt.oldPlaceholder')"
          data-testid="change-password-old"
        />
      </CompatFormItem>
      <CompatFormItem :label="t('common.defaultPasswordPrompt.newPassword')" required>
        <CompatInput
          v-model="form.newPassword"
          type="password"
          show-password
          autocomplete="new-password"
          :placeholder="t('common.defaultPasswordPrompt.newPlaceholder')"
          data-testid="change-password-new"
        />
      </CompatFormItem>
      <CompatFormItem :label="t('common.defaultPasswordPrompt.confirmPassword')" required>
        <CompatInput
          v-model="form.confirmPassword"
          type="password"
          show-password
          autocomplete="new-password"
          :placeholder="t('common.defaultPasswordPrompt.confirmPlaceholder')"
          data-testid="change-password-confirm"
          @keyup.enter="submitChangePassword"
        />
      </CompatFormItem>
    </CompatForm>

    <template #footer>
      <template v-if="step === 'suggest'">
        <CompatButton data-testid="default-password-later" @click="handleDismiss">
          {{ t('common.defaultPasswordPrompt.later') }}
        </CompatButton>
        <CompatButton type="primary" data-testid="default-password-change-now" @click="goToChangeForm">
          {{ t('common.defaultPasswordPrompt.changeNow') }}
        </CompatButton>
      </template>
      <template v-else>
        <CompatButton data-testid="change-password-cancel" @click="handleDismiss">
          {{ t('common.action.cancel') }}
        </CompatButton>
        <CompatButton type="primary" :loading="submitting" data-testid="change-password-submit" @click="submitChangePassword">
          {{ t('common.defaultPasswordPrompt.submit') }}
        </CompatButton>
      </template>
    </template>
  </CompatDialog>
</template>

<style scoped>
.prompt-body {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 4px 0 8px;
}

.prompt-icon-badge {
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: var(--cs-primary-soft, #edf4fb);
  color: var(--cs-primary, #1b65a8);
  display: flex;
  align-items: center;
  justify-content: center;
}

.prompt-desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: var(--cs-text, #1a2332);
}

.mb-3 {
  margin-bottom: 12px;
}
</style>
