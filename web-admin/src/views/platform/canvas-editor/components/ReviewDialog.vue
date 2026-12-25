<!-- ReviewDialog.vue — approve/reject confirmation -->
<template>
  <CompatDialog :title="mode === 'approve' ? '审核通过' : '驳回配置'" :model-value="true" width="450px" @update:model-value="(v) => { if (!v) $emit('cancel') }" @close="$emit('cancel')">
    <CompatForm label-width="80px">
      <CompatFormItem :label="mode === 'approve' ? '备注' : '驳回原因'" :required="mode === 'reject'">
        <CompatInput v-model="notes" type="textarea" :rows="3" :placeholder="mode === 'approve' ? '可选备注' : '请填写驳回原因'" />
      </CompatFormItem>
    </CompatForm>
    <template #footer>
      <CompatButton @click="$emit('cancel')">取消</CompatButton>
      <CompatButton :type="mode === 'approve' ? 'success' : 'danger'" :disabled="mode === 'reject' && !notes.trim()" @click="$emit('confirm', notes)">
 {{ mode === 'approve' ? ' 确认通过' : ' 确认驳回' }}
      </CompatButton>
    </template>
  </CompatDialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { CompatDialog, CompatForm, CompatFormItem, CompatInput, CompatButton } from '@/components/compat'
defineProps<{ mode: 'approve' | 'reject' }>()
defineEmits<{ confirm: [notes: string]; cancel: [] }>()
const notes = ref('')
</script>
