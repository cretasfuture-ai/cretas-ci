/**
 * B504-MENU-R3: 「数据与分析」侧栏列出的入口集合 == 路由守卫放行的入口集合。
 *
 * 缺陷（2026-12-11 线上 F006 财务账号）：财务主管专用菜单 financeManagerMenu 里 5 个 SmartBI 叶子
 * 仍带早先「暂时隐藏」的 hideForFactoryTypes: ['FACTORY']，于是工厂租户的财务侧栏只剩总览 / 生产与成本，
 * 而守卫（路径白名单 + module analytics）放行 /smart-bi/analysis-hub，手输 URL 进得去。
 *
 * 菜单侧：真实菜单配置 + 与 AppSidebar.canSeeMenuItem 同样的三项判据（module 权限 / roles / 业态隐藏）
 * 再经真实 projectSmartBiMenu。守卫侧：真实路由表的 meta + redirect，真实 setupRouterGuards。
 * 权限用真实 PERMISSION_MATRIX，不手抄角色表。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { createRouter, createMemoryHistory, type RouteRecordRaw } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';

const authState = {
  isAuthenticated: true,
  currentRole: 'viewer',
  factoryId: 'F_REAL',
  factoryType: 'FACTORY' as string | undefined,
  user: { id: 1 } as { id: number } | undefined,
  clearAuth: vi.fn(),
};
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => authState }));

const permState = {
  canAccess: vi.fn((_m: string) => false),
  setRole: vi.fn(),
  loadFromDb: vi.fn(async () => undefined),
};
vi.mock('@/store/modules/permission', async (importOriginal) => ({
  ...await importOriginal<typeof import('@/store/modules/permission')>(),
  usePermissionStore: () => permState,
}));

import { pageModule, setupRouterGuards } from '../guards';
import { smartBiDataMenuPaths, smartBiPaths } from '../smartBiNavigation';
import { PERMISSION_MATRIX } from '@/store/modules/permission';
import {
  factoryMenuForType, financeManagerMenu, projectSmartBiMenu, type MenuItem,
} from '@/components/layout/menuConfig';
import realRouter from '../index';

const Blank = { render: () => null };
const CANDIDATES: string[] = [
  smartBiPaths.overview, smartBiPaths.production, smartBiPaths.inventory,
  smartBiPaths.business, smartBiPaths.ask,
  // /external-software is gated by a separate platform authorization (feature-config), not by role/module.
  ...smartBiDataMenuPaths.filter((path) => path !== '/external-software'),
];

function guardedRouter() {
  const routes: RouteRecordRaw[] = realRouter.getRoutes().map((r) => (
    r.redirect
      ? { path: r.path, redirect: r.redirect, meta: r.meta }
      : { path: r.path, component: Blank, meta: r.meta }
  ) as RouteRecordRaw);
  routes.push(
    { path: '/403', component: Blank, meta: { requiresAuth: false } },
    { path: '/login', component: Blank, meta: { requiresAuth: false } },
  );
  const router = createRouter({ history: createMemoryHistory(), routes });
  setupRouterGuards(router);
  return router;
}

function setIdentity(role: string, factoryType: string) {
  authState.currentRole = role;
  authState.factoryType = factoryType;
  permState.canAccess.mockImplementation((module: string) => {
    const level = (PERMISSION_MATRIX[role] as unknown as Record<string, string>)[module];
    return level === 'r' || level === 'rw';
  });
}

function sidebarVisible(source: readonly MenuItem[], role: string, factoryType: string): MenuItem[] {
  const own = (item: MenuItem) => {
    const effectiveModule = pageModule(role, item.path, { module: item.module }) || item.module;
    return !item.hideForFactoryTypes?.includes(factoryType)
      && (!item.roles?.length || item.roles.includes(role))
      && permState.canAccess(effectiveModule);
  };
  const walk = (items: readonly MenuItem[]): MenuItem[] => items.flatMap((item) => {
    if (!item.container) {
      const effectiveLeafModule = pageModule(role, item.path, { module: item.module });
      const override = effectiveLeafModule !== undefined && effectiveLeafModule !== item.module;
      const ancestorsOk = (item.guardAncestors ?? []).every((ancestor) => own(
        override && ancestor.module === item.module ? { ...ancestor, module: effectiveLeafModule } : ancestor,
      ));
      if (!(own(item) && ancestorsOk)) return [];
    }
    if (!item.children?.length) return [item];
    const children = walk(item.children);
    return children.length ? [{ ...item, children }] : [];
  });
  return walk(source);
}

function menuEntries(role: string, factoryType: string): string[] {
  const source = role === 'finance_manager' ? financeManagerMenu : factoryMenuForType(factoryType);
  const projected = projectSmartBiMenu(sidebarVisible(source, role, factoryType), false, true);
  const group = projected.find((item) => item.path === '#group/analytics' || item.path === '/smart-bi');
  return (group?.children ?? [])
    .flatMap((item) => (item.path === smartBiPaths.data ? item.children ?? [] : [item]))
    .map((item) => item.path)
    .filter((path) => CANDIDATES.includes(path));
}

async function reachableEntries(): Promise<string[]> {
  const reachable: string[] = [];
  for (const path of CANDIDATES) {
    const router = guardedRouter();
    await router.push('/login');
    await router.push(path);
    if (router.currentRoute.value.path !== '/403') reachable.push(path);
  }
  return reachable;
}

describe('SmartBI sidebar entries equal guard-reachable entries', () => {
  beforeEach(() => { setActivePinia(createPinia()); authState.isAuthenticated = true; });

  it.each([
    ['finance_manager', 'F006 finance account (financeManagerMenu)'],
    ['factory_super_admin', 'LIUSHANMEN factory admin (grouped menu)'],
  ])('%s: menu set == reachable set, and is not empty (%s)', async (role) => {
    setIdentity(role, 'FACTORY');
    const menu = menuEntries(role, 'FACTORY');
    const reachable = await reachableEntries();
    expect(menu.length).toBeGreaterThan(0);
    expect([...menu].sort()).toEqual([...reachable].sort());
    // the case that was missing on the finance account
    expect(menu).toContain(smartBiPaths.business);
  });

  it('negative control warehouse_worker (no analytics module): menu == reachable, no business analysis / AI ask', async () => {
    setIdentity('warehouse_worker', 'FACTORY');
    const menu = menuEntries('warehouse_worker', 'FACTORY');
    expect([...menu].sort()).toEqual([...await reachableEntries()].sort());
    expect(menu).not.toContain(smartBiPaths.business);
    expect(menu).not.toContain(smartBiPaths.ask);
  });

  it('warehouse_manager (B780/B621/B743): reaches /sales/finished-goods and /smart-bi/analysis even without sales/analytics module', async () => {
    authState.currentRole = 'warehouse_manager';
    authState.factoryType = 'FACTORY';
    permState.canAccess.mockImplementation((module: string) => module === 'warehouse' || module === 'dashboard');

    const router = guardedRouter();
    await router.push('/login');
    await router.push('/sales/finished-goods');
    expect(router.currentRoute.value.path).toBe('/sales/finished-goods');

    await router.push('/sales/finished-goods/FG-001');
    expect(router.currentRoute.value.path).toBe('/sales/finished-goods/FG-001');

    await router.push('/smart-bi/analysis');
    expect(router.currentRoute.value.path).toBe('/smart-bi/analysis');

    const menu = menuEntries('warehouse_manager', 'FACTORY');
    expect(menu).toContain(smartBiPaths.ask);
    expect(await reachableEntries()).toContain(smartBiPaths.ask);
  });

  it.each([
    ['production_manager', 'production'],
    ['sales_manager', 'sales'],
    ['quality_manager', 'quality'],
  ])('%s (B275/B863/B202/B664/B792): reaches /smart-bi/analysis?tab=query via own module %s without analytics', async (role, ownModule) => {
    authState.currentRole = role;
    authState.factoryType = 'FACTORY';
    permState.canAccess.mockImplementation((module: string) => module === ownModule || module === 'dashboard');

    const router = guardedRouter();
    await router.push('/login');
    await router.push('/smart-bi/analysis?tab=query');
    expect(router.currentRoute.value.path).toBe('/smart-bi/analysis');
    expect(router.currentRoute.value.query.tab).toBe('query');

    // Without ?tab=query, stays blocked when analytics module is absent
    await router.push('/smart-bi/analysis');
    expect(router.currentRoute.value.path).toBe('/403');
  });

  it('negative control warehouse_worker: stays blocked on /sales/finished-goods and /smart-bi/analysis?tab=query', async () => {
    authState.currentRole = 'warehouse_worker';
    authState.factoryType = 'FACTORY';
    permState.canAccess.mockImplementation((module: string) => module === 'warehouse' || module === 'dashboard');

    const router = guardedRouter();
    await router.push('/login');
    await router.push('/sales/finished-goods');
    expect(router.currentRoute.value.path).toBe('/403');

    await router.push('/smart-bi/analysis?tab=query');
    expect(router.currentRoute.value.path).toBe('/403');
  });
});
