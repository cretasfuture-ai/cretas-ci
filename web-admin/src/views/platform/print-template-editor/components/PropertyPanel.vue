<template>
  <div class="property-panel">
    <div v-if="!el" class="empty">
      <CompatEmpty description="点击画布元素编辑属性" :image-size="60" />
    </div>
    <template v-else>
      <div class="panel-title">{{ TYPE_LABELS[el.type] }}</div>

      <!-- Common: position + size -->
      <CompatForm label-position="top" label-width="auto" size="small">
        <div class="row-pair">
          <CompatFormItem label="X (pt)">
            <CompatInputNumber :model-value="el.x" :min="0" :step="1" controls-position="right"
              @update:model-value="(v: number | undefined) => patch({ x: v ?? 0 })" />
          </CompatFormItem>
          <CompatFormItem label="Y (pt)">
            <CompatInputNumber :model-value="el.y" :min="0" :step="1" controls-position="right"
              @update:model-value="(v: number | undefined) => patch({ y: v ?? 0 })" />
          </CompatFormItem>
        </div>
        <div class="row-pair" v-if="hasSize(el)">
          <CompatFormItem label="宽 (pt)">
            <CompatInputNumber :model-value="el.width ?? 100" :min="10" :step="5" controls-position="right"
              @update:model-value="(v: number | undefined) => patch({ width: v ?? 100 })" />
          </CompatFormItem>
          <CompatFormItem label="高 (pt)">
            <CompatInputNumber :model-value="el.height ?? 20" :min="10" :step="5" controls-position="right"
              @update:model-value="(v: number | undefined) => patch({ height: v ?? 20 })" />
          </CompatFormItem>
        </div>

        <!-- Text-specific -->
        <template v-if="el.type === 'text'">
          <CompatFormItem label="文本内容">
            <CompatInput type="textarea" :rows="2" :model-value="el.text"
              @update:model-value="(v: string) => patch({ text: v })" />
          </CompatFormItem>
          <div class="row-pair">
            <CompatFormItem label="字号 (pt)">
              <CompatInputNumber :model-value="el.fontSize" :min="6" :max="48"
                @update:model-value="(v: number | undefined) => patch({ fontSize: v ?? 12 })" />
            </CompatFormItem>
            <CompatFormItem label="颜色">
              <input
                type="color"
                class="h-7 w-9 cursor-pointer rounded border border-default bg-transparent p-0.5"
                :value="el.color ?? '#1f2937'"
                @input="onColorChange"
                @change="onColorChange"
              />
            </CompatFormItem>
          </div>
          <div class="row-pair">
            <CompatFormItem label="对齐">
              <CompatSelect :model-value="el.align ?? 'left'" @update:model-value="(v: any) => patch({ align: v })">
                <CompatOption label="左" value="left" />
                <CompatOption label="中" value="center" />
                <CompatOption label="右" value="right" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="加粗">
              <CompatSwitch :model-value="!!el.bold" @update:model-value="(v: string | number | boolean) => patch({ bold: Boolean(v) })" />
            </CompatFormItem>
          </div>
        </template>

        <!-- Field-specific -->
        <template v-if="el.type === 'field'">
          <CompatFormItem label="绑定表达式">
            <CompatInput :model-value="el.binding"
              placeholder="{{entity.field}} 或 {{format.currency(entity.amount)}}"
              @update:model-value="(v: string) => patch({ binding: v })" />
          </CompatFormItem>
          <div class="row-pair">
            <CompatFormItem label="字号 (pt)">
              <CompatInputNumber :model-value="el.fontSize" :min="6" :max="48"
                @update:model-value="(v: number | undefined) => patch({ fontSize: v ?? 12 })" />
            </CompatFormItem>
            <CompatFormItem label="对齐">
              <CompatSelect :model-value="el.align ?? 'left'" @update:model-value="(v: any) => patch({ align: v })">
                <CompatOption label="左" value="left" />
                <CompatOption label="中" value="center" />
                <CompatOption label="右" value="right" />
              </CompatSelect>
            </CompatFormItem>
          </div>
          <CompatFormItem label="无值时显示">
            <CompatInput :model-value="el.emptyText ?? ''" placeholder="-"
              @update:model-value="(v: string) => patch({ emptyText: v })" />
          </CompatFormItem>
        </template>

        <!-- QR -->
        <template v-if="el.type === 'qr'">
          <CompatFormItem label="二维码内容">
            <CompatInput :model-value="el.content" placeholder="PO:{{factoryId}}:{{order.id}}"
              @update:model-value="(v: string) => patch({ content: v })" />
          </CompatFormItem>
          <CompatFormItem label="大小 (pt)">
            <CompatInputNumber :model-value="el.size" :min="20" :step="5"
              @update:model-value="(v: number | undefined) => patch({ size: v ?? 80 })" />
          </CompatFormItem>
        </template>

        <!-- Barcode -->
        <template v-if="el.type === 'barcode'">
          <CompatFormItem label="条码内容">
            <CompatInput :model-value="el.content"
              @update:model-value="(v: string) => patch({ content: v })" />
          </CompatFormItem>
          <CompatFormItem label="格式">
            <CompatSelect :model-value="el.format ?? 'CODE128'"
              @update:model-value="(v: any) => patch({ format: v })">
              <CompatOption label="CODE128" value="CODE128" />
              <CompatOption label="EAN13" value="EAN13" />
            </CompatSelect>
          </CompatFormItem>
        </template>

        <!-- Image -->
        <template v-if="el.type === 'image'">
          <CompatFormItem label="图片 URL / Data URI">
            <CompatInput :model-value="el.src" placeholder="/logos/factory-1.png 或 data:image/..."
              @update:model-value="(v: string) => patch({ src: v })" />
          </CompatFormItem>
        </template>

        <!-- Stamp -->
        <template v-if="el.type === 'stamp'">
          <CompatFormItem label="印章 ID">
            <CompatInput :model-value="el.stampId" placeholder="default"
              @update:model-value="(v: string) => patch({ stampId: v })" />
          </CompatFormItem>
          <div class="row-pair">
            <CompatFormItem label="大小 (pt)">
              <CompatInputNumber :model-value="el.size" :min="30" :step="5"
                @update:model-value="(v: number | undefined) => patch({ size: v ?? 100 })" />
            </CompatFormItem>
            <CompatFormItem label="透明度">
              <USlider :model-value="el.opacity ?? 0.8" :min="0.1" :max="1" :step="0.1"
                @update:model-value="onOpacityChange" />
            </CompatFormItem>
          </div>
        </template>

        <!-- Table -->
        <template v-if="el.type === 'table'">
          <CompatFormItem label="数组绑定">
            <CompatInput :model-value="el.binding" placeholder="{{entity.items}}"
              @update:model-value="(v: string) => patch({ binding: v })" />
          </CompatFormItem>
          <CompatFormItem label="行高 (pt)">
            <CompatInputNumber :model-value="el.rowHeight" :min="14" :step="2"
              @update:model-value="(v: number | undefined) => patch({ rowHeight: v ?? 24 })" />
          </CompatFormItem>
          <CompatDivider>列</CompatDivider>
          <div v-for="(col, i) in el.columns" :key="i" class="col-row">
            <CompatInput :model-value="col.header" placeholder="表头"
              @update:model-value="(v: string) => patchCol(i, { header: v })" />
            <CompatInput :model-value="col.binding" placeholder="{{item.field}}"
              @update:model-value="(v: string) => patchCol(i, { binding: v })" />
            <CompatInputNumber :model-value="col.width" :min="20" :step="5" controls-position="right"
              @update:model-value="(v: number | undefined) => patchCol(i, { width: v ?? 100 })" />
            <CompatButton link size="small" type="danger" @click="removeCol(i)">×</CompatButton>
          </div>
          <CompatButton size="small" plain @click="addCol">+ 加列</CompatButton>
        </template>
      </CompatForm>

      <div class="actions">
        <CompatButton size="small" plain @click="editor.duplicateElement(el.id)">复制</CompatButton>
        <CompatButton size="small" plain type="danger" @click="editor.removeElement(el.id)">删除</CompatButton>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import {
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInputNumber,
  CompatInput,
  CompatSelect,
  CompatOption,
  CompatSwitch,
  CompatDivider,
  CompatButton,
} from '@/components/compat'
import type { PrintElement, TableElement, TableColumn } from '../utils/printSchemaTypes'
import type { PrintEditorState } from '../composables/usePrintEditor'

