// From web-admin: node src/views/production/plans/__tests__/planListWidth.e2e.mjs
import { chromium, expect } from '@playwright/test';
import { createServer } from 'vite';

const plans = [1, 2, 3].map(id => ({
  id, planNumber: 'PP-20261221-000' + id, status: 'IN_PROGRESS',
  productTypeName: '原味低温熟制手撕鸡胸肉（独立小包装）500g×12袋',
  batchDate: '2026-12-21', plannedDate: '2026-12-23',
  plannedQuantity: 1250, actualQuantity: 880, skipProcessReporting: false,
}));
const server = await createServer({ server: { host: '127.0.0.1', port: 18192, strictPort: true }, logLevel: 'error' });
let browser;
try {
  await server.listen();
  const origin = server.resolvedUrls.local[0].replace(/\/$/, '');
  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  await page.addInitScript(() => localStorage.setItem('cretas_user', JSON.stringify({
    id: 'layout-test', username: 'layout-test', userType: 'factory', isActive: true,
    factoryUser: { factoryId: 'F006', role: 'factory_super_admin', factoryType: 'FACTORY', businessDomain: 'FACTORY', permissions: [] },
  })));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    let data = [];
    if (url.pathname.endsWith('/production-plans')) data = { content: plans, totalElements: plans.length };
    if (url.pathname.endsWith('/permissions/current')) data = { dashboard: 'r', production: 'rw' };
    if (url.pathname.includes('workflow-stats/production')) data = { module: 'production', nodes: [] };
    return route.fulfill({ json: { success: true, code: 200, data } });
  });
  await page.goto(origin + '/production/plans', { waitUntil: 'domcontentloaded', timeout: 90000 });
  const table = page.locator('.business-list-table').filter({ has: page.locator('.plan-product-cell') });
  await table.waitFor({ timeout: 90000 });
  for (const width of [1920, 1450, 1040, 760, 390]) {
    await page.setViewportSize({ width, height: 850 });
    await expect.poll(() => table.evaluate(el => {
      const row = el.querySelector('tbody tr');
      const product = row.querySelector('.plan-product-cell').closest('td');
      const next = row.querySelector('.next-step-cell').closest('td');
      const actions = row.querySelector('.business-list-table__actions');
      return product.clientWidth >= 240 && next.clientWidth >= 220 &&
        Array.from(row.cells).every(cell => cell.scrollWidth <= cell.clientWidth + 1) &&
        (el.clientWidth > 1150 || getComputedStyle(actions).position !== 'sticky');
    }), { message: 'Readable plan columns at ' + width }).toBe(true);
    await table.evaluate(el => { el.scrollLeft = el.scrollWidth; });
    await expect(table.locator('tbody .business-list-table__actions').first()).toBeInViewport();
    await table.evaluate(el => { el.scrollLeft = 0; });
  }
  await table.locator('.plan-number-link').first().click();
  await expect(page.locator('.plan-detail')).toContainText(plans[0].planNumber);
  console.log('PASS plan columns, scrolling and details at five widths');
} finally {
  await browser?.close();
  await server.close();
}
