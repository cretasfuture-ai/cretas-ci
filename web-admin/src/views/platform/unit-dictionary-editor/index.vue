<script setup lang="ts">
/**
 * 计量单位字典管理 — T123 单位字典
 *
 * 客户原话: "留个给我自己修改", "经向单位统一走的, 后台自动折算"
 * 功能: 工厂级 UnitOfMeasurement CRUD — 单位名/类别/conversionFactor/启用
 * 后端: GET/POST/PUT/DELETE /api/mobile/{factoryId}/system-config/units
 * 菜单位置: 系统管理 / 平台配置 / 计量单位字典
 */
import { ref, computed, onMounted } from 'vue';
import {
  CompatButton,
  CompatDialog,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatRadioButton,
  CompatRadioGroup,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  type CompatFormInstance,
  type CompatFormRules,
} from '@/components/compat';
import { usePlatformBFeedback } from '@/views/platform/platformBFeedback';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, post, put, del } from '@/api/request';
import { handleCatchError } from '@/utils/errorToast';

interface UnitOfMeasurement {
  id?: string;
  factoryId?: string;
  unitCode: string;
  unitName: string;
  unitSymbol?: string;
  baseUnit?: string;
  conversionFactor?: number;
  category?: string;
  decimalPlaces?: number;
  isBaseUnit?: boolean;
  isActive?: boolean;
  isSystem?: boolean;
  sortOrder?: number;
}

const { notify, confirmBox } = usePlatformBFeedback();
const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('system'));

// 单位分类选项
// label 带举例后缀是给**下拉选择**用的(帮用户判断该选哪个);
// short 是给**表格列**用的 —— 每行都印一遍「数量 (件/箱/筐/盒/袋/桶)」会让整列变成
// 同一句话, 反而看不出这行是什么分类 (2026-08-02 prod 实测就是这样)。
const CATEGORY_OPTIONS = [
  { value: 'WEIGHT', label: '重量 (kg/g/t)', short: '重量' },
  { value: 'VOLUME', label: '体积 (L/mL)', short: '体积' },
  { value: 'COUNT', label: '数量 (件/箱/筐/盒/袋/桶)', short: '数量' },
  { value: 'LENGTH', label: '长度 (m/cm)', short: '长度' },
  { value: 'TEMPERATURE', label: '温度 (℃/℉)', short: '温度' },
] as const;

// 状态
const loading = ref(false);
const units = ref<UnitOfMeasurement[]>([]);
const dialogVisible = ref(false);
const formRef = ref<CompatFormInstance>();
const isEditing = ref(false);
const submitting = ref(false);

// 分类筛选
const categoryFilter = ref('');

const filteredUnits = computed(() => {
  if (!categoryFilter.value) return units.value;
  return units.value.filter(u => u.category === categoryFilter.value);
});

const formData = ref<UnitOfMeasurement>({
  unitCode: '',
  unitName: '',
  unitSymbol: '',
  baseUnit: 'g',
  conversionFactor: undefined,
  category: 'COUNT',
  decimalPlaces: 2,
  isBaseUnit: false,
  isActive: true,
  isSystem: false,
  sortOrder: 0,
});

const formRules: CompatFormRules = {
  unitCode: [
    { required: true, message: '请输入单位代码', trigger: 'blur' },
    { max: 20, message: '单位代码不超过 20 个字符', trigger: 'blur' },
    { pattern: /^[\w一-龥]+$/, message: '代码只能包含字母、数字、下划线、中文', trigger: 'blur' },
  ],
  unitName: [
    { required: true, message: '请输入单位名称', trigger: 'blur' },
    { max: 100, message: '单位名称不超过 100 个字符', trigger: 'blur' },
  ],
  category: [
    { required: true, message: '请选择单位分类', trigger: 'change' },
  ],
};

onMounted(() => loadUnits());

async function loadUnits() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get<UnitOfMeasurement[]>(`/${factoryId.value}/system-config/units`);
    if (res.success) {
      units.value = res.data || [];
    }
  } catch (e) {
    handleCatchError(e, '加载计量单位失败');
  } finally {
    loading.value = false;
  }
}

function resetForm() {
  formData.value = {
    unitCode: '',
    unitName: '',
    unitSymbol: '',
    baseUnit: 'g',
    conversionFactor: undefined,
    category: 'COUNT',
    decimalPlaces: 2,
    isBaseUnit: false,
    isActive: true,
    isSystem: false,
    sortOrder: 0,
  };
}

