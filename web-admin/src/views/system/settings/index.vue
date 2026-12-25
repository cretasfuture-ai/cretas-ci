<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, put } from '@/api/request';
import { useSystemFeedback } from '../systemFeedback';
import {
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDivider,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatSwitch,
  CompatTabPane,
  CompatTabs,
  CompatTag,
  CompatTimeSelect,
} from '@/components/compat';
import ApprovalPolicySettings from '@/components/approval/ApprovalPolicySettings.vue';
import ApprovalPermissionMatrix from '@/components/approval/ApprovalPermissionMatrix.vue';
import FactoryOnboardingPolicyEditor from '@/views/platform/factory-onboarding/FactoryOnboardingPolicyEditor.vue';

const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const { notify } = useSystemFeedback();
const factoryId = computed(() => authStore.factoryId);
// 审批规则 (允许本人审批 / 改价阈值): 后端只许工厂超管 / 权限管理员改, 其他角色不显示这一页
const canEditApprovalPolicy = computed(() => authStore.hasRole(['factory_super_admin', 'permission_admin']));
const canWrite = computed(() => permissionStore.canWrite('system'));

const loading = ref(false);
const saving = ref(false);
const activeTab = ref('basic');

// 基础设置
const basicSettings = ref({
  factoryName: '',
  timezone: 'Asia/Shanghai',
  language: 'zh-CN',
  dateFormat: 'YYYY-MM-DD',
  workStartTime: '08:00',
  workEndTime: '17:00'
});

// 通知设置
const notificationSettings = ref({
  emailNotification: true,
  smsNotification: false,
  alertNotification: true,
  maintenanceReminder: true,
  reminderDays: 3
});

// 安全设置
const securitySettings = ref({
  passwordMinLength: 8,
  passwordRequireUppercase: true,
  passwordRequireNumber: true,
  maxLoginAttempts: 5
});

// 成本设置
const laborHourlyRate = ref<number | null | undefined>(null);

// 生产设置 (FactorySettingsDTO.ProductionSettings)
// PUT /settings/production merges supplied fields and retains omitted settings.
const productionSettings = ref<Record<string, unknown>>({});
// 超收容差: 后端存【小数】(0.30), 这里给用户录【百分比】(30) —— 与毛利红线页同一约定。
const yieldOverReceiptTolerancePct = ref<number | null | undefined>(null);

// 系统状态
const systemStatus = ref({
  version: '1.0.0',
  lastBackup: '',
  databaseSize: '',
  serverStatus: 'running'
});

onMounted(() => {
  loadSettings();
  loadSystemStatus();
  loadCostSettings();
  loadProductionSettings();
});

async function loadSettings() {
  if (!factoryId.value) return;

  loading.value = true;
  try {
    const response = await get(`/${factoryId.value}/settings`);
    if (response.success && response.data) {
      if (response.data.basic) {
        basicSettings.value = { ...basicSettings.value, ...response.data.basic };
      }
      if (response.data.notification) {
        notificationSettings.value = { ...notificationSettings.value, ...response.data.notification };
      }
      if (response.data.security) {
        securitySettings.value = { ...securitySettings.value, ...response.data.security };
      }
    } else if (response.success === false) {
      notify.error(response.message || '加载设置失败');
    }
  } catch {
    // Settings may not be initialized yet — use defaults silently
  } finally {
    loading.value = false;
  }
}

async function loadSystemStatus() {
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/settings/full`);
    if (response.success && response.data) {
      systemStatus.value = {
        version: '1.0.0',
        serverStatus: 'running',
        lastBackup: response.data.lastBackup || '',
        databaseSize: response.data.databaseSize || ''
      };
    } else if (response.success === false) {
      notify.error(response.message || '加载系统状态失败');
    }
  } catch {
    // Use defaults — system status is non-critical
  }
}

async function saveBasicSettings() {
  if (!factoryId.value) return;

  saving.value = true;
  try {
    const response = await put(`/${factoryId.value}/settings/basic`, basicSettings.value);
    if (response.success) {
      notify.success('基础设置已保存');
    } else {
      notify.error(response.message || '保存失败');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', error);
  } finally {
    saving.value = false;
  }
}

async function saveNotificationSettings() {
  if (!factoryId.value) return;

  saving.value = true;
  try {
    const response = await put(`/${factoryId.value}/settings/notification`, notificationSettings.value);
    if (response.success) {
      notify.success('通知设置已保存');
    } else {
      notify.error(response.message || '保存失败');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', error);
  } finally {
    saving.value = false;
  }
}

async function saveSecuritySettings() {
  if (!factoryId.value) return;

  saving.value = true;
  try {
    const response = await put(`/${factoryId.value}/settings/security`, securitySettings.value);
    if (response.success) {
      notify.success('安全设置已保存');
    } else {
      notify.error(response.message || '保存失败');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', error);
  } finally {
    saving.value = false;
  }
}

async function loadCostSettings() {
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/config/cost-settings`);
    if (response.success && response.data) {
      laborHourlyRate.value = response.data.laborHourlyRate ?? null;
    } else if (response.success === false) {
      notify.error(response.message || '加载成本设置失败');
    }
  } catch {
    // Use defaults — cost settings may not be initialized yet
  }
}

