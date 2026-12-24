import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const editor = readFileSync(resolve(here, '..', 'FactoryOnboardingPolicyEditor.vue'), 'utf8')
const api = readFileSync(resolve(here, '..', '..', '..', '..', 'api', 'onboardingPolicy.ts'), 'utf8')
const router = readFileSync(resolve(here, '..', '..', '..', '..', 'router', 'index.ts'), 'utf8')

describe('factory onboarding policy editor contract', () => {
  it('reads and updates the factory-scoped policy through the dedicated API', () => {
    expect(api).toContain('/onboarding/policy')
    expect(api).toContain('getOnboardingPolicy')
    expect(api).toContain('updateOnboardingPolicy')
    expect(editor).toContain('getOnboardingPolicy(targetFactoryId)')
    expect(editor).toContain('updateOnboardingPolicy(targetFactoryId')
    expect(editor).toContain('applyReadback(response.data)')
  })

  it('keeps CCP scope immutable and does not present defaults after a failed read', () => {
    expect(editor).toContain('ccpAffectedBatchImmutable: true')
    expect(editor).toContain("t('factory.onboardingPolicy.ccpScopeValue')")
    expect(editor).toContain('A failed GET is not a default')
    expect(editor).toContain('data-testid="policy-load-error"')
    expect(editor).toContain('requestGeneration')
    expect(editor).toContain('targetFactoryId !== factoryId.value')
    expect(editor).toContain(':min="0.01"')
    expect(editor).toContain(':precision="2"')
  })

  it('exposes a factory-admin route as well as the platform onboarding page', () => {
    expect(router).toContain("path: 'factory-policy'")
    expect(router.split("path: 'factory-policy'")[1].split('},')[0]).toContain("roles: ['factory_super_admin']")
  })
})
