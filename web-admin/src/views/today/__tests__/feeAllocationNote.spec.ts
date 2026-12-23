import { expect, it } from 'vitest';
import zh from '@/locales/zh-CN/trade.json';
import en from '@/locales/en-US/trade.json';
import itIT from '@/locales/it-IT/trade.json';

it.each([
  [zh['trade.note'], '半分时舍去', '最重批次分得剩余金额', '余数从大到小'],
  [en['trade.note'], 'half cents round down', 'heaviest batch receives the balance', 'largest remainders'],
  [itIT['trade.note'], 'mezzo centesimo per difetto', 'lotto più pesante riceve il saldo', 'resti maggiori'],
])('describes half-down rounding and the residual recipient in %s', (note, tie, recipient, oldRule) => {
  expect(note).toContain(tie);
  expect(note).toContain(recipient);
  expect(note).not.toContain(oldRule);
});
