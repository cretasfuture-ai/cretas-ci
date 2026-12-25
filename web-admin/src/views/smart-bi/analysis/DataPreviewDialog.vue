<template>
  <CompatDialog v-model="visible" :title="`数据预览 - ${sheetName}`" width="90%" top="5vh">
    <div>
      <CompatTable v-if="data?.data" :data="data.data" :loading="loading" border stripe max-height="500" size="small">
        <CompatTableColumn v-for="header in data.headers" :key="header"
          :prop="header" :label="getColumnLabel(header)" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row[header] == null && data.maskedColumns?.includes(header)" class="price-masked">{{ PRICE_MASKED_TEXT }}</span>
            <template v-else>{{ previewCell(row, header) }}</template>
          </template>
        </CompatTableColumn>
      </CompatTable>
      <CompatSkeleton v-else-if="loading" :rows="6" animated />
      <div v-if="data?.total" style="margin-top: 12px; display: flex; justify-content: center;">
        <CompatPagination layout="prev, pager, next, total"
          :total="data.total" :page-size="50" :current-page="page"
          @current-change="handlePageChange" />
      </div>
    </div>
  </CompatDialog>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import {
  CompatDialog,
  CompatPagination,
  CompatSkeleton,
  CompatTable,
  CompatTableColumn,
} from '@/components/compat';
import { getUploadTableData } from '@/api/smartbi';
import { PRICE_MASKED_TEXT, previewCell } from '@/utils/priceMask';
import { useSmartBiAFeedback } from '../smartBiAFeedback';

const { notify } = useSmartBiAFeedback();

interface PreviewData {
  headers: string[];
  data: Record<string, unknown>[];
  total: number;
  totalPages: number;
  maskedColumns?: string[];
  priceRestricted?: boolean;
}

const props = defineProps<{
  getColumnLabel: (col: string) => string;
}>();

const visible = ref(false);
const loading = ref(false);
const data = ref<PreviewData | null>(null);
const page = ref(1);
const sheetName = ref('');
const uploadId = ref<number | null>(null);

const loadPage = async () => {
  if (!uploadId.value) return;
  loading.value = true;
  try {
    const res = await getUploadTableData(uploadId.value, page.value - 1, 50);
    if (res.success && res.data) {
      data.value = res.data;
    } else {
      notify.error(res.message || '获取数据失败');
    }
  } catch (error) {
    console.error('[失败]', error);
  } finally {
    loading.value = false;
  }
};

const handlePageChange = (p: number) => {
  page.value = p;
  loadPage();
};

const open = async (sheet: { uploadId?: number | null; sheetName: string }) => {
  if (!sheet.uploadId) {
    notify.warning('该 Sheet 没有持久化数据');
    return;
  }
  uploadId.value = sheet.uploadId;
  sheetName.value = sheet.sheetName;
  page.value = 1;
  data.value = null;
  visible.value = true;
  await loadPage();
};

defineExpose({ open });
</script>
