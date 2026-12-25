<!--
  FactorySettingsPanel — Phase B Factory Config Hub sub-tab 6.

  工厂总设置 (基本信息 + 国际化 + 功能开关).
-->
<template>
  <div class="factory-settings-panel">
    <CompatSkeleton v-if="loading" :rows="5" animated />
    <CompatForm
      v-else
      :model="form"
      label-width="200px"
      class="form"
      :disabled="saving"
    >
      <CompatDivider content-position="left">基本信息</CompatDivider>
      <CompatFormItem label="工厂名称">
        <CompatInput v-model="form.factoryName" />
      </CompatFormItem>
      <CompatFormItem label="工厂地址">
        <CompatInput v-model="form.factoryAddress" />
      </CompatFormItem>
      <CompatFormItem label="联系电话">
        <CompatInput v-model="form.contactPhone" />
      </CompatFormItem>
      <CompatFormItem label="联系邮箱">
        <CompatInput v-model="form.contactEmail" />
      </CompatFormItem>
      <CompatFormItem label="工作小时/天">
        <CompatInputNumber v-model="form.workingHours" :min="0" :max="24" />
      </CompatFormItem>

      <CompatDivider content-position="left">国际化 / 显示</CompatDivider>
      <CompatFormItem label="语言">
        <CompatSelect v-model="form.language">
          <CompatOption label="简体中文" value="zh-CN" />
          <CompatOption label="English" value="en-US" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem label="时区">
        <CompatSelect v-model="form.timezone">
          <CompatOption label="Asia/Shanghai" value="Asia/Shanghai" />
          <CompatOption label="UTC" value="UTC" />
          <CompatOption label="America/New_York" value="America/New_York" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem label="货币">
        <CompatSelect v-model="form.currency">
          <CompatOption label="人民币 (CNY)" value="CNY" />
          <CompatOption label="美元 (USD)" value="USD" />
          <CompatOption label="欧元 (EUR)" value="EUR" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem label="日期格式">
        <CompatInput v-model="form.dateFormat" placeholder="yyyy-MM-dd" />
      </CompatFormItem>

      <CompatDivider content-position="left">用户注册</CompatDivider>
      <CompatFormItem label="允许自注册">
        <CompatSwitch v-model="form.allowSelfRegistration" />
      </CompatFormItem>
      <CompatFormItem label="需要管理员审批">
        <CompatSwitch v-model="form.requireAdminApproval" />
      </CompatFormItem>
      <CompatFormItem label="默认用户角色">
        <CompatInput v-model="form.defaultUserRole" placeholder="viewer / operator" />
      </CompatFormItem>

      <CompatDivider content-position="left">功能开关</CompatDivider>
      <CompatFormItem label="启用二维码">
        <CompatSwitch v-model="form.enableQrCode" />
      </CompatFormItem>
      <CompatFormItem label="启用批次管理">
        <CompatSwitch v-model="form.enableBatchManagement" />
      </CompatFormItem>
      <CompatFormItem label="启用质量检测">
        <CompatSwitch v-model="form.enableQualityCheck" />
      </CompatFormItem>
      <CompatFormItem label="启用成本核算">
        <CompatSwitch v-model="form.enableCostCalculation" />
      </CompatFormItem>
      <CompatFormItem label="发货收入口径">
        <CompatSelect v-model="form.shippedRevenueBasis" aria-label="发货收入口径">
          <CompatOption label="折扣前，未扣退货" value="GROSS" />
          <CompatOption label="扣折扣与退货后净额" value="NET" />
        </CompatSelect>
        <CompatText type="info" size="small">用于经营分析的系统毛利，收入均为不含税金额。</CompatText>
      </CompatFormItem>
      <CompatFormItem label="启用设备管理">
        <CompatSwitch v-model="form.enableEquipmentManagement" />
      </CompatFormItem>
      <CompatFormItem label="启用考勤管理">
        <CompatSwitch v-model="form.enableAttendance" />
      </CompatFormItem>
      <CompatFormItem label="新建计划默认两点报工（仅头尾报）">
        <div class="reporting-mode-setting">
          <CompatSwitch v-model="form.skipProcessReportingDefault" />
          <CompatText type="info" size="small">
            开启=新计划默认只报领料投入+末道产出两点（适合头尾两点报工的工厂）；关闭=逐道报工（每工序都报）。单计划仍可单独覆盖。
          </CompatText>
        </div>
      </CompatFormItem>
      <CompatFormItem label="报工前必须领料确认">
        <div class="reporting-mode-setting">
          <CompatSwitch v-model="form.requireRequisitionBeforeReport" />
          <CompatText type="info" size="small">
            开启=生产报工前，该计划必须先生成领料单、由仓管拣货确认并调拨到生产仓，否则报工被拦截（强制"仓管没确认领料，生产不能报工"料流）。关闭（默认）=报工照旧，从物料所在原料仓/物流仓消耗。请在仓管培训到位后再逐工厂开启。
          </CompatText>
        </div>
      </CompatFormItem>
      <CompatFormItem label="缺料时拦开工">
        <div class="reporting-mode-setting">
          <CompatSwitch v-model="form.blockStartOnOpenShortage" />
          <CompatText type="info" size="small">
            开启=计划所属订单的缺料还没解决时不能开工；确需开工要填写原因，原因记入「缺料异常」的处理记录。关闭（默认）=开工照旧，缺料只提示不拦（六膳门现行做法）。
          </CompatText>
        </div>
      </CompatFormItem>
      <CompatFormItem :label="t('factory.settings_panel.voucherOaGateLabel')">
        <div class="reporting-mode-setting">
          <CompatSwitch v-model="form.blockVoucherBeforeSalesApproval" data-testid="voucher-oa-gate-switch" />
          <CompatText type="info" size="small">
            {{ t('factory.settings_panel.voucherOaGateHint') }}
          </CompatText>
        </div>
      </CompatFormItem>
      <CompatFormItem :label="t('factory.settings_panel.wipOverflowLabel')">
        <div class="reporting-mode-setting">
          <CompatSwitch v-model="form.wipOverflowOffsetsOtherOrders" data-testid="wip-overflow-switch" />
          <CompatText type="info" size="small">
            {{ t('factory.settings_panel.wipOverflowHint') }}
          </CompatText>
        </div>
      </CompatFormItem>
      <CompatFormItem label="允许本人审批">
        <div class="reporting-mode-setting">
          <CompatSwitch v-model="form.allowSelfApproval" data-testid="allow-self-approval-switch" />
          <CompatText type="info" size="small">
            开启=报工撤回、盘点差异、不合格品处置/特批、改价、退款可以由提交人自己审批，但每次必须写原因，审批记录标注为本人审批。关闭（默认）=审批人不能是提交人（四眼）。只有一个人能审批的小厂才建议开启。
          </CompatText>
        </div>
      </CompatFormItem>
      <CompatFormItem label="改价审批阈值">
        <div class="reporting-mode-setting">
          <span>降价超过</span>
          <CompatInputNumber v-model="form.priceDecreaseApprovalPct" :min="0.01" :max="999.99" :precision="2" :step="1" controls-position="right" style="width: 130px" />
          <span>% 或 涨价超过</span>
          <CompatInputNumber v-model="form.priceIncreaseApprovalPct" :min="0.01" :max="999.99" :precision="2" :step="1" controls-position="right" style="width: 130px" />
          <span>% 需要审批（默认 10% / 20%）</span>
        </div>
      </CompatFormItem>

      <CompatFormItem>
        <CompatButton type="primary" :loading="saving" @click="onSave">保存设置</CompatButton>
        <CompatButton @click="loadData">刷新</CompatButton>
        <CompatText type="info" size="small" style="margin-left: 12px">
          v{{ form.version ?? 0 }} (并发控制)
        </CompatText>
      </CompatFormItem>
    </CompatForm>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  CompatButton,
  CompatDivider,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatSkeleton,
  CompatSwitch,
  CompatText,
} from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import { getSettings, updateSettings, type FactorySettings } from '@/api/factoryConfigHub'

