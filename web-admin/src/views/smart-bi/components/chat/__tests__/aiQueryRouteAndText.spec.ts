import { describe, it, expect } from 'vitest';
import { chooseAiQueryRoute } from '../aiQueryRoute';
import { sanitizeFactoryAiText } from '../factoryAiText';

describe('chooseAiQueryRoute (问题 51)', () => {
  it('咨询页 + 已选数据源 → 上传数据问答', () => {
    expect(chooseAiQueryRoute({ tab: 'consult', hasAnyWrite: true, sourceBound: true })).toBe('upload-analysis');
    expect(chooseAiQueryRoute({ tab: 'consult', hasAnyWrite: false, sourceBound: true })).toBe('upload-analysis');
  });
  it('没有数据源 → Java 意图层 (阴性对照)', () => {
    expect(chooseAiQueryRoute({ tab: 'consult', hasAnyWrite: true, sourceBound: false })).toBe('java-intent');
  });
  it('操作页 (有写权限) → Java 意图层, 写操作确认链不变', () => {
    expect(chooseAiQueryRoute({ tab: 'operate', hasAnyWrite: true, sourceBound: true })).toBe('java-intent');
  });
  it('只读账号即使 tab 是 operate 也按咨询处理', () => {
    expect(chooseAiQueryRoute({ tab: 'operate', hasAnyWrite: false, sourceBound: true })).toBe('upload-analysis');
  });
});

