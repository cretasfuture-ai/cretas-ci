<template>
  <div class="preview-panel">
    <div class="preview-toolbar">
      <span>实时预览</span>
      <CompatRadioGroup v-model="previewMode" size="small">
        <CompatRadioButton value="desktop">桌面</CompatRadioButton>
        <CompatRadioButton value="mobile">移动端</CompatRadioButton>
      </CompatRadioGroup>
      <CompatSelect v-model="previewRole" size="small" style="width: 140px" placeholder="预览角色">
        <CompatOption label="超级管理员" value="factory_super_admin" />
        <CompatOption label="工厂管理员" value="factory_admin" />
        <CompatOption label="仓库管理员" value="warehouse_manager" />
        <CompatOption label="销售" value="sales" />
      </CompatSelect>
    </div>
    <div class="preview-frame" :class="previewMode">
      <SchemaFormRenderer
        v-if="config"
        :module-code="moduleCode"
        mode="create"
        :factory-id="factoryId"
      />
      <CompatEmpty v-else description="选择模块后预览" />
    </div>
  </div>
</template>

<script setup lang="ts">
import {
  CompatEmpty,
  CompatOption,
  CompatRadioButton,
  CompatRadioGroup,
  CompatSelect,
} from '@/components/compat'
import SchemaFormRenderer from '@/views/modules/components/SchemaFormRenderer.vue'
import { usePageEditor } from '../composables/usePageEditor'

defineProps<{
  moduleCode: string
  factoryId: string
  config: unknown
}>()

const { previewMode, previewRole } = usePageEditor()
</script>

<style scoped>
.preview-panel { display: flex; flex-direction: column; height: 100%; }
.preview-toolbar { display: flex; align-items: center; gap: 8px; padding: 8px 12px; border-bottom: 1px solid var(--cs-border); font-size: 13px; font-weight: 600; }
.preview-frame { flex: 1; padding: 16px; overflow-y: auto; }
.preview-frame.mobile { max-width: 375px; margin: 0 auto; border: 1px solid var(--cs-border); border-radius: 8px; }
</style>
