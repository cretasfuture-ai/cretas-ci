'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const scenario = require('../scenarios/frontline-role-boundary-readonly');
const { resolveScenarios } = require('../core/run-suite');
test('system permission matrix needs the actual F006 matrix, not platform factory access', () => {
  const { matrix, matrixProof, matrixExpectation } = scenario;
  assert.ok(!resolveScenarios().includes(matrix));
  assert.equal(resolveScenarios([matrix.id])[0], matrix);
  const base = 'https://example.invalid';
  const identity = { factoryId: 'PLATFORM', role: 'super_admin' };
  const page = { appMounted: true, finalPath: '/system/permission-matrix' };
  const api = { url: '/api/mobile/F006/permissions/matrix', method: 'GET', status: 200 };
  const report = { result: 'PASS', pageEvidence: [page, { role: identity.role, factory: 'F006', rows: 2 }],
    apiEvidence: [api], actualBusinessWrites: 0, blockedMutationAttempts: [], consoleErrors: [], httpErrors: [] };
  assert.ok(matrixProof(report, identity, base));
  for (const delta of [{url:'/api/platform/factories/F006/access'}, {url:'/api/mobile/F001/permissions/matrix'},
    {status:403}, {method:'PUT'}, {url:'https://other.invalid/api/mobile/F006/permissions/matrix'}]) {
    assert.ok(!matrixProof({...report, apiEvidence:[{...api,...delta}]},identity,base));
  }
  assert.throws(() => matrixExpectation({factoryId:'F006',role:'platform_admin'}));
  const actor = {factoryId:'F006',role:'factory_super_admin'};
  const denied = {...report, apiEvidence:[], pageEvidence:[{...page,finalPath:'/403'},
    {role:actor.role,denied:true,controls:0}]};
  assert.ok(matrixProof(denied,actor,base));
  for (const delta of [{apiEvidence:[api]}, {actualBusinessWrites:1}, {blockedMutationAttempts:[{}]}, {result:'TOOL_ERROR'}]) {
    assert.ok(!matrixProof({...denied,...delta},actor,base));
  }
});
test('compact denial requires intact page, guard and network evidence', () => {
  const page = {appMounted:true, finalPath:'/403', bodyTextLength:36};
  const proof = {role:'warehouse_worker', denied:true, controls:0};
  const report = {result:'UNVERIFIED', rootCauseClass:'tool', pageEvidence:[page,proof],
    consoleErrors:[], httpErrors:[], blockedMutationAttempts:[], actualBusinessWrites:0};
  assert.ok(scenario.verifiedDenial(report));
  for (const delta of [{pageEvidence:[page,proof,{}]}, {pageEvidence:[{...page,appMounted:false},proof]},
    {pageEvidence:[page,{...proof,controls:1}]}, {httpErrors:[{}]}, {actualBusinessWrites:1},
    {blockedMutationAttempts:[{}]}, {result:'TOOL_ERROR'}]) {
    assert.ok(!scenario.verifiedDenial({...report,...delta}));
  }
});

test('frontline boundary is explicit and restricted to the approved identities', () => {
  assert.ok(!resolveScenarios().includes(scenario));
  assert.equal(resolveScenarios([scenario.id])[0], scenario);
  assert.equal(scenario.targetFor({factoryId:'PLATFORM',role:'super_admin'}), '/platform/factories');
  for (const role of ['warehouse_worker','factory_super_admin','department_admin']) {
    assert.equal(scenario.targetFor({factoryId:'F006',role}), '/system/ai-frontline-grants');
    assert.throws(() => scenario.targetFor({factoryId:'F001',role}));
  }
  assert.throws(() => scenario.targetFor({factoryId:'F006',role:'super_admin'}));
});
test('partial and duplicate intent matrices cannot pass', () => {
  const data = {rows:94, unique:94, controls:376, states:376};
  scenario.validateCatalog(data);
  for (const field of Object.keys(data)) assert.throws(() => scenario.validateCatalog({...data,[field]:0}));
  assert.throws(() => scenario.validateCatalog({...data, unique:93}));
});
