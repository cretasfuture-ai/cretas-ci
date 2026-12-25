<script setup lang="ts">
/**
 * 工作记录与额度（P8，原型 /crew/ledger，R26/R29）。四种结果分开显示：
 * 已交办（等人确认，不扣）/ 已办成（确认执行且回读核实，扣 1）/ 没办成（不办，不扣）/ 结果不明（不扣，要人去核对）。
 * 额度按北京时间真实日期计数（服务端 resolvedDate），⛔ 不按快照日。额度与件数是全厂合计（服务端库内聚合）；明细只显示我有读权限的模块的事。
 */
import { computed, onMounted, ref, watch } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { crewApi, STATUS_TONE, type CrewLedger } from '@/api/digitalCrew';
import { useT } from '@/i18n-pilot/useT';

const { t: tr } = useT();
const auth = useAuthStore();
const data = ref<CrewLedger | null>(null);
// reka-ui 不允许空字符串作选项值，「全部」用哨兵值，发请求时再映射回「不传参数」
const ALL_MEMBERS = '__all__';
const member = ref(ALL_MEMBERS);
const error = ref('');
async function load() {
  if (!auth.factoryId) return;
  error.value = '';
  try { data.value = await crewApi.ledger(auth.factoryId, member.value === ALL_MEMBERS ? undefined : member.value); }
  catch (e) { data.value = null; error.value = e instanceof Error ? e.message : tr('common.crew.loadFailed'); }
}
onMounted(load);
watch([() => auth.factoryId, member], load);
const memberItems = computed(() => [{ label: tr('common.crew.ledger.allMembers'), value: ALL_MEMBERS },
  ...(data.value?.perMember || []).map((m) => ({ label: m.memberName, value: m.memberKey }))]);
const t = (s?: string | null) => (s ? s.replace('T', ' ').slice(0, 16) : '');
</script>