async function loadProductionSettings() {
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/settings/production`);
    if (response.success && response.data) {
      productionSettings.value = { ...response.data };
      const rate = response.data.yieldOverReceiptTolerance;
      // null = 未配置 → 输入框留空, 由后端默认容差兜底。
      // ⛔ 不要在这里填一个"默认 30"当占位: 那会让"没配过"看起来像"配成了 30",
      //    而且一旦后端默认变了, 这个占位就是假话。
      yieldOverReceiptTolerancePct.value =
        rate == null ? null : Number((Number(rate) * 100).toFixed(4));
    } else if (response.success === false) {
      notify.error(response.message || '加载生产设置失败');
    }
  } catch {
    // Production settings may not be initialized yet — leave blank, backend default applies
  }
}

async function saveProductionSettings() {
  if (!factoryId.value) return;

  const pct = yieldOverReceiptTolerancePct.value;
  saving.value = true;
  try {
    const response = await put(`/${factoryId.value}/settings/production`, {
      // This form also resends the settings loaded above.
      ...productionSettings.value,
      yieldOverReceiptTolerance: pct == null ? null : Number((pct / 100).toFixed(6)),
    });
    if (response.success) {
      notify.success('生产设置已保存');
      await loadProductionSettings();
    } else {
      notify.error(response.message || '保存失败');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', error);
  } finally {
    saving.value = false;
  }
}

async function saveCostSettings() {
  if (!factoryId.value) return;

  saving.value = true;
  try {
    const response = await put(`/${factoryId.value}/config/cost-settings`, {
      laborHourlyRate: laborHourlyRate.value ?? null
    });
    if (response.success) {
      notify.success('工时单价已保存');
      await loadCostSettings();
    } else {
      notify.error(response.message || '保存失败');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div class="page-wrapper">
    <UCard class="page-card">
      <template #header>
        <div class="card-header">
          <span class="page-title">系统设置</span>
        </div>
      </template>

      <CompatTabs v-model="activeTab" class="settings-tabs">
        <!-- 基础设置 -->
        <CompatTabPane name="basic">
          <template #label>
            <span class="tab-label">
              <UIcon name="i-lucide-settings" />
              基础设置
            </span>
          </template>

          <div class="settings-section loading-wrap" :aria-busy="loading || undefined">
            <div v-if="loading" class="compat-loading-mask" aria-busy="true">
              <UIcon name="i-lucide-loader-circle" class="animate-spin" />
            </div>
            <CompatForm :model="basicSettings" label-width="120px" style="max-width: 600px">
              <CompatFormItem label="工厂名称">
                <CompatInput v-model="basicSettings.factoryName" placeholder="请输入工厂名称" />
              </CompatFormItem>
              <CompatFormItem label="时区">
                <CompatSelect v-model="basicSettings.timezone" style="width: 100%">
                  <CompatOption label="中国标准时间 (UTC+8)" value="Asia/Shanghai" />
                  <CompatOption label="日本标准时间 (UTC+9)" value="Asia/Tokyo" />
                  <CompatOption label="韩国标准时间 (UTC+9)" value="Asia/Seoul" />
                </CompatSelect>
              </CompatFormItem>
              <CompatFormItem label="语言">
                <CompatSelect v-model="basicSettings.language" style="width: 100%">
                  <CompatOption label="简体中文" value="zh-CN" />
                  <CompatOption label="English" value="en-US" />
                </CompatSelect>
              </CompatFormItem>
              <CompatFormItem label="日期格式">
                <CompatSelect v-model="basicSettings.dateFormat" style="width: 100%">
                  <CompatOption label="YYYY-MM-DD" value="YYYY-MM-DD" />
                  <CompatOption label="DD/MM/YYYY" value="DD/MM/YYYY" />
                  <CompatOption label="MM/DD/YYYY" value="MM/DD/YYYY" />
                </CompatSelect>
              </CompatFormItem>
              <CompatFormItem label="工作开始时间">
                <CompatTimeSelect
                  v-model="basicSettings.workStartTime"
                  :max-time="basicSettings.workEndTime"
                  placeholder="选择时间"
                  start="06:00"
                  step="00:30"
                  end="12:00"
                  style="width: 100%"
                />
              </CompatFormItem>
              <CompatFormItem label="工作结束时间">
                <CompatTimeSelect
                  v-model="basicSettings.workEndTime"
                  :min-time="basicSettings.workStartTime"
                  placeholder="选择时间"
                  start="12:00"
                  step="00:30"
                  end="23:00"
                  style="width: 100%"
                />
              </CompatFormItem>
              <CompatFormItem>
                <CompatButton type="primary" :loading="saving" @click="saveBasicSettings" :disabled="!canWrite">
                  保存设置
                </CompatButton>
              </CompatFormItem>
            </CompatForm>
          </div>
        </CompatTabPane>

        <!-- 通知设置 -->
        <CompatTabPane name="notification">
          <template #label>
            <span class="tab-label">
              <UIcon name="i-lucide-bell" />
              通知设置
            </span>
          </template>

          <div class="settings-section loading-wrap" :aria-busy="loading || undefined">
            <div v-if="loading" class="compat-loading-mask" aria-busy="true">
              <UIcon name="i-lucide-loader-circle" class="animate-spin" />
            </div>
            <CompatForm :model="notificationSettings" label-width="150px" style="max-width: 600px">
              <CompatFormItem label="邮件通知">
                <CompatSwitch v-model="notificationSettings.emailNotification" />
                <span class="form-tip">接收系统邮件通知</span>
              </CompatFormItem>
              <CompatFormItem label="短信通知">
                <CompatSwitch v-model="notificationSettings.smsNotification" />
                <span class="form-tip">接收短信提醒（可能产生费用）</span>
              </CompatFormItem>
              <CompatFormItem label="告警通知">
                <CompatSwitch v-model="notificationSettings.alertNotification" />
                <span class="form-tip">接收设备告警通知</span>
              </CompatFormItem>
              <CompatFormItem label="维护提醒">
                <CompatSwitch v-model="notificationSettings.maintenanceReminder" />
                <span class="form-tip">设备维护到期提醒</span>
              </CompatFormItem>
              <CompatFormItem label="提前提醒天数">
                <CompatInputNumber v-model="notificationSettings.reminderDays" :min="1" :max="30" />
                <span class="form-tip">维护到期前几天提醒</span>
              </CompatFormItem>
              <CompatFormItem>
                <CompatButton type="primary" :loading="saving" @click="saveNotificationSettings" :disabled="!canWrite">
                  保存设置
                </CompatButton>
              </CompatFormItem>
            </CompatForm>
          </div>
        </CompatTabPane>

        <!-- 安全设置 -->
        <CompatTabPane name="security">
          <template #label>
            <span class="tab-label">
              <UIcon name="i-lucide-lock" />
              安全设置
            </span>
          </template>

          <div class="settings-section loading-wrap" :aria-busy="loading || undefined">
            <div v-if="loading" class="compat-loading-mask" aria-busy="true">
              <UIcon name="i-lucide-loader-circle" class="animate-spin" />
            </div>
            <CompatForm :model="securitySettings" label-width="150px" style="max-width: 600px">
              <CompatFormItem label="密码最小长度">
                <CompatInputNumber v-model="securitySettings.passwordMinLength" :min="6" :max="20" />
              </CompatFormItem>
              <CompatFormItem label="要求包含大写字母">
                <CompatSwitch v-model="securitySettings.passwordRequireUppercase" />
              </CompatFormItem>
              <CompatFormItem label="要求包含数字">
                <CompatSwitch v-model="securitySettings.passwordRequireNumber" />
              </CompatFormItem>
              <CompatFormItem label="最大登录尝试次数">
                <CompatInputNumber v-model="securitySettings.maxLoginAttempts" :min="3" :max="10" />
                <span class="form-tip">超过次数后锁定账户</span>
              </CompatFormItem>
              <CompatFormItem>
                <CompatButton type="primary" :loading="saving" @click="saveSecuritySettings" :disabled="!canWrite">
                  保存设置
                </CompatButton>
              </CompatFormItem>
            </CompatForm>
          </div>
        </CompatTabPane>

        <!-- 系统状态 -->
        <CompatTabPane name="status">
          <template #label>
            <span class="tab-label">
              <UIcon name="i-lucide-monitor" />
              系统状态
            </span>
          </template>

          <div class="settings-section">
            <CompatDescriptions :column="1" border style="max-width: 600px">
              <CompatDescriptionsItem label="系统版本">
                {{ systemStatus.version }}
              </CompatDescriptionsItem>
              <CompatDescriptionsItem label="服务器状态">
                <CompatTag :type="systemStatus.serverStatus === 'running' ? 'success' : 'danger'">
                  {{ systemStatus.serverStatus === 'running' ? '运行中' : '异常' }}
                </CompatTag>
              </CompatDescriptionsItem>
              <CompatDescriptionsItem label="上次备份">
                {{ systemStatus.lastBackup || '暂无备份记录' }}
              </CompatDescriptionsItem>
              <CompatDescriptionsItem label="数据库大小">
                {{ systemStatus.databaseSize || '-' }}
              </CompatDescriptionsItem>
            </CompatDescriptions>
          </div>
        </CompatTabPane>

        <!-- 成本设置 -->
        <CompatTabPane name="cost">
          <template #label>
            <span class="tab-label">
              <UIcon name="i-lucide-coins" />
              成本设置
            </span>
          </template>

          <div class="settings-section">
            <CompatForm label-width="160px" style="max-width: 600px">
              <CompatFormItem label="工时单价 (¥/工时)">
                <CompatInputNumber
                  v-model="laborHourlyRate"
                  :min="0.01"
                  :precision="2"
                  :controls="true"
                  placeholder="按默认 26"
                  style="width: 200px"
                />
                <div v-if="laborHourlyRate == null" class="form-tip" style="margin-left: 0; margin-top: 6px; display: block">
                  未配置时按默认 ¥26/工时计入人工成本
                </div>
              </CompatFormItem>
              <CompatFormItem>
                <CompatButton type="primary" :loading="saving" @click="saveCostSettings" :disabled="!canWrite">
                  保存设置
                </CompatButton>
              </CompatFormItem>
            </CompatForm>
          </div>
        </CompatTabPane>

        <!-- 生产设置 -->
        <CompatTabPane name="production">
          <template #label>
            <span class="tab-label">
              <UIcon name="i-lucide-gauge" />
              生产设置
            </span>
          </template>

          <div class="settings-section">
            <CompatForm label-width="180px" style="max-width: 680px">
              <CompatFormItem label="出成报工超收容差 (%)">
                <CompatInputNumber
                  v-model="yieldOverReceiptTolerancePct"
                  :min="0"
                  :max="200"
                  :step="5"
                  :precision="2"
                  :controls="true"
                  placeholder="留空=用系统默认"
                  style="width: 200px"
                  data-testid="yield-over-receipt-tolerance-input"
                />
                <div class="form-tip" style="margin-left: 0; margin-top: 6px; display: block">
                  报工产出的告警上限 = 目标产出 × (1 + 本容差)。目标产出 = 投入量 × 工序的「标准出成率上限」。
                </div>
                <div v-if="yieldOverReceiptTolerancePct == null" class="form-tip" style="margin-left: 0; margin-top: 4px; display: block">
                  未配置时按系统默认容差计算；App 报工界面显示的百分比会跟着这里改。
                </div>
              </CompatFormItem>
              <CompatFormItem>
                <CompatButton type="primary" :loading="saving" @click="saveProductionSettings" :disabled="!canWrite">
                  保存设置
                </CompatButton>
              </CompatFormItem>
            </CompatForm>
          </div>
          <FactoryOnboardingPolicyEditor
            v-if="activeTab === 'production' && factoryId && authStore.currentRole === 'factory_super_admin'"
            :factory-id="factoryId"
          />
        </CompatTabPane>

        <!-- 审批规则 (纪律排查 B1–B3 / B11 / B15) -->
        <CompatTabPane v-if="canEditApprovalPolicy && factoryId" name="approval">
          <template #label>
            <span class="tab-label">
              <UIcon name="i-lucide-stamp" />
              审批规则
            </span>
          </template>
          <div class="settings-section">
            <ApprovalPolicySettings :factory-id="factoryId" />
            <CompatDivider content-position="left">谁能审批</CompatDivider>
            <ApprovalPermissionMatrix :factory-id="factoryId" />
          </div>
        </CompatTabPane>
      </CompatTabs>
    </UCard>
  </div>
</template>

<style lang="scss" scoped>
.page-wrapper {
  height: 100%;
  width: 100%;
  display: flex;
  flex-direction: column;
}

.page-card {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.card-header {
  .page-title {
    font-size: 16px;
    font-weight: 600;
    color: var(--cs-text);
  }
}

.settings-tabs {
  height: 100%;
}

.tab-label {
  display: flex;
  align-items: center;
  gap: 6px;
}

.settings-section {
  padding: 20px 0;
}

.loading-wrap {
  position: relative;
}

.compat-loading-mask {
  position: absolute;
  inset: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--cs-surface) 75%, transparent);
  color: var(--cs-primary);
}

.form-tip {
  margin-left: 12px;
  font-size: 12px;
  color: var(--cs-muted);
}
</style>
