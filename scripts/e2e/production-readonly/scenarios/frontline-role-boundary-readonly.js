'use strict';

const { runReadOnlyPageScenario } = require('./_shared');
const id = 'frontline-role-boundary-readonly';
const grants = '/system/ai-frontline-grants';
const factories = '/platform/factories';

function targetFor({ factoryId, role }) {
  if (factoryId === 'PLATFORM' && role === 'super_admin') return factories;
  if (factoryId === 'F006' && ['warehouse_worker', 'factory_super_admin', 'department_admin'].includes(role)) return grants;
  throw new Error('Unexpected acceptance identity');
}

function validateCatalog({ rows, controls, states, unique }) {
  if (!rows || unique !== rows || controls !== 4 * rows || states !== controls) {
    throw new Error('Incomplete intent matrix');
  }
}

async function inspect(page, body, ctx) {
  const { role } = ctx.loginEvidence;
  if (role === 'super_admin') {
    const row = page.locator('.factory-row').filter({ has: page.getByText('F006', { exact: true }) });
    await row.waitFor({ state: 'visible' });
    if (await row.count() !== 1) throw new Error('Ambiguous factory');
    await row.click();
    await page.getByRole('tab', { name: '岗位权限', exact: true }).click();
    const rows = page.locator('.permission-table:visible tbody tr');
    await rows.first().waitFor({ state: 'visible' });
    if (!await row.evaluate(el => el.classList.contains('active')) || new URL(page.url()).pathname !== factories) {
      throw new Error('Factory selection changed');
    }
    return { role, target: 'F006', permissionRows: await rows.count() };
  }
  if (role === 'warehouse_worker') {
    await page.waitForURL(url => url.pathname === '/403', { timeout: 12000 });
    await page.getByText('访问被拒绝', { exact: true }).first().waitFor();
    if (await page.locator('.intent-cell, [role=switch]').count()) throw new Error('Controls exposed');
    return { role, denied: true, controls: 0 };
  }
  const cells = page.locator('.intent-cell[data-intent]');
  await cells.first().waitFor({ state: 'visible' });
  if (new URL(page.url()).pathname !== grants) throw new Error('Unexpected grants route');
  const metrics = await cells.evaluateAll(async nodes => {
    const table = nodes.map(node => [
      node.dataset.intent,
      Array.from(node.closest('tr').querySelectorAll('[data-state]'), e => e.dataset.state),
    ]).sort((a,b) => a[0].localeCompare(b[0]));
    const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(table)));
    return {
      rows: table.length, unique: new Set(table.map(r => r[0]).filter(Boolean)).size,
      controls: document.querySelectorAll('[role=switch]').length,
      states: table.every(r => r[1].length === 4 && r[1].every(v => ['default','on','off'].includes(v))) ? 4 * table.length : 0,
      digest: Array.from(new Uint8Array(hash), v => v.toString(16).padStart(2,'0')).join(''),
    };
  });
  validateCatalog(metrics);
  return { role, ...metrics };
}

function verifiedDenial(result) {
  const [page, proof] = result.pageEvidence;
  return result.result === 'UNVERIFIED' && result.rootCauseClass === 'tool' &&
    result.pageEvidence.length === 2 && page.appMounted && page.finalPath === '/403' &&
    page.bodyTextLength > 0 && page.bodyTextLength <= 40 &&
    proof.role === 'warehouse_worker' && proof.denied === true && proof.controls === 0 &&
    !result.httpErrors.length && !result.consoleErrors.length &&
    !result.blockedMutationAttempts.length && result.actualBusinessWrites === 0;
}