describe('sanitizeFactoryAiText (对话标准 V3)', () => {
  it('B042 成品和四个原料批号在回答与再次渲染时都完整保留', () => {
    const answer = [
      '批次 DEMO-20261105-PB-024 用了 4 个原料批次：',
      ...[2, 3, 4, 7].map(n => `• 原料（批次 DEMO-20261105-MB-024-${n}）`),
      '该批次出货 1 笔。',
    ].join('\n');
    const displayed = sanitizeFactoryAiText(answer);
    expect(displayed).toBe(answer.replace('：\n', '\n'));
    expect(sanitizeFactoryAiText(displayed)).toBe(displayed);
  });
  it.each([
    ['ERROR-20261105-SERVER-503', '-20261105--503'],
    ['ERROR-20261105-SERVER-503-01', '-20261105--503-01'],
    ['DEMO-20261105-PB-024-FAILED', '-20261105-PB-024-'],
    ['SERVER-DEMO-20261105-MB-024-2', '--20261105-MB-024-2'],
    ['DEMO-20261105-XX-024', '-20261105-XX-024'],
  ])('日期片段不能让状态码或伪批号 %s 整串免清洗', (code, cleaned) => {
    const prefix = '批次 DEMO-20261105-PB-024，状态：';
    const displayed = sanitizeFactoryAiText(prefix + code);
    expect(displayed).toBe(prefix + cleaned);
    expect(sanitizeFactoryAiText(displayed)).toBe(displayed);
  });
  it.each([
    'PB-PLAN-1788008667414-B141A9D8-8026', 'PB-PLAN-1787560061105-4E56E10E-88197',
    'PB-PLAN-20261223-ABCDEF12-12345', 'PB-PLAN-20261223-ABCDEF12-12345-0',
    'PB-PLAN-20261223-ABCDEF12-12345-999',
    'PB-PLAN-…56643', 'PB-PLAN-...29206', 'CLK-B-20260627-51923', 'CLK-B-1',
    'DEMO-20261105-MB-024-2', 'DEMO-20261105-PB-024', 'QA-SWEEP1210-NO-RECALL-76219',
  ])('保留正式批号 %s，状态码仍需清理', (code) => {
    expect(sanitizeFactoryAiText(`批次 ${code} FAILED`)).toBe(`批次 ${code}`);
  });

  it('保留库存明细中的原料批号，重复渲染后仍可区分批次', () => {
    const lines = [
      'BATCH-NORMAL-005 | 包装袋 | 账面数量 4,800个',
      'BATCH-NORMAL-006 | 包装袋 | 账面数量 3,000个',
      'BATCH-LOW-001 | 调味料 | 账面数量 1kg',
    ].join('\n');
    const displayed = sanitizeFactoryAiText(lines + ' FAILED');
    expect(displayed).toBe(lines);
    expect(sanitizeFactoryAiText(displayed)).toBe(lines);
  });
  it.each([
    ['BATCH-FAILED-503', '--503'],
    ['BATCH-NORMAL-005-ERROR', '--005-'],
    ['ERROR-BATCH-NORMAL-005', '---005'],
    ['BATCH-NORMAL-005-1', '--005-1'],
  ])('不把状态码或非标准值 %s 识别为库存批号', (code, cleaned) => {
    expect(sanitizeFactoryAiText(code)).toBe(cleaned);
  });
  it('不将状态码前后缀当作计划批号', () => {
    expect(sanitizeFactoryAiText('PB-PLAN-ERROR-503')).not.toMatch(/PLAN|ERROR/);
    expect(sanitizeFactoryAiText('PB-PLAN-20261223-ABCDEF12-12345-ERROR')).not.toContain('PLAN');
  });

  it('保留含数字的分段编号，仍移除独立状态码和内部字段', () => {
    expect(sanitizeFactoryAiText('批次 QA-SWEEP1210-NO-RECALL-76219 FAILED TRACE_BATCH'))
      .toBe('批次 QA-SWEEP1210-NO-RECALL-76219');
    expect(sanitizeFactoryAiText('状态 DEMO 已结束')).toBe('状态 已结束');
  });
  it('仅末尾附数字的状态码仍清洗英文，保留数字和同句批号', () => {
    expect(sanitizeFactoryAiText('状态 FAILED-500')).toBe('状态 -500');
    expect(sanitizeFactoryAiText('批次 DEMO-20261105-PB-024 状态 SERVER-ERROR-503'))
      .toBe('批次 DEMO-20261105-PB-024 状态 --503');
  });
  it.each([
    ['503-SERVICE-UNAVAILABLE', '503--'],
    ['503-SERVICE-UNAVAILABLE-01', '503---01'],
    ['HTTP-503-SERVICE-UNAVAILABLE', '-503--'],
    ['500-SERVER-502-ERROR-01', '500--502--01'],
  ])('清洗含纯数字段的状态码 %s，保留批号、数字和标点', (code, cleaned) => {
    const batch = '批次 QA-SWEEP1210-NO-RECALL-76219，状态：';
    const result = sanitizeFactoryAiText(batch + code);
    expect(result).toBe(batch + cleaned);
    expect(sanitizeFactoryAiText(result)).toBe(result);
  });
  it.each([
    ['HTTP503-SERVICE-UNAVAILABLE', 'HTTP503--'],
    ['SERVER-HTTP503-ERROR-01', '-HTTP503--01'],
    ['SERVICE-UNAVAILABLE-503HTTP', '--503HTTP'],
  ])('混合字母数字段不能豁免整个状态码 %s', (code, cleaned) => {
    const result = sanitizeFactoryAiText('状态 ' + code);
    expect(result).toBe('状态 ' + cleaned);
    expect(sanitizeFactoryAiText(result)).toBe(result);
  });
  it('双连字符后的数字不能让前面的英文状态码保留下来', () => {
    expect(sanitizeFactoryAiText('状态 FAILED-ERROR--1')).toBe('状态 ---1');
  });
  it('E21 原文: indicator_code、indicator_codes 不露英文', () => {
    const out = sanitizeFactoryAiText('还需要以下信息：indicator_code、indicator_codes');
    expect(out).toBe('还需要以下信息：指标');
    expect(out).not.toMatch(/[A-Za-z]_[A-Za-z]/);
  });
  it('未知英文标识整段去掉, 标点收拾干净', () => {
    expect(sanitizeFactoryAiText('缺少参数：foo_bar_id，请补充。')).toBe('缺少参数：请补充。');
    expect(sanitizeFactoryAiText('状态 IN_PROGRESS 已更新')).not.toContain('IN_PROGRESS');
  });
  it('中文、数字、金额、普通英文词原样 (阴性对照)', () => {
    const s = '10月华北演示客户买得最多，¥16,927.44，占 34.8%；Top 3 SKU 见图。';
    expect(sanitizeFactoryAiText(s)).toBe(s);
  });
});
