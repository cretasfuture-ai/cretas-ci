<script setup lang="ts">
/**
 * 数据页统一「问 AI」入口 (B525, 2026-11-28)。
 *
 * 包在数据页外层 (路由层 fixedBiRoute 的本系统分支 / withPageAiChat)：页面用 usePageAiContexts 交出
 * 图表摘要后，右下角出现「问 AI」浮动按钮，点开右侧抽屉里是共享的 AnalysisChatPanel
 * (统一意图入口，版式和反馈规则见 docs/ux/ai-chat-standard.md，面板本身不改)。
 * 抽屉照搬经营分析 (BusinessAnalysisHub) 的做法：不遮罩、默认收起、首次打开才渲染面板。
 * 没有页面登记上下文 (例如经营分析自带抽屉) 时不显示按钮，避免一页两个入口。
 */
import { computed, ref } from 'vue';
import { CompatButton, CompatDrawer } from '@/components/compat';
import { useAuthStore } from '@/store/modules/auth';
import { useT } from '@/i18n-pilot/useT';
import AnalysisChatPanel from './AnalysisChatPanel.vue';
import { providePageAiRegistry } from './pageAiChat';

const { t } = useT();
const auth = useAuthStore();
const factoryId = computed(() => auth.factoryId || '');
const active = providePageAiRegistry();

const open = ref(false);
const everOpened = ref(false);
const showEntry = computed(() => Boolean(factoryId.value && active.value));
const ownsAsk = computed(() => Boolean(active.value?.onAsk));
function toggle() {
  // 页面自带对话 (黑湖固定看板) 时，统一按钮只负责唤起它自己的问数抽屉，带着当前页的数据源和筛选
  if (active.value?.onAsk) { active.value.onAsk(); return; }
  open.value = !open.value;
  if (open.value) everOpened.value = true;
}
</script>

<template>
  <div class="page-ai-host">
    <slot />
    <CompatButton
      v-if="showEntry"
      class="page-ai-fab"
      type="primary"
      round
      icon="i-lucide-message-circle"
      :aria-expanded="open"
      data-testid="page-ai-toggle"
      @click="toggle"
    >
      {{ t('common.pageAiChat.open') }}
    </CompatButton>
    <CompatDrawer
      v-if="showEntry && everOpened && !ownsAsk"
      v-model="open"
      direction="rtl"
      size="min(440px, 100vw)"
      :with-header="false"
      :modal="false"
      modal-penetrable
      :lock-scroll="false"
      resizable
      class="page-ai-drawer"
      data-testid="page-ai-drawer"
    >
      <div class="page-ai-drawer-inner">
        <CompatButton
          class="page-ai-close"
          icon="i-lucide-x"
          link
          :aria-label="t('common.pageAiChat.close')"
          data-testid="page-ai-close"
          @click="open = false"
        />
        <!-- 切到另一个页签 = 换了一页数据，重开对话，不让旧页的追问带到新页 -->
        <AnalysisChatPanel
          :key="active?.pageTitle"
          :factory-id="factoryId"
          :contexts="active?.contexts ?? []"
          :page-title="active?.pageTitle ?? ''"
        />
      </div>
    </CompatDrawer>
  </div>
</template>

<style scoped>
/* Keep the floating AI pill in the footer reserve band instead of overlapping chart/table rows */
.page-ai-fab {
  position: fixed;
  right: 24px;
  bottom: max(20px, env(safe-area-inset-bottom));
  z-index: 1990;
  box-shadow: var(--el-box-shadow-light);
}
</style>

<style>
/*
 * Keep :has(...) layout coordination unscoped: @vue/compiler-sfc strips the
 * trailing scoped class from `:global(.app-layout:has(...)) .page-ai-fab`,
 * which previously caused the rule to target `.app-layout` instead of the FAB (B138).
 */
@media (min-width: 769px) {
  .app-layout:has(.inline-cs) .page-ai-fab {
    right: 88px;
    bottom: max(20px, env(safe-area-inset-bottom));
  }
  .app-layout:has(.config-assistant-launch) .page-ai-fab {
    right: max(168px, calc(var(--config-assistant-launch-width, 0px) + 36px));
    bottom: max(20px, env(safe-area-inset-bottom));
  }
  .app-layout:has(.config-assistant-launch + .inline-cs) .page-ai-fab {
    right: max(168px, calc(var(--config-assistant-launch-width, 0px) + 36px));
    bottom: max(84px, calc(64px + env(safe-area-inset-bottom)));
  }
}
/* FactoryChartExplorer embeds its own right-hand AI copilot rail (.fce-studio);
 * suppress the global floating Ask AI pill while the studio is mounted so there are
 * never two overlapping AI entry points on the same screen. */
.page-ai-host:has(.fce-studio) > .page-ai-fab {
  display: none;
}
/* 抽屉挂在 body 上, scoped 样式够不着; 面板自己有边框和标题, 抽屉只给高度 */
.page-ai-drawer-inner {
  position: relative;
  display: flex;
  height: 100%;
  min-height: 0;
}
.page-ai-drawer .acp-panel {
  flex: 1;
  border: none;
  border-radius: 0;
}
.page-ai-drawer .acp-header {
  padding-right: 52px;
}
.page-ai-drawer .page-ai-close {
  position: absolute;
  top: 12px;
  right: 14px;
  z-index: 1;
  font-size: 18px;
}
</style>