const props = defineProps<{ editor: PrintEditorState }>()

const el = computed<PrintElement | null>(() => props.editor.selectedElement.value)

const TYPE_LABELS: Record<PrintElement['type'], string> = {
  text: '文本属性',
  field: '字段绑定属性',
  table: '表格属性',
  qr: '二维码属性',
  barcode: '条码属性',
  image: '图片属性',
  stamp: '印章属性',
}

function hasSize(e: PrintElement): boolean {
  return e.type !== 'text' && e.type !== 'field'
}

function patch(p: Partial<PrintElement>) {
  if (!el.value) return
  props.editor.updateElement(el.value.id, p)
}

function onColorChange(e: Event) {
  const value = (e.target as HTMLInputElement).value
  patch({ color: value })
}

function onOpacityChange(v: number | number[] | undefined) {
  const next = Array.isArray(v) ? v[0] : v
  patch({ opacity: Number(next ?? 0.8) })
}

function patchCol(i: number, p: Partial<TableColumn>) {
  if (!el.value || el.value.type !== 'table') return
  const t = el.value as TableElement
  const cols = [...t.columns]
  cols[i] = { ...cols[i], ...p }
  patch({ columns: cols } as Partial<PrintElement>)
}

function addCol() {
  if (!el.value || el.value.type !== 'table') return
  const t = el.value as TableElement
  patch({
    columns: [...t.columns, { header: '新列', binding: '{{item.field}}', width: 80, align: 'left' }],
  } as Partial<PrintElement>)
}

function removeCol(i: number) {
  if (!el.value || el.value.type !== 'table') return
  const t = el.value as TableElement
  patch({ columns: t.columns.filter((_, idx) => idx !== i) } as Partial<PrintElement>)
}
</script>

<style scoped>
.property-panel {
  padding: 12px;
  height: 100%;
  overflow-y: auto;
}
.empty {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 60%;
}
.panel-title {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin-bottom: 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid #f3f4f6;
}
.row-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.col-row {
  display: grid;
  grid-template-columns: 1fr 1.4fr 80px 28px;
  gap: 4px;
  margin-bottom: 6px;
  align-items: center;
}
.actions {
  margin-top: 12px;
  display: flex;
  gap: 6px;
}
</style>