function handleAdd() {
  resetForm();
  isEditing.value = false;
  dialogVisible.value = true;
}

function handleEdit(row: UnitOfMeasurement) {
  formData.value = { ...row };
  isEditing.value = true;
  dialogVisible.value = true;
}

async function handleDelete(row: UnitOfMeasurement) {
  if (row.isSystem) {
    notify.warning({ message: '系统内置单位不可删除（可将其停用）', duration: 0, showClose: true });
    return;
  }
  try {
    await confirmBox(
      `确定删除单位「${row.unitName} (${row.unitCode})」？删除后无法恢复。`,
      '删除确认',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' }
    );
    const res = await del(`/${factoryId.value}/system-config/units/${row.unitCode}`);
    if (res.success) {
      notify.success('已删除');
      loadUnits();
    }
  } catch (e) {
    if (e !== 'cancel') handleCatchError(e, '删除失败');
  }
}

async function handleSubmit() {
  if (!formRef.value) return;
  try {
    await formRef.value.validate();
    submitting.value = true;
    const payload = { ...formData.value };

    let res;
    if (isEditing.value) {
      res = await put(`/${factoryId.value}/system-config/units/${payload.unitCode}`, payload);
    } else {
      res = await post(`/${factoryId.value}/system-config/units`, payload);
    }

    if (res.success) {
      notify.success(isEditing.value ? '更新成功' : '创建成功');
      dialogVisible.value = false;
      loadUnits();
    }
  } catch (e) {
    handleCatchError(e, isEditing.value ? '更新失败' : '创建失败');
  } finally {
    submitting.value = false;
  }
}

/** 下拉/表单用: 带举例后缀。 */
function getCategoryLabel(category?: string) {
  return CATEGORY_OPTIONS.find(c => c.value === category)?.label || category || '-';
}

/**
 * 表格列用: 只要分类短名。
 *
 * <p>此前表格直接用 getCategoryLabel, 于是每一行都显示
 * 「数量 (件/箱/筐/盒/袋/桶)」—— 括号里的举例是给下拉选择用的,
 * 印在表格里只会把整列变成同一句话。
 * ⛔ 认不出的分类回落原值(不编造, 与 enumLabel 同口径)。
 */
function getCategoryShort(category?: string) {
  return CATEGORY_OPTIONS.find(c => c.value === category)?.short || category || '-';
}
</script>

