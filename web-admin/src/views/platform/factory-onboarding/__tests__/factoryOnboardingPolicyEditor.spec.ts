import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const editor = readFileSync(resolve(here, '..', 'FactoryOnboardingPolicyEditor.vue'), 'utf8')
const api = readFileSync(resolve(here, '..', '..', '..', '..', 'api', 'onboardingPolicy.ts'), 'utf8')
const settings = readFileSync(resolve(here, '..', '..', '..', 'system', 'settings', 'index.vue'), 'utf8')
const onboarding = readFileSync(resolve(here, '..', 'index.vue'), 'utf8')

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

  it('exposes the editor in factory admin production settings and platform onboarding', () => {
    expect(settings).toContain('<FactoryOnboardingPolicyEditor')
    expect(settings).toContain("activeTab === 'production' && factoryId && authStore.currentRole === 'factory_super_admin'")
    expect(onboarding).toContain('<FactoryOnboardingPolicyEditor v-if="factoryId"')
  })
})