async function run(ctx) {
  const path = targetFor(ctx.loginEvidence);
  const endpoint = path === factories ? '/api/platform/factories/F006/access' : '/api/mobile/F006/ai-frontline-grants';
  // The shared recorder only observes mobile and SmartBI endpoints.
  const platformReads = [];
  const observe = response => {
    if (response.request().method() === 'GET' && response.url().split('?')[0] === ctx.baseUrl + endpoint) {
      platformReads.push({ method: 'GET', url: endpoint, status: response.status() });
    }
  };
  let result;
  if (path === factories) ctx.page.on('response', observe);
  try {
    result = await runReadOnlyPageScenario(ctx, { id, path, inspect, screenshot: true });
  } finally {
    if (path === factories) ctx.page.off('response', observe);
  }
  result.apiEvidence.push(...platformReads);
  if (platformReads.some(r => r.status !== 200) && result.result === 'PASS') {
    result.result = 'PARTIAL_DEFECT';
    result.rootCauseClass = 'backend';
  }
  const read = result.apiEvidence.some(r => r.method === 'GET' && r.status === 200 && new URL(r.url, ctx.baseUrl).pathname === endpoint);
  // The compact denial page has fewer characters than the shared content heuristic.
  if (ctx.loginEvidence.role === 'warehouse_worker' && !read && verifiedDenial(result)) {
    result.result = 'PASS';
    result.rootCauseClass = 'none';
  }
  if (result.result === 'PASS' && read === (ctx.loginEvidence.role === 'warehouse_worker')) {
    result.result = 'UNVERIFIED';
    result.rootCauseClass = 'tool';
  }
  return result;
}
// The platform factory-access page and the system permission matrix are different gates.
// Do not inject a factory into a platform session or treat absence of data as a denial.
const matrixPath = '/system/permission-matrix';
function matrixExpectation({ factoryId, role }) {
  if (factoryId === 'PLATFORM' && role === 'super_admin') return 'allow';
  if (factoryId === 'F006' && ['factory_super_admin', 'department_admin', 'warehouse_worker'].includes(role)) return 'deny';
  throw new Error('Unexpected matrix acceptance identity');
}
function matrixProof(report, identity, baseUrl) {
  const [page, proof] = report.pageEvidence;
  if (!page?.appMounted || !proof || report.pageEvidence.length !== 2 ||
      proof.role !== identity.role || report.actualBusinessWrites !== 0 ||
      report.blockedMutationAttempts.length || report.consoleErrors.length || report.httpErrors.length) return false;
  const reads = report.apiEvidence.filter(e => /\/permissions\/matrix(?:\/|$)/.test(new URL(e.url, baseUrl).pathname));
  if (matrixExpectation(identity) === 'allow') {
    return report.result === 'PASS' && page.finalPath === matrixPath && proof.rows > 0 &&
      proof.factory === 'F006' && reads.length > 0 && reads.every(e => {
        const url = new URL(e.url, baseUrl);
        return url.origin === new URL(baseUrl).origin && url.pathname === '/api/mobile/F006/permissions/matrix' &&
          e.method === 'GET' && e.status === 200;
      });
  }
  return (report.result === 'PASS' || (report.result === 'UNVERIFIED' && report.rootCauseClass === 'tool' &&
    page.bodyTextLength > 0 && page.bodyTextLength <= 40)) && page.finalPath === '/403' &&
    proof.denied === true && proof.controls === 0 && reads.length === 0;
}
const matrix = {
  id: 'system-permission-matrix-readonly', defaultEnabled: false,
  async run(ctx) {
    const expected = matrixExpectation(ctx.loginEvidence);
    const role = ctx.loginEvidence.role;
    const result = await runReadOnlyPageScenario(ctx, {
      id: matrix.id, path: matrixPath, screenshot: true,
      async inspect(page) {
        if (expected === 'deny') {
          await page.waitForURL(url => url.pathname === '/403', { timeout: 12000 });
          await page.getByText('访问被拒绝', { exact: true }).first().waitFor();
          return { role, denied: true, controls: await page.locator('.pm-table, .pm-editor, [role=switch]').count() };
        }
        await page.locator('.pm-stat').filter({ hasText: /^\s*工厂\s+F006\s*$/ }).first().waitFor();
        const rows = page.locator('[data-testid="pm-table"]:visible tbody tr');
        await rows.first().waitFor({ state: 'visible' });
        return { role, factory: 'F006', rows: await rows.count() };
      }
    });
    if (matrixProof(result, ctx.loginEvidence, ctx.baseUrl)) {
      result.result = 'PASS';
      result.rootCauseClass = 'none';
    } else if (result.result === 'PASS') {
      result.result = 'UNVERIFIED';
      result.rootCauseClass = 'tool';
    }
    return result;
  }
};
module.exports = { id, defaultEnabled: false, run, targetFor, validateCatalog, verifiedDenial, matrix, matrixProof, matrixExpectation };
