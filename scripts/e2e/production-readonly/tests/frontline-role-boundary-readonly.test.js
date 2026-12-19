'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const scenario = require('../scenarios/frontline-role-boundary-readonly');
const { resolveScenarios } = require('../core/run-suite');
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