<template>
  <div class="crew-ledger" data-testid="crew-ledger">
    <header class="head">
      <div><h1>{{ tr('common.crew.ledger.title') }}</h1>
        <p class="why">{{ tr('common.crew.ledger.subtitle') }}</p></div>
      <UButton to="/crew" variant="ghost" color="neutral">{{ tr('common.crew.ledger.backHome') }}</UButton>
    </header>
    <UAlert v-if="error" color="error" variant="soft" :title="tr('common.crew.ledger.loadErrorTitle')" :description="tr('common.crew.ledger.loadErrorDesc', { error })">
      <template #actions><UButton color="error" variant="outline" @click="load">{{ tr('common.crew.retry') }}</UButton></template>
    </UAlert>
    <template v-if="data">
      <div class="tiles">
        <div><span>{{ tr('common.crew.ledger.quotaToday', { date: data.today }) }}</span><b data-testid="crew-quota-today">{{ data.quotaToday }}</b></div>
        <div><span>{{ tr('common.crew.ledger.quotaMonth') }}</span><b data-testid="crew-quota-month">{{ data.quotaThisMonth }}</b></div>
        <div><span>{{ tr('common.crew.ledger.quotaTotal') }}</span><b data-testid="crew-quota-total">{{ data.quotaTotal }}</b></div>
        <div><span>{{ tr('common.crew.ledger.done') }}</span><b data-testid="crew-done">{{ data.done }}</b></div>
        <div><span>{{ tr('common.crew.ledger.delegatedNoCharge') }}</span><b data-testid="crew-delegated-count">{{ data.delegated }}</b></div>
      </div>
      <section class="panel">
        <h2>{{ tr('common.crew.ledger.byMember') }}</h2>
        <table class="list"><thead><tr><th>{{ tr('common.crew.ledger.colMember') }}</th><th class="n">{{ tr('common.crew.ledger.colDelegated') }}</th><th class="n">{{ tr('common.crew.ledger.colConfirming') }}</th><th class="n">{{ tr('common.crew.ledger.colDone') }}</th><th class="n">{{ tr('common.crew.ledger.colNotDone') }}</th><th class="n">{{ tr('common.crew.ledger.colUnknown') }}</th><th class="n">{{ tr('common.crew.ledger.colQuota') }}</th></tr></thead>
          <tbody><tr v-for="p in data.perMember" :key="p.memberKey"><td>{{ p.memberName }}</td><td class="n">{{ p.delegated }}</td><td class="n">{{ p.confirming }}</td><td class="n">{{ p.done }}</td><td class="n">{{ p.notDone }}</td><td class="n">{{ p.outcomeUnknown }}</td><td class="n">{{ p.quota }}</td></tr></tbody></table>
      </section>
      <section class="panel">
        <div class="bar"><h2>{{ tr('common.crew.ledger.recordsTitle') }} <small>{{ tr('common.crew.ledger.recordCount', { count: data.records.length }) }}</small></h2>
          <USelect v-model="member" :items="memberItems" :aria-label="tr('common.crew.ledger.filterByMember')" class="sel" /></div>
        <p v-if="!data.records.length" class="muted">{{ tr('common.crew.ledger.emptyRecords') }}</p>
        <table v-else class="list" data-testid="crew-ledger-table"><thead><tr><th>{{ tr('common.crew.ledger.colCreatedAt') }}</th><th>{{ tr('common.crew.ledger.colMember') }}</th><th>{{ tr('common.crew.ledger.colTask') }}</th><th>{{ tr('common.crew.ledger.colOutcome') }}</th><th class="n">{{ tr('common.crew.ledger.colQuota') }}</th><th>{{ tr('common.crew.ledger.colEvidence') }}</th><th>{{ tr('common.crew.ledger.colActors') }}</th></tr></thead>
          <tbody><tr v-for="r in data.records" :key="r.id">
            <td>{{ t(r.createdAt) }}</td><td>{{ r.memberName }}</td><td>{{ r.title }}</td>
            <td><UBadge :label="r.statusLabel" :color="STATUS_TONE[r.status]" variant="soft" /><div v-if="r.resultNote" class="muted">{{ r.resultNote }}</div></td>
            <td class="n">{{ r.quotaCost }}</td><td>{{ r.evidence || (r.status === 'DONE' ? '' : '—') }}<div v-if="r.resolvedDate" class="muted">{{ r.resolvedDate }}</div></td>
            <td>{{ r.createdByName }}<div v-if="r.confirmedByName" class="muted">{{ r.confirmedByName }} {{ t(r.confirmedAt) }}</div></td>
          </tr></tbody></table>
      </section>
    </template>
  </div>
</template>

<style scoped>
.crew-ledger { padding: 16px 0; max-width: 1200px; display: grid; gap: 16px; }
.head { display: flex; justify-content: space-between; gap: 16px; }
h1 { margin: 0; font-size: var(--cs-type-title); color: var(--cs-text); }
h2 { margin: 0 0 8px; font-size: var(--cs-type-section); color: var(--cs-text); }
.why, .muted, small { color: var(--cs-muted); font-size: var(--cs-type-caption); margin: 4px 0 0; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }
.tiles div { border: 1px solid var(--cs-border); border-radius: var(--cs-radius-md, 10px); background: var(--cs-surface); padding: 12px; display: grid; gap: 4px; }
.tiles span { color: var(--cs-muted); font-size: var(--cs-type-caption); }
.tiles b { font-size: 24px; color: var(--cs-text); }
.panel { border: 1px solid var(--cs-border); border-radius: var(--cs-radius-md, 10px); background: var(--cs-surface); padding: 12px 14px; }
.bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.sel { min-width: 180px; }
.list { width: 100%; border-collapse: collapse; font-size: var(--cs-type-body); }
.list th, .list td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--cs-border); vertical-align: top; }
.list th { color: var(--cs-muted); font-weight: 500; }
.n { text-align: right !important; font-variant-numeric: tabular-nums; }
</style>
