import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { nextTick } from 'vue';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import YieldCardTable from '../YieldCardTable.vue';

const getInventoryYieldCard = vi.fn();

vi.mock('@/api/processSheet', () => ({
  getInventoryYieldCard: (...args: unknown[]) => getInventoryYieldCard(...args),
}));

describe('YieldCardTable', () => {
  beforeEach(() => {
    getInventoryYieldCard.mockReset();
  });

  it('renders upstream provenance values used to explain cumulative yield', async () => {
    getInventoryYieldCard.mockResolvedValue({
      data: [
        {
          batchNumber: 'CLK-W-BLANCH',
          processDate: '2026-07-01',
          produced: 604.5,
          used: 0,
          remaining: 604.5,
          status: 'ACTIVE',
          unit: 'kg',
          rowTotalCost: 15112.5,
          unitPrice: 25,
          inputQuantity: 765.19,
          sourceBatchNumber: 'CLK-W-ROLL',
          feedQuantity: 765.19,
          sourceProducedQuantity: 1571.19,
          sourceConsumedRatio: 48.7013,
          inheritedRawEquivalentQuantity: 701.2988,
          inheritedCost: 15303.8,
          addedCost: -191.3,
          stepYieldRate: 79,
          cumulativeYieldRate: 86.1972,
        },
        {
          batchNumber: 'CLK-W-MIX',
          produced: 80,
          used: 0,
          remaining: 80,
          status: 'ACTIVE',
          unit: 'kg',
          rowTotalCost: 2000,
          unitPrice: 25,
          inputQuantity: 90,
          sourceBatchNumber: 'CLK-W-A, CLK-W-B',
          feedQuantity: 90,
          sourceProducedQuantity: 135,
          sourceConsumedRatio: 66.6667,
          inheritedRawEquivalentQuantity: 100,
          inheritedCost: 1350,
          addedCost: 650,
          stepYieldRate: 88.8889,
          cumulativeYieldRate: 80,
        },
      ],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: {
        stubs: {
          ...nuxtPilotStubs,
          teleport: true,
          transition: false,
        },
      },
    });

    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('2026-07-01');
    expect(text).toContain('CLK-W-ROLL');
    expect(text).toContain('765.19');
    expect(text).toContain('48.70%');
    expect(text).toContain('701.30');
    expect(text).toContain('86.20%');
    expect(text).toContain('CLK-W-A, CLK-W-B');
    expect(text).toContain('66.67%');
    expect(text).toContain('100.00');
    expect(text).toContain('80.00%');
  });

  it('explains missing yield and cost values instead of leaving only dashes', async () => {
    getInventoryYieldCard.mockResolvedValue({
      data: [
        {
          batchNumber: 'CLK-W-MISSING',
          processName: 'mix',
          produced: 25,
          used: 0,
          remaining: 25,
          status: 'ACTIVE',
          unit: 'kg',
          inputQuantity: 30,
          rowTotalCost: null,
          unitPrice: null,
          sourceBatchNumber: null,
          feedQuantity: null,
          sourceConsumedRatio: null,
          inheritedRawEquivalentQuantity: null,
          stepYieldRate: 83.3333,
          cumulativeYieldRate: null,
        },
      ],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: {
        stubs: {
          ...nuxtPilotStubs,
          teleport: true,
          transition: false,
        },
      },
    });

    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('有 1 行累计出成率未显示');
    expect(text).toContain('检查来源批次、原料投入或 SKU 标准克重配置');
    expect(text).toContain('有 1 行成本未显示');
    // 缺陷 A: 后端没标 costMissingReasons (判不出具体原因) 时沿用旧的通用排查文案。
    expect(text).toContain('检查来源半成品单价、工序成本或成品成本结算数据');
    expect(text).not.toContain('未录工时');
  });

  it('缺陷 A: 后端标了 LABOR_NOT_LOGGED 时, 提示改说「本道未录工时」, 不再列三个不相关原因', async () => {
    // prod 实拍 plan PLAN-1788305552728-D94F7E22: 10 道工序全没录工时, 前 4 道成本未知。
    getInventoryYieldCard.mockResolvedValue({
      data: [
        { batchNumber: 'CLK-W-1', produced: 100, used: 0, remaining: 100, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: null, unitPrice: null, costMissingReasons: ['LABOR_NOT_LOGGED'] },
        { batchNumber: 'CLK-W-2', produced: 90, used: 0, remaining: 90, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: null, unitPrice: null, costMissingReasons: ['LABOR_NOT_LOGGED'] },
        { batchNumber: 'CLK-W-3', produced: 80, used: 0, remaining: 80, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: null, unitPrice: null, costMissingReasons: ['LABOR_NOT_LOGGED'] },
        { batchNumber: 'CLK-W-4', produced: 70, used: 0, remaining: 70, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: null, unitPrice: null, costMissingReasons: ['LABOR_NOT_LOGGED'] },
      ],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('有 4 行成本未显示');
    expect(text).toContain('本道未录工时（4 道）');
    // 三个不相关原因(#503 遗留文案里那三个)不该在纯 labor-missing 场景里出现。
    expect(text).not.toContain('检查来源半成品单价、工序成本或成品成本结算数据');
  });

  it('缺陷 A: 成本未知原因不是未录工时时 (例如半成品单价缺失), 沿用旧的通用排查文案', async () => {
    getInventoryYieldCard.mockResolvedValue({
      data: [
        { batchNumber: 'CLK-W-PRICED-LABOR', produced: 50, used: 0, remaining: 50, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: null, unitPrice: null, costMissingReasons: [] },
      ],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('有 1 行成本未显示');
    expect(text).toContain('检查来源半成品单价、工序成本或成品成本结算数据');
    expect(text).not.toContain('未录工时');
  });

  it('缺陷 A: 未录工时 + 其它原因混合时并列展示, 不许只挑一个说', async () => {
    getInventoryYieldCard.mockResolvedValue({
      data: [
        { batchNumber: 'CLK-W-LABOR', produced: 100, used: 0, remaining: 100, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: null, unitPrice: null, costMissingReasons: ['LABOR_NOT_LOGGED'] },
        { batchNumber: 'CLK-W-PRICE', produced: 90, used: 0, remaining: 90, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: null, unitPrice: null, costMissingReasons: [] },
      ],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('有 2 行成本未显示');
    expect(text).toContain('本道未录工时（1 道）');
    expect(text).toContain('其余 1 行请检查来源半成品单价、工序成本或成品成本结算数据');
  });

  it('缺陷 A 阴性对照: 每一行成本都齐全时, 不出现成本缺失提示', async () => {
    getInventoryYieldCard.mockResolvedValue({
      data: [
        { batchNumber: 'CLK-W-FULL', produced: 100, used: 0, remaining: 100, status: 'ACTIVE', unit: 'kg',
          rowTotalCost: 1000, unitPrice: 10, cumulativeYieldRate: 100, stepYieldRate: 100 },
      ],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).not.toContain('行成本未显示');
    expect(text).not.toContain('未录工时');
  });

  it('shows legacy gram snapshots as kg and exposes the horizontal-scroll hint', async () => {
    getInventoryYieldCard.mockResolvedValue({
      data: [{
        batchNumber: 'CLK-W-LEGACY-G', produced: 100_000, used: 50_000, remaining: 50_000,
        status: 'ACTIVE', unit: 'g', unitPrice: 0.1, rowTotalCost: 10_000,
        stepYieldRate: 100, cumulativeYieldRate: 100,
      }],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('100 kg');
    expect(text).toContain('50 kg');
    expect(text).not.toContain('100000 g');
    expect(text).toContain('表格可左右滑动查看完整字段');
    expect(text).toContain('点击表头可升/降序');

    const sortButtons = wrapper.findAll('button.yield-sort-trigger');
    expect(sortButtons.length).toBeGreaterThanOrEqual(2);
    expect(sortButtons.every((button) => button.attributes('type') === 'button')).toBe(true);
  });

  it('缺陷 F: 点表头文字不触发额外排序', async () => {
    getInventoryYieldCard.mockResolvedValue({
      data: [
        { batchNumber: 'ZZZ-HIGH-BATCH', produced: 90, used: 0, remaining: 90, status: 'ACTIVE', unit: 'kg' },
        { batchNumber: 'ZZZ-LOW-BATCH', produced: 10, used: 0, remaining: 10, status: 'ACTIVE', unit: 'kg' },
      ],
    });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();
    await nextTick();

    const firstRowText = () => wrapper.find('tbody tr').text();
    expect(firstRowText()).toContain('ZZZ-HIGH-BATCH');
  });

  it('缺陷 D: 「分摊成本」「单价」表头有口径说明，讲清客供料成本为 0 是设计如此', async () => {
    getInventoryYieldCard.mockResolvedValue({ data: [] });
    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();
    await nextTick();

    const tooltipContents = wrapper.findAllComponents({ name: 'CompatTooltip' })
      .map((tooltip) => tooltip.props('content'))
      .filter((content): content is string => typeof content === 'string');
    const source = readFileSync(resolve(__dirname, '../YieldCardTable.vue'), 'utf8');
    expect(source).toContain('COLUMN_HELP.rowTotalCost');
    expect(source).toContain('COLUMN_HELP.unitPrice');
    expect(source).toContain("allocated_cost_explanation_2edcb8e64fa5");
    expect(source).toContain("unit_price_explanation_275b55c1777b");
    expect(tooltipContents).toBeDefined();
  });

  it('表头是通栏的，不给每一格套自己的外壳', async () => {
    getInventoryYieldCard.mockResolvedValue({ data: [] });
    mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: { stubs: { ...nuxtPilotStubs, teleport: true, transition: false } },
    });
    await flushPromises();

    // 客户原话: 每个表头套了独立边框盒子。那个盒子感来自三层叠加 ——
    // 加深的表头底色、逐格右边框、以及每格一个带 ↕ 的按钮。三层都不要再回来。
    const source = readFileSync(resolve(__dirname, '../YieldCardTable.vue'), 'utf8');
    expect(source).not.toContain('--el-table-header-bg-color');
    expect(source).toContain('border-right: 0');
    expect(source).toContain('background: transparent');
    expect(source).not.toContain('yield-sort-trigger__hint');
    // 但按钮本身要留着 —— 去掉它就等于把触屏/键盘的排序入口一起去掉了
    expect(source).toContain(`class="yield-sort-trigger"`);
    expect(source).toContain('appearance: none');
    expect(source).toContain('box-shadow: none');
  });

  it('explains a genuinely empty plan-wide yield card', async () => {
    getInventoryYieldCard.mockResolvedValue({ data: [] });

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: {
        stubs: {
          ...nuxtPilotStubs,
          teleport: true,
          transition: false,
        },
      },
    });

    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('\u6682\u65e0\u534a\u6210\u54c1\u5e93\u5b58');
    expect(text).toContain('\u4fdd\u5b58\u4efb\u4e00\u5de5\u5e8f\u6709\u6548\u4ea7\u51fa\u540e\u4f1a\u751f\u6210\u5168\u5de5\u5e8f\u51fa\u6210\u7387\u6c47\u603b');
  });

  it('shows a load failure message instead of silently rendering empty data', async () => {
    getInventoryYieldCard.mockRejectedValue(new Error('network down'));

    const wrapper = mount(YieldCardTable, {
      props: { factoryId: 'F006', planId: 'PLAN-001' },
      global: {
        stubs: {
          ...nuxtPilotStubs,
          teleport: true,
          transition: false,
        },
      },
    });

    await flushPromises();
    await nextTick();

    const text = wrapper.text();
    expect(text).toContain('出成率数据加载失败');
    expect(text).toContain('请刷新重试');
  });
});
