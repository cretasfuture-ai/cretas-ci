<!-- PermissionMatrix.vue — Tab 3: role × field permission grid -->
<template>
  <div class="permission-matrix">
    <CompatTable :data="fields" border size="small" max-height="500">
      <CompatTableColumn prop="fieldCode" label="字段" width="140" fixed />
      <CompatTableColumn prop="label" label="标签" width="100" fixed />
      <CompatTableColumn
        v-for="role in roles"
        :key="role"
        :label="role"
        width="120"
        align="center"
      >
        <template #default="{ row }">
          <CompatSelect
            v-model="row.permissions[role]"
            size="small"
            style="width:90px"
            @change="markDirty(row.fieldCode, role)"
          >
            <CompatOption label="编辑" value="edit" />
            <CompatOption label="只读" value="view" />
            <CompatOption label="隐藏" value="hidden" />
          </CompatSelect>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <div class="matrix-actions" v-if="dirty">
      <CompatButton type="primary" size="small" :loading="saving" @click="save">保存权限</CompatButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import {
  CompatButton,
  CompatOption,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
} from '@/components/compat'
import { useConfigStore } from '@/store/modules/config'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import { saveModuleConfig } from '@/api/configApi'

const { notify } = usePlatformAFeedback()

const props = defineProps<{
  factoryId: string
  moduleCode: string
}>()

const configStore = useConfigStore()
const roles = ref(['factory_admin', 'factory_super_admin', 'worker', 'finance', 'quality'])
const fields = ref<any[]>([])
const dirty = ref(false)
const saving = ref(false)

async function load() {
  if (!props.factoryId || !props.moduleCode) return
  const config = await configStore.loadEffectiveConfig(props.factoryId, props.moduleCode)
  if (!config) return

  fields.value = (config.fields || []).map((f: any) => ({
    fieldCode: f.fieldCode,
    label: f.label,
    permissions: Object.fromEntries(roles.value.map(r => [r, f.rolePermissions?.[r] || 'edit'])),
  }))
}

function markDirty(_field: string, _role: string) { dirty.value = true }

// R25 fix: was a stub that never called API. Now serializes the matrix
// and writes to factory_module_configs.permission_config via saveModuleConfig.
async function save() {
  if (!props.factoryId || !props.moduleCode) return
  saving.value = true
  try {
    const permissionConfig: Record<string, Record<string, string>> = {}
    for (const field of fields.value) {
      permissionConfig[field.fieldCode] = { ...field.permissions }
    }
    await saveModuleConfig(props.factoryId, props.moduleCode, { permissionConfig })
    configStore.invalidateCache(props.factoryId, props.moduleCode)
    notify.success('权限已保存')
    dirty.value = false
  } catch (e: unknown) {
    notify.error('保存失败: ' + ((e as Error)?.message || '未知错误'))
  } finally {
    saving.value = false
  }
}

watch(() => props.moduleCode, load)
onMounted(load)
</script>

<style scoped>
.permission-matrix { padding: 12px; }
.matrix-actions { margin-top: 12px; }
</style>