const { t } = useI18n()
const { notify, confirmBox } = usePlatformAFeedback()

interface Props {
  factoryId: string
}
const props = defineProps<Props>()

const loading = ref(false)
const saving = ref(false)
const form = reactive<FactorySettings>({
  factoryId: props.factoryId,
  language: 'zh-CN',
  timezone: 'Asia/Shanghai',
  currency: 'CNY',
  dateFormat: 'yyyy-MM-dd',
  workingHours: 8,
  enableQrCode: true,
  enableBatchManagement: true,
  enableQualityCheck: true,
  enableCostCalculation: true,
  enableEquipmentManagement: true,
  enableAttendance: true,
  skipProcessReportingDefault: false,
  requireRequisitionBeforeReport: false,
  blockStartOnOpenShortage: false,
  blockVoucherBeforeSalesApproval: true,
  wipOverflowOffsetsOtherOrders: false,
  allowSelfApproval: false,
  priceDecreaseApprovalPct: 10,
  priceIncreaseApprovalPct: 20,
  allowSelfRegistration: false,
  requireAdminApproval: true,
  defaultUserRole: 'viewer',
  version: 0,
})

async function loadData() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await getSettings(props.factoryId)
    if (res.success && res.data) {
      Object.assign(form, res.data)
    }
  } finally {
    loading.value = false
  }
}

async function onSave() {
  saving.value = true
  try {
    const res = await updateSettings(props.factoryId, { ...form })
    if (res.success && res.data) {
      Object.assign(form, res.data)
      notify.success('工厂设置已保存')
    }
  } catch (e: any) {
    const errorCode = e?.response?.data?.errorCode
    if (errorCode === 'VERSION_CONFLICT') {
      await confirmBox(
        '设置已被他人修改, 是否加载最新版本?',
        '并发冲突',
        { type: 'warning', confirmButtonText: '加载最新', cancelButtonText: '保留我的编辑' },
      ).then(loadData).catch(() => { /* noop */ })
    }
  } finally {
    saving.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.factory-settings-panel {
  padding: 8px 0;
}
.form {
  max-width: 700px;
}
.reporting-mode-setting {
  display: flex;
  align-items: center;
  gap: 12px;
  line-height: 1.5;
}
</style>