<template>
  <div class="unit-dictionary-editor">
    <UCard variant="outline">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">计量单位字典</span>
            <span class="subtitle">管理工厂使用的一级/二级单位 (筐/箱/盒等)</span>
          </div>
          <div class="header-right">
            <CompatButton icon="i-lucide-refresh-cw" @click="loadUnits">刷新</CompatButton>
            <CompatButton v-if="canWrite" type="primary" icon="i-lucide-plus" @click="handleAdd">
              新增单位
            </CompatButton>
          </div>
        </div>
      </template>

      <!-- 分类筛选 -->
      <div class="filter-bar">
        <CompatRadioGroup v-model="categoryFilter">
          <CompatRadioButton label="" value="">全部</CompatRadioButton>
          <CompatRadioButton
            v-for="cat in CATEGORY_OPTIONS"
            :key="cat.value"
            :label="cat.value"
            :value="cat.value"
          >
            {{ cat.label.split(' ')[0] }}
          </CompatRadioButton>
        </CompatRadioGroup>
      </div>

      <!-- 单位表格 -->
      <CompatTable
        :data="filteredUnits"
        :loading="loading"
        stripe
        border
        style="width: 100%"
      >
        <CompatTableColumn prop="unitCode" label="单位代码" width="120" />
        <CompatTableColumn prop="unitName" label="单位名称" width="120" />
        <CompatTableColumn prop="unitSymbol" label="符号" width="80" align="center">
          <template #default="{ row }">{{ row.unitSymbol || '-' }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="分类" width="130">
          <template #default="{ row }">
            <CompatTag size="small" type="info">{{ getCategoryShort(row.category) }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="baseUnit" label="基础单位" width="100" align="center">
          <template #default="{ row }">{{ row.baseUnit || '-' }}</template>
        </CompatTableColumn>
        <CompatTableColumn prop="conversionFactor" label="转换系数" width="120" align="right">
          <template #default="{ row }">
            <span v-if="row.conversionFactor != null">{{ row.conversionFactor }}</span>
            <span v-else class="text-muted">-</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="sortOrder" label="排序" width="70" align="center" />
        <CompatTableColumn label="状态" width="100" align="center">
          <template #default="{ row }">
            <CompatTag size="small" :type="row.isActive ? 'success' : 'info'">
              {{ row.isActive ? '启用' : '停用' }}
            </CompatTag>
            <CompatTag v-if="row.isSystem" size="small" type="warning" style="margin-left:4px">
              内置
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="160" fixed="right" align="center">
          <template #default="{ row }">
            <CompatButton v-if="canWrite" type="primary" link size="small" @click="handleEdit(row)">
              编辑
            </CompatButton>
            <CompatButton
              v-if="canWrite"
              type="danger"
              link
              size="small"
              :disabled="row.isSystem"
              :title="row.isSystem ? '系统内置不可删除' : ''"
              @click="handleDelete(row)"
            >
              删除
            </CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <div v-if="units.length === 0 && !loading" class="empty-hint">
        <CompatEmpty description="暂无单位配置，点击「新增单位」添加" />
      </div>
    </UCard>

    <!-- 新增/编辑弹窗 -->
    <CompatDialog
      v-model="dialogVisible"
      :title="isEditing ? `编辑单位: ${formData.unitCode}` : '新增计量单位'"
      width="520px"
      :close-on-click-modal="false"
    >
      <CompatForm
        ref="formRef"
        :model="formData"
        :rules="formRules"
        label-width="110px"
      >
        <CompatFormItem label="单位代码" prop="unitCode">
          <CompatInput
            v-model="formData.unitCode"
            :disabled="isEditing"
            placeholder="如: kuang / he / xiang"
          />
          <div class="form-tip">代码唯一标识，创建后不可修改</div>
        </CompatFormItem>
        <CompatFormItem label="单位名称" prop="unitName">
          <CompatInput v-model="formData.unitName" placeholder="如: 筐, 盒, 箱" />
          <div class="form-tip">默认单位预设: 筐/箱/件/袋/桶/盒</div>
        </CompatFormItem>
        <CompatFormItem label="单位符号">
          <CompatInput v-model="formData.unitSymbol" placeholder="如: 筐, kg, L" />
        </CompatFormItem>
        <CompatFormItem label="单位分类" prop="category">
          <CompatSelect v-model="formData.category" style="width: 100%" placeholder="选择分类">
            <CompatOption
              v-for="cat in CATEGORY_OPTIONS"
              :key="cat.value"
              :label="cat.label"
              :value="cat.value"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="基础单位">
          <CompatInput v-model="formData.baseUnit" placeholder="如: kg, g, L, pcs" />
          <div class="form-tip">同分类的换算基准单位</div>
        </CompatFormItem>
        <CompatFormItem label="转换系数">
          <CompatInputNumber
            v-model="formData.conversionFactor"
            :precision="6"
            :min="0"
            :step="0.001"
            style="width: 100%"
            placeholder="相对于基础单位的系数"
          />
          <div class="form-tip">如: 1 筐 = 10 盒 → 转换系数 10 (相对于盒)</div>
        </CompatFormItem>
        <CompatFormItem label="小数位数">
          <CompatInputNumber
            v-model="formData.decimalPlaces"
            :min="0"
            :max="6"
            style="width: 120px"
          />
        </CompatFormItem>
        <CompatFormItem label="排序">
          <CompatInputNumber
            v-model="formData.sortOrder"
            :min="0"
            style="width: 120px"
          />
        </CompatFormItem>
        <CompatFormItem label="状态">
          <CompatSwitch
            v-model="formData.isActive"
            active-text="启用"
            inactive-text="停用"
          />
        </CompatFormItem>
      </CompatForm>

      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="submitting" @click="handleSubmit">
          确定
        </CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<style lang="scss" scoped>
.unit-dictionary-editor {
  height: 100%;
  width: 100%;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;

  .header-left {
    display: flex;
    align-items: baseline;
    gap: 12px;

    .page-title {
      font-size: 16px;
      font-weight: 600;
      color: var(--cs-text);
    }

    .subtitle {
      font-size: 12px;
      color: var(--cs-muted);
    }
  }

  .header-right {
    display: flex;
    gap: 8px;
  }
}

.filter-bar {
  margin-bottom: 16px;
}

.text-muted {
  color: var(--cs-muted);
}

.form-tip {
  font-size: 12px;
  color: var(--cs-muted);
  margin-top: 4px;
  line-height: 1.4;
}

.empty-hint {
  padding: 32px 0;
  text-align: center;
}
</style>
