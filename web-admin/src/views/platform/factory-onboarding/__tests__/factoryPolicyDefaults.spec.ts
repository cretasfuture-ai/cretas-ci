import { describe, expect, it } from 'vitest'
import { factoryPolicyDefaults, factoryPolicyFromApi, isFactoryPolicyEditor } from '../factoryPolicyDefaults'

describe('factory onboarding policy defaults', () => {
  it('uses the approved defaults and keeps CCP scope fixed when the API is empty', () => {
    expect(factoryPolicyDefaults()).toEqual({
      blendTolerancePp: 2,
      costDeviationPct: 10,
      ccpHoldScope: 'AFFECTED_BATCH_AND_DOWNSTREAM',
      ccpScopeFixed: true,
      editableRoles: ['FACTORY_DIRECTOR', 'platform_admin'],
    })
  })

  it('reads non-blank server values without treating blank values as overwrites', () => {
    const policy = factoryPolicyDefaults([{
      key: 'factoryPolicy', title: '策略', mode: 'table', defaultsFrom: 'GLOBAL_ROW', currentRows: 1,
      rows: [
        { key: 'blendTolerancePp', value: 3 },
        { key: 'costDeviationPct', value: '' },
        { key: 'ccpHoldScope', value: 'AFFECTED_BATCH_ONLY' },
      ],
    }])
    expect(policy.blendTolerancePp).toBe(3)
    expect(policy.costDeviationPct).toBe(10)
    // CCP scope is a product invariant, not a factory-editable setting.
    expect(policy.ccpHoldScope).toBe('AFFECTED_BATCH_AND_DOWNSTREAM')
    expect(policy.ccpScopeFixed).toBe(true)
  })

  it('maps the onboarding policy endpoint and keeps its CCP invariant', () => {
    expect(factoryPolicyFromApi({ blendTolerancePp: 3, costVariancePercent: 12, ccpAffectedBatchImmutable: false })).toMatchObject({
      blendTolerancePp: 3,
      costDeviationPct: 12,
      ccpHoldScope: 'AFFECTED_BATCH_AND_DOWNSTREAM',
      ccpScopeFixed: true,
    })
  })

  it.each([
    ['platform_admin', false, true],
    ['super_admin', true, true],
    ['factory_super_admin', false, true],
    ['FACTORY_DIRECTOR', false, true],
    ['finance_manager', false, false],
    ['platform_operator', true, false],
  ])('restricts factory-scoped edits to the director/platform admin boundary', (role, isPlatform, expected) => {
    expect(isFactoryPolicyEditor(role, isPlatform)).toBe(expected)
  })
})
