<script setup lang="ts">
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { CompatIcon, CompatTag } from '@/components/compat';

const route = useRoute();
const router = useRouter();

// 角色名称映射
const roleNames: Record<string, string> = {
  operator: '操作员',
  quality_inspector: '质检员',
  warehouse_worker: '仓库工人'
};

const roleName = computed(() => {
  const role = route.query.role as string;
  return roleNames[role] || role || '您的角色';
});

function goToLogin() {
  router.push('/login');
}
</script>

<template>
  <div class="mobile-only-page">
    <div class="content-card">
      <!-- 图标区域 -->
      <div class="icon-container">
        <CompatIcon :size="80" class="mobile-icon" icon="i-lucide-smartphone" />
        <CompatIcon :size="32" class="warning-badge" icon="i-lucide-triangle-alert" />
      </div>

      <!-- 标题 -->
      <h1 class="title">请使用移动端 App</h1>

      <!-- 说明信息 -->
      <div class="message-box">
        <p class="role-info">
          <CompatTag type="info" size="large">{{ roleName }}</CompatTag>
        </p>
        <p class="description">
          您的账号目前没有开通任何网页功能（由工厂权限配置决定），<br />
          请使用 <strong>白垩纪AI Agent App</strong> 进行操作。
        </p>
      </div>

      <!-- 功能说明 -->
      <div class="features">
        <h3>移动端支持的功能：</h3>
        <ul>
          <li v-if="route.query.role === 'operator'">
            <CompatIcon icon="i-lucide-check" />
            生产操作记录
          </li>
          <li v-if="route.query.role === 'operator'">
            <CompatIcon icon="i-lucide-check" />
            批次扫码登记
          </li>
          <li v-if="route.query.role === 'quality_inspector'">
            <CompatIcon icon="i-lucide-check" />
            质检记录填写
          </li>
          <li v-if="route.query.role === 'quality_inspector'">
            <CompatIcon icon="i-lucide-check" />
            拍照上传
          </li>
          <li v-if="route.query.role === 'warehouse_worker'">
            <CompatIcon icon="i-lucide-check" />
            入库/出库操作
          </li>
          <li v-if="route.query.role === 'warehouse_worker'">
            <CompatIcon icon="i-lucide-check" />
            库存盘点
          </li>
          <li>
            <CompatIcon icon="i-lucide-check" />
            考勤打卡
          </li>
          <li>
            <CompatIcon icon="i-lucide-check" />
            消息通知
          </li>
        </ul>
      </div>

      <!-- 二维码区域 (占位) -->
      <div class="qr-section">
        <div class="qr-placeholder">
          <CompatIcon :size="48" icon="i-lucide-smartphone" />
          <p>扫描二维码下载 App</p>
        </div>
        <p class="qr-hint">或联系管理员获取安装包</p>
      </div>

      <!-- 操作按钮 -->
      <div class="actions">
        <UButton color="primary" size="lg" block @click="goToLogin">
          返回登录（切换账号）
        </UButton>
      </div>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.mobile-only-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  padding: 20px;
}

.content-card {
  background: white;
  border-radius: 16px;
  padding: 48px;
  max-width: 500px;
  width: 100%;
  text-align: center;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
}

.icon-container {
  position: relative;
  display: inline-block;
  margin-bottom: 24px;

  .mobile-icon {
    color: var(--cs-primary);
  }

  .warning-badge {
    position: absolute;
    bottom: -4px;
    right: -8px;
    color: #e6a23c;
    background: white;
    border-radius: 50%;
    padding: 4px;
  }
}

.title {
  font-size: 28px;
  font-weight: 600;
  color: #303133;
  margin: 0 0 24px 0;
}

.message-box {
  background: var(--cs-surface-subtle);
  border-radius: 8px;
  padding: 20px;
  margin-bottom: 24px;

  .role-info {
    margin: 0 0 12px 0;
  }

  .description {
    margin: 0;
    font-size: 14px;
    color: #606266;
    line-height: 1.8;
  }
}

.features {
  text-align: left;
  margin-bottom: 24px;

  h3 {
    font-size: 14px;
    color: var(--cs-muted);
    margin: 0 0 12px 0;
    font-weight: 500;
  }

  ul {
    list-style: none;
    padding: 0;
    margin: 0;

    li {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 8px 0;
      font-size: 14px;
      color: var(--cs-muted);

      > span {
        color: var(--cs-success);
      }
    }
  }
}

.qr-section {
  margin-bottom: 32px;

  .qr-placeholder {
    width: 150px;
    height: 150px;
    border: 2px dashed #dcdfe6;
    border-radius: 8px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    margin: 0 auto 12px;
    color: var(--cs-muted);

    p {
      margin: 8px 0 0 0;
      font-size: 12px;
    }
  }

  .qr-hint {
    margin: 0;
    font-size: 12px;
    color: #c0c4cc;
  }
}

.actions {
  width: 100%;
}
</style>
