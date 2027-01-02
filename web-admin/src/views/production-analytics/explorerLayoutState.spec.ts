import { beforeEach, describe, expect, it } from 'vitest';
import {
  BOTTOM_DEFAULT, BOTTOM_MAX, BOTTOM_MIN, LAYOUT_STORAGE_KEY, RIGHT_DEFAULT, RIGHT_MAX, RIGHT_MIN,
  clampBottomHeight, clampRightWidth, describeViewPatchDiff, loadLayoutPrefs, saveLayoutPrefs,
} from './explorerLayoutState';

describe('explorerLayoutState', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('clamps right width and bottom height within bounds', () => {
    expect(clampRightWidth(100)).toBe(RIGHT_MIN);
    expect(clampRightWidth(999)).toBe(RIGHT_MAX);
    expect(clampRightWidth(480.6)).toBe(481);
    expect(clampRightWidth(Number.NaN)).toBe(RIGHT_DEFAULT);

    expect(clampBottomHeight(80)).toBe(BOTTOM_MIN);
    expect(clampBottomHeight(900)).toBe(BOTTOM_MAX);
    expect(clampBottomHeight(340.4)).toBe(340);
    expect(clampBottomHeight(Number.NaN)).toBe(BOTTOM_DEFAULT);
  });

  it('persists and restores valid prefs and rejects corrupted storage', () => {
    saveLayoutPrefs({ mode: 'canvas', lastOpenMode: 'canvas', rightWidth: 510, bottomHeight: 360 });
    expect(loadLayoutPrefs()).toEqual({ mode: 'canvas', lastOpenMode: 'canvas', rightWidth: 510, bottomHeight: 360 });

    localStorage.setItem(LAYOUT_STORAGE_KEY, '{not-json');
    expect(loadLayoutPrefs()).toEqual({
      mode: 'right', lastOpenMode: 'right', rightWidth: RIGHT_DEFAULT, bottomHeight: BOTTOM_DEFAULT,
    });

    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify({ mode: 'hidden', lastOpenMode: 'bottom', rightWidth: 9999 }));
    expect(loadLayoutPrefs()).toEqual({
      mode: 'hidden', lastOpenMode: 'bottom', rightWidth: RIGHT_MAX, bottomHeight: BOTTOM_DEFAULT,
    });
  });

  it('describes visual option diffs cleanly', () => {
    const pills = describeViewPatchDiff(
      { horizontal: false, showDataLabels: false, showMeanLine: false, enableZoom: false, percentStack: false, targetLine: null },
      { horizontal: true, showDataLabels: true, showMeanLine: false, enableZoom: false, percentStack: true, targetLine: 10000, targetLabel: '目标' },
      { horizontal: '横向', dataLabels: '数值', meanLine: '均值线', zoom: '缩放', percentStack: '100% 占比', targetLine: '目标线', on: '开启', off: '关闭' },
    );
    expect(pills.map(p => p.key)).toEqual([
      'view:horizontal', 'view:showDataLabels', 'view:percentStack', 'view:targetLine',
    ]);
    expect(pills[3].label).toContain('目标');
  });
});
