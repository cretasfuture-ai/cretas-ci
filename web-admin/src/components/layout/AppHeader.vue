<script setup lang="ts">
import { canStartDemo } from '@/demo/demoCapability';
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { navigationLabel } from '@/i18n/navigation';
import { effectiveLocale } from '@/i18n/preferences';
import LanguageSelect from './LanguageSelect.vue';
import { useRouter, useRoute } from 'vue-router';
import { useAppStore } from '@/store/modules/app';
import { useAuthStore } from '@/store/modules/auth';
import { roleDisplayName } from '@/utils/roleDisplay';
import { usePlatformFactoryContextStore } from '@/store/modules/platformFactoryContext';
import { useNavigationVisibilityStore } from '@/store/modules/navigationVisibility';
import { factoryMenuForType, groupedMenuConfig, menuTrail, projectSmartBiMenu } from './menuConfig';
import { isSmartBiTrial } from '@/router/smartBiNavigation';
import { usePinnedMenu } from './pinnedMenu';
import { rememberTourOrigin } from '@/demo/tour/storage';
import { Star, StarFilled } from '@element-plus/icons-vue';
import { ElMessageBox, ElMessage } from 'element-plus';
import { Fold, Expand, SwitchButton, Refresh, Moon, Sunny, Box, ArrowLeft, VideoPlay, Lock } from '@element-plus/icons-vue';
import {
  CompatBreadcrumb,
  CompatBreadcrumbItem,
  CompatButton,
  CompatDialog,
  CompatDropdown,
  CompatDropdownItem,
  CompatDropdownMenu,
  CompatIcon,
  CompatTag,
  CompatTooltip,
} from '@/components/compat';
import ReminderBell from '@/components/notifications/ReminderBell.vue';
import AlertNotificationBell from '@/components/notifications/AlertNotificationBell.vue';
import DefaultPasswordPrompt from './DefaultPasswordPrompt.vue';

const router = useRouter();
const { t } = useI18n();
const settingsOpen = ref(false);
const passwordDialogOpen = ref(false);
const currentLanguage = computed(() => t(`common.language.names.${effectiveLocale.value}`));
const route = useRoute();
const appStore = useAppStore();
const authStore = useAuthStore();
const factoryView = usePlatformFactoryContextStore();
const navigationVisibility = useNavigationVisibilityStore();
const currentFactoryMenu = computed(() => {
  const snapshot = navigationVisibility.snapshot;
  const identityMatches = navigationVisibility.status === 'ready'
    && snapshot?.actorId === String(authStore.user?.id || '')
    && snapshot?.factoryId === (factoryView.factoryId || authStore.factoryId)
    && snapshot?.role === authStore.currentRole
    && snapshot?.isPlatform === authStore.isPlatform;
  const menu = factoryMenuForType(factoryView.context?.factoryType || authStore.factoryType,
    identityMatches ? snapshot?.menuProfile : undefined);
  return projectSmartBiMenu(menu, !authStore.isPlatform && isSmartBiTrial(authStore.factoryId, authStore.user?.username));
});

