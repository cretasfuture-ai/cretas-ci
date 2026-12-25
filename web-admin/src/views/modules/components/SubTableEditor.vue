<script setup lang="ts">
import { useT } from '@/i18n-pilot/useT';
/**
 * SubTableEditor — 子表格编辑器
 * 渲染动态子表格作为可编辑的 el-table
 */
import { ref, onMounted } from 'vue'
import { useModulesFeedback } from '../modulesFeedback'
import {
  CompatButton,
  CompatDatePicker,
  CompatInput,
  CompatInputNumber,
  CompatTable,
  CompatTableColumn,
} from '@/components/compat'
import { getSubTableRows, addSubTableRow, updateSubTableRow, deleteSubTableRow } from '@/api/canvasApi'

const { t: localize } = useT();
const { notify } = useModulesFeedback();

interface SubTableColumn {
  code: string
  label: string
  type: string
  /** Apr 25 2026 audit: schema-driven default for new rows. */
  defaultValue?: unknown
}

interface SubTableRow extends Record<string, unknown> {
  id?: string
  _dirty?: boolean
}

const props = defineProps<{
  factoryId: string
  moduleCode: string
  recordId: string
  fieldCode: string
  label?: string
  columns: SubTableColumn[]
  readonly?: boolean
}>()

const rows = ref<SubTableRow[]>([])
const loading = ref(false)

onMounted(async () => {
  if (!props.recordId) return
  loading.value = true
  try {
    const result = await getSubTableRows(props.factoryId, props.moduleCode, props.recordId, props.fieldCode)
    rows.value = (result as unknown as SubTableRow[]) || []
  } catch (e) {
    console.warn('Failed to load sub-table rows:', e)
  } finally {
    loading.value = false
  }
})

function addRow() {
  const newRow: SubTableRow = { _dirty: true }
  props.columns.forEach((col) => {
    // Apr 25 2026 audit (Rule 8 same-cause sweep): respect schema defaultValue
    // — same fix as LineItemsEditor.addRow (b13edd00b).
    if (col.defaultValue !== undefined && col.defaultValue !== null) {
      newRow[col.code] = col.defaultValue
    } else if (col.type === 'decimal' || col.type === 'integer') {
      newRow[col.code] = 0
    } else {
      newRow[col.code] = ''
    }
  })
  rows.value = [...rows.value, newRow]
}

function updateCell(rowIndex: number, fieldCode: string, value: unknown) {
  const updated = rows.value.map((r, i) =>
    i === rowIndex ? { ...r, [fieldCode]: value, _dirty: true } : r,
  )
  rows.value = updated
}

async function deleteRow(rowIndex: number) {
  const row = rows.value[rowIndex]
  if (row.id) {
    try {
      await deleteSubTableRow(props.factoryId, props.moduleCode, props.recordId, props.fieldCode, row.id as string)
    } catch (e) {
      // Interceptor shows specific toast; dedupe fallback
      console.error('[删除失败]', e)
      return
    }
  }
  const updated = [...rows.value]
  updated.splice(rowIndex, 1)
  rows.value = updated
}

async function saveAll() {
  const dirtyRows = rows.value.filter((r) => r._dirty)
  if (dirtyRows.length === 0) return

  for (const row of dirtyRows) {
    const { _dirty, ...payload } = row
    try {
      if (row.id) {
        await updateSubTableRow(
          props.factoryId,
          props.moduleCode,
          props.recordId,
          props.fieldCode,
          row.id as string,
          payload,
        )
      } else {
        const saved = await addSubTableRow(
          props.factoryId,
          props.moduleCode,
          props.recordId,
          props.fieldCode,
          payload,
        )
        // Update the row with the returned id
        const idx = rows.value.indexOf(row)
        if (idx !== -1 && saved) {
          rows.value[idx] = { ...(saved as unknown as SubTableRow), _dirty: false }
        }
      }
    } catch (e) {
      // Interceptor shows specific toast; dedupe fallback — rethrow so caller knows
      console.error('[保存失败]', e)
      throw e
    }
  }

  // Clear dirty flags
  rows.value = rows.value.map((r) => ({ ...r, _dirty: false }))
  notify.success(localize('common.subtableeditor.text_e05ddf992cc5'))
}

defineExpose({ saveAll })
</script>

<template>
  <div class="sub-table-editor">
    <div v-if="label" class="sub-table-label">{{ label }}</div>
    <CompatTable :loading="loading" :data="rows" border size="small" style="width: 100%">
      <CompatTableColumn type="index" label="#" width="44" />
      <CompatTableColumn
        v-for="col in columns"
        :key="col.code"
        :label="col.label"
        :min-width="col.type === 'date' ? 140 : 110"
      >
        <template #default="{ row, $index }">
          <!-- integer -->
          <CompatInputNumber
            v-if="col.type === 'integer'"
            :model-value="(row[col.code] as number) ?? 0"
            :precision="0"
            :disabled="readonly"
            size="small"
            controls-position="right"
            style="width: 100%"
            @update:model-value="(v: number | undefined) => updateCell($index, col.code, v)"
          />
          <!-- decimal -->
          <CompatInputNumber
            v-else-if="col.type === 'decimal'"
            :model-value="(row[col.code] as number) ?? 0"
            :precision="2"
            :disabled="readonly"
            size="small"
            controls-position="right"
            style="width: 100%"
            @update:model-value="(v: number | undefined) => updateCell($index, col.code, v)"
          />
          <!-- date -->
          <CompatDatePicker
            v-else-if="col.type === 'date'"
            :model-value="(row[col.code] as string)"
            type="date"
            value-format="YYYY-MM-DD"
            :disabled="readonly"
            size="small"
            style="width: 100%"
            @update:model-value="(v: unknown) => updateCell($index, col.code, String(v ?? ''))"
          />
          <!-- string / text fallback -->
          <CompatInput
            v-else
            :model-value="String(row[col.code] ?? '')"
            :disabled="readonly"
            size="small"
            @update:model-value="(v: unknown) => updateCell($index, col.code, String(v ?? ''))"
          />
        </template>
      </CompatTableColumn>
      <CompatTableColumn v-if="!readonly" :label="localize('common.subtableeditor.label_ed31fbb483ee')" width="64">
        <template #default="{ $index }">
          <CompatButton type="danger" link size="small" @click="deleteRow($index)">{{ localize('common.subtableeditor.text_2f9daa828907') }}</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>
    <div v-if="!readonly" style="margin-top: 8px">
      <CompatButton type="primary" link size="small" icon="i-lucide-plus" @click="addRow">{{ localize('common.subtableeditor.text_371b80cec18c') }}</CompatButton>
    </div>
  </div>
</template>

<style scoped>
.sub-table-editor {
  width: 100%;
}
.sub-table-label {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 8px;
}
</style>