// 面包屑
//
// 默认由 route.matched 的 meta.title 链拼出来, 即**跟着 URL 前缀走**。
// 但少数页面的 URL 前缀与它在侧边栏里的归属不一致 —— 例如 /system/users「账号管理」
// 挂在侧边栏的「人事管理」下 (建号/改角色是 HR 的活), URL 前缀是历史遗留。
// 这时面包屑跟 URL 走就会和侧边栏各说各话: owner 2026-09-01 在 LIUSHANMEN 上
// 按「系统管理」找账号管理找不到, 从人事管理点进去后面包屑却写着「系统管理」。
//
// ⇒ 路由可以用 meta.breadcrumbParent 显式声明「我在导航里的上一级叫什么」,
//   面包屑以它为准。⛔ 不改 URL(存量深链/书签), 也不搬菜单(业务归属是对的)。
// P2「常用」：当前页是原型分组侧栏里的一个菜单项时，可在面包屑旁加入/移出常用（存本机浏览器）。
const pinnedMenu = usePinnedMenu();
// 只有「当前路由正好是侧栏里看得见的一个菜单叶子」才能钉（详情子路由不算；看不见的不算）。
const pinnablePath = computed<string | null>(() => {
  if (authStore.isPlatform || authStore.currentRole === 'finance_manager' || !pinnedMenu.currentKey.value) return null;
  if (factoryMenuForType(factoryView.context?.factoryType || authStore.factoryType) !== groupedMenuConfig) return null;
  const trail = menuTrail(currentFactoryMenu.value, route.fullPath);
  const leaf = trail?.[trail.length - 1];
  if (!leaf || leaf.path.split(/[?#]/)[0] !== route.path) return null;
  return pinnedMenu.canPin(leaf.path) ? leaf.path : null;
});
const currentPinned = computed(() => !!pinnablePath.value && pinnedMenu.isPinned(pinnablePath.value));

const breadcrumbs = computed(() => {
  // P2：原型分组侧栏下，面包屑按菜单树取「组 › 项 › 子项」，与用户在侧栏里点的名字一致。
  // 平台侧栏、财务主管专用菜单、餐饮/物流（原分组）仍走路由 meta.title。
  const useGroupedLayout = !authStore.isPlatform
    && authStore.currentRole !== 'finance_manager'
    && factoryMenuForType(factoryView.context?.factoryType || authStore.factoryType) === groupedMenuConfig;
  const trail = useGroupedLayout ? menuTrail(currentFactoryMenu.value, route.fullPath) : null;
  if (trail && trail.length > 1) {
    const leaf = trail[trail.length - 1];
    const isLeafItself = leaf.path.split(/[?#]/)[0] === route.path;
    // 分组/展示分组不是路由，不可点
    const crumbs = trail.slice(0, -1).map((node) => ({ path: '', title: node.title }));
    if (isLeafItself) return [...crumbs, { path: '', title: leaf.title }];
    // 详情等子路由（/sales/orders/:id）：菜单那一级可点回列表，末项补当前路由标题（审查 #1692 第 1 条）
    const routeTitle = [...route.matched].reverse().find((r) => typeof r.meta.title === 'string' && r.meta.title)?.meta.title as string | undefined;
    const tail = routeTitle && routeTitle !== leaf.title ? [{ path: '', title: routeTitle }] : [];
    return [...crumbs, { path: leaf.path, title: leaf.title }, ...tail];
  }
  const matched = route.matched.filter(r => r.meta.title);
  const override = route.meta.breadcrumbParent as string | undefined;
  if (!override) {
    return matched.map(r => ({ path: r.path, title: r.meta.title as string }));
  }
  // 末级(当前页)保留, 它上面的那一级换成声明的归属。
  const leaf = matched[matched.length - 1];
  return [
    { path: '', title: override },
    { path: leaf.path, title: leaf.meta.title as string },
  ];
});

// 用户信息
const userInfo = computed(() => ({
  name: authStore.user?.fullName || authStore.user?.username || t('common.header.user'),
  role: roleDisplayName(authStore.currentRole, authStore.roleMetadata?.displayName) || t('common.header.role'),
  factoryId: authStore.factoryId
}));
const showF006Demo = computed(() => canStartDemo(authStore.factoryId, authStore.user?.id, authStore.currentRole));

// 切换侧边栏（桌面折叠 / 移动端打开抽屉）
function openModulePreview(): void {
  rememberTourOrigin(route.fullPath, document.querySelector('main.app-content')?.scrollTop ?? 0);
  void router.push('/demo-tour');
}

function toggleSidebar() {
  if (appStore.isMobile) {
    appStore.openMobileMenu();
  } else {
    appStore.toggleSidebar();
  }
}

// 刷新页面
function handleRefresh() {
  router.go(0);
}

function returnToPlatform(): void {
  factoryView.leaveFactoryView();
  void router.push('/platform/factories');
}

// 退出登录
async function handleLogout() {
  try {
    await ElMessageBox.confirm(t('common.header.confirmLogout'), t('common.header.notice'), {
      confirmButtonText: t('common.action.ok'),
      cancelButtonText: t('common.action.cancel'),
      type: 'warning'
    });

    await authStore.logout();
    ElMessage.success(t('common.header.signedOut'));
    router.push('/login');
  } catch (e) {
    // 用户取消
  }
}

function handleUserMenuCommand(cmd: unknown): void {
  if (cmd === 'settings') settingsOpen.value = true;
  else if (cmd === 'password') passwordDialogOpen.value = true;
  else if (cmd === 'logout') void handleLogout();
}
</script>

<template>
  <header class="app-header" :class="{ 'is-factory-view': factoryView.isViewingFactory }">
    <div class="header-left">
      <!-- 折叠/汉堡按钮 -->
      <CompatIcon class="collapse-btn" @click="toggleSidebar">
        <Fold v-if="!appStore.sidebarCollapsed && !appStore.isMobile" />
        <Expand v-else />
      </CompatIcon>

      <!-- 面包屑（移动端隐藏） -->
      <CompatBreadcrumb v-if="!appStore.isMobile" separator="/">
        <CompatBreadcrumbItem
          v-for="(item, index) in breadcrumbs"
          :key="`${index}-${item.title}`"
          :to="item.path || undefined"
        >
          {{ navigationLabel(item.title) }}
        </CompatBreadcrumbItem>
      </CompatBreadcrumb>
      <CompatTooltip v-if="!appStore.isMobile && pinnablePath" :content="t(currentPinned ? 'common.header.unpin' : 'common.header.pinHint')" placement="bottom">
        <button
          type="button"
          class="pin-toggle"
          :class="{ 'is-pinned': currentPinned }"
          :aria-pressed="currentPinned"
          :aria-label="t(currentPinned ? 'common.header.unpin' : 'common.header.pin')"
          @click="pinnedMenu.toggle(pinnablePath!)"
        >
          <CompatIcon><StarFilled v-if="currentPinned" /><Star v-else /></CompatIcon>
        </button>
      </CompatTooltip>
    </div>

    <div class="header-right">
      <div v-if="factoryView.isViewingFactory" class="factory-view-status" role="status">
        <CompatIcon><Box /></CompatIcon>
        <span><strong>{{ factoryView.factoryName }}</strong> · {{ t('common.header.readOnly') }}</span>
        <CompatTag size="small" type="warning" class="factory-view-tag">{{ t('common.header.platformIdentity') }}</CompatTag>
        <CompatButton size="small" type="primary" plain @click="returnToPlatform">
          <CompatIcon><ArrowLeft /></CompatIcon> {{ t('common.header.returnPlatform') }}
        </CompatButton>
      </div>
      <CompatTooltip v-if="showF006Demo" :content="t('common.header.demo')" placement="bottom">
        <CompatButton class="demo-flow-entry" type="primary" plain size="small" @click="router.push('/demo-flow')">
          <CompatIcon><VideoPlay /></CompatIcon><span>{{ t('common.header.demo') }}</span>
        </CompatButton>
      </CompatTooltip>
      <CompatButton v-if="authStore.currentRole === 'factory_super_admin' && !authStore.isPlatform"
        type="primary" plain size="small" @click="openModulePreview">
        <CompatIcon><VideoPlay /></CompatIcon><span>{{ t('common.demoTour.entry') }}</span>
      </CompatButton>
      <!-- 暗色模式切换 -->
      <CompatTooltip :content="t(appStore.theme === 'light' ? 'common.header.dark' : 'common.header.light')" placement="bottom">
        <CompatIcon class="header-action" @click="appStore.toggleTheme()">
          <Moon v-if="appStore.theme === 'light'" />
          <Sunny v-else />
        </CompatIcon>
      </CompatTooltip>

      <!-- 2026-07-11: 站内通知 bell (含餐饮经营体检预警/反回扣推送) -->
      <AlertNotificationBell v-if="!factoryView.isViewingFactory" />

      <!-- Sprint 4 W2 S-REMIND-1: 我的提醒 bell badge -->
      <ReminderBell v-if="!factoryView.isViewingFactory" />

      <!-- 刷新按钮 -->
      <CompatTooltip :content="t('common.header.refresh')" placement="bottom">
        <CompatIcon class="header-action" @click="handleRefresh">
          <Refresh />
        </CompatIcon>
      </CompatTooltip>

      <LanguageSelect />
      <!-- 用户下拉菜单 -->
      <CompatDropdown trigger="click" @command="handleUserMenuCommand">
        <div class="user-info">
          <UAvatar size="md" icon="i-lucide-user" class="user-avatar" />
          <div class="user-detail">
            <span class="user-name">{{ userInfo.name }}</span>
            <span class="user-role">{{ userInfo.role }}</span>
          </div>
        </div>
        <template #dropdown>
          <CompatDropdownMenu>
            <CompatDropdownItem v-if="userInfo.factoryId">
              <CompatIcon><Box /></CompatIcon>
              {{ t('common.header.factory', { id: userInfo.factoryId }) }}
            </CompatDropdownItem>
            <CompatDropdownItem command="settings">
              {{ t('common.language.settings') }}
            </CompatDropdownItem>
            <CompatDropdownItem command="password">
              <CompatIcon><Lock /></CompatIcon>
              {{ t('common.defaultPasswordPrompt.menuAction') }}
            </CompatDropdownItem>
            <CompatDropdownItem divided command="logout">
              <CompatIcon><SwitchButton /></CompatIcon>
              {{ t('common.header.logout') }}
            </CompatDropdownItem>
          </CompatDropdownMenu>
        </template>
      </CompatDropdown>
    </div>
    <CompatDialog v-model="settingsOpen" :title="t('common.language.settings')" width="min(24rem, calc(100vw - 2rem))" append-to-body>
      <LanguageSelect allow-inherit />
      <p class="mt-2">{{ t('common.language.effective', { language: currentLanguage }) }}</p>
    </CompatDialog>
    <DefaultPasswordPrompt v-model:manual-open="passwordDialogOpen" :auto-prompt="false" />
  </header>
</template>

<style lang="scss" scoped>
.app-header {
  height: 64px;
  background-color: var(--cs-surface);
  border-bottom: 1px solid var(--cs-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
  position: sticky;
  top: 0;
  z-index: 99;
}

.pin-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  margin-left: 8px;
  border: 0;
  border-radius: var(--cs-radius-sm, 6px);
  background: transparent;
  color: var(--cs-muted, #526278);
  cursor: pointer;
  &:hover, &:focus-visible { background: var(--cs-primary-soft, #edf4fb); color: var(--cs-primary, #1b65a8); outline: none; }
  &.is-pinned { color: var(--cs-warning, #885910); }
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;

  .collapse-btn {
    font-size: 20px;
    cursor: pointer;
    color: var(--cs-muted);
    transition: color 0.2s;
    min-width: 44px;
    min-height: 44px;
    display: flex;
    align-items: center;
    justify-content: center;

    &:hover {
      color: var(--cs-primary);
    }
  }
}

.header-right {
  display: flex;
  align-items: center;
  gap: 16px;

  .factory-view-status {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 10px;
    border: 1px solid var(--el-color-warning-light-5, #f5dab1);
    border-radius: 8px;
    background: var(--el-color-warning-light-9, #fdf6ec);
    color: var(--el-color-warning-dark-2, #8d5b13);
    font-size: 13px;
    white-space: nowrap;

    strong { color: var(--el-text-color-primary, #1a2332); }
  }

  .header-action {
    font-size: 18px;
    cursor: pointer;
    color: var(--cs-muted);
    padding: 8px;
    border-radius: var(--cs-radius-sm);
    transition: all 0.2s;

    // 修复: flex 布局下 el-icon 的 svg 只继承到 height:1em, width 塌成 ~2px → 图标不可见 (但可点/hover)。
    //   显式锁定 1em×1em 方形, 保证铃铛/刷新/主题图标真实可见。
    :deep(svg) {
      width: 1em;
      height: 1em;
      flex-shrink: 0;
    }

    &:hover {
      background-color: var(--cs-primary-soft);
      color: var(--cs-primary);
    }
  }
}

.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: var(--cs-radius-sm);
  transition: background-color 0.2s;

  &:hover {
    background-color: var(--cs-surface-subtle);
  }

  :deep(.user-avatar) {
    background: var(--cs-primary-soft);
    color: var(--cs-primary);
  }

  .user-detail {
    display: flex;
    flex-direction: column;
    line-height: 1.3;

    .user-name {
      font-size: 14px;
      color: var(--cs-text);
    }

    .user-role {
      font-size: 12px;
      color: var(--cs-muted);
    }
  }
}

@media (max-width: 768px) {
  .app-header {
    height: auto;
    min-height: var(--header-height, 56px);
    gap: 8px;
    padding: 6px 12px;
  }
  .header-right {
    min-width: 0;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 8px 6px;
  }
  .header-right .header-action {
    padding: 5px;
  }
  .header-right :deep(.el-badge__content.is-fixed) {
    // Keep wide unread counts anchored to the bell when it ends a flex row.
    transform: translate(50%, -50%);
  }
  .user-detail {
    display: none !important;
  }
  .factory-view-status span,
  .factory-view-status .factory-view-tag {
    display: none;
  }
}
</style>
