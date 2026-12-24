import type { InterviewDefaultsSection } from '@/api/factoryOnboardingApi'
import type { OnboardingPolicy } from '@/api/onboardingPolicy'

/**
 * Factory-scoped policy shown during onboarding.
 *
 * These values are intentionally presentation-only.  The onboarding preview
 * must not turn a default into a write; a value only enters the apply payload
 * after an explicit server-owned decision.  Keep the fallback here so an
 * older API can still explain the policy without inventing a blank value.
 */
export const FACTORY_POLICY_DEFAULTS = {
  blendTolerancePp: 2,
  costDeviationPct: 10,
  ccpHoldScope: 'AFFECTED_BATCH_AND_DOWNSTREAM',
} as const

export interface FactoryPolicyDefaults {
  blendTolerancePp: number
  costDeviationPct: number
  ccpHoldScope: string
  ccpScopeFixed: true
  editableRoles: readonly string[]
}

const EDITABLE_ROLES = ['FACTORY_DIRECTOR', 'platform_admin'] as const
const POLICY_SECTION_KEYS = new Set(['factoryPolicy', 'factoryPolicies', 'policy'])

function finiteNumber(value: unknown, fallback: number): number {
  if (typeof value === 'number' && Number.isFinite(value) && value >= 0) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed) && parsed >= 0) return parsed
  }
  return fallback
}

function rowValue(rows: Array<Record<string, unknown>>, keys: string[]): unknown {
  for (const row of rows) {
    const key = String(row.key ?? row.policyKey ?? row.name ?? '').trim()
    if (!keys.includes(key)) continue
    if (row.value !== undefined && row.value !== null && String(row.value).trim() !== '') return row.value
    if (row.defaultValue !== undefined && row.defaultValue !== null && String(row.defaultValue).trim() !== '') return row.defaultValue
  }
  return undefined
}

/** Normalize the optional policy section without ever converting blank data to a write. */
export function factoryPolicyDefaults(sections: InterviewDefaultsSection[] = []): FactoryPolicyDefaults {
  const section = sections.find((candidate) => POLICY_SECTION_KEYS.has(candidate.key))
  const rows = section?.rows ?? []
  return {
    blendTolerancePp: finiteNumber(rowValue(rows, ['blendTolerancePp', 'blendRatioTolerancePp']), FACTORY_POLICY_DEFAULTS.blendTolerancePp),
    costDeviationPct: finiteNumber(rowValue(rows, ['costDeviationPct', 'costDeviationVariancePct']), FACTORY_POLICY_DEFAULTS.costDeviationPct),
    // CCP containment is deliberately not factory-editable: always include the
    // affected batch and every downstream batch in the operator-facing policy.
    ccpHoldScope: FACTORY_POLICY_DEFAULTS.ccpHoldScope,
    ccpScopeFixed: true,
    editableRoles: EDITABLE_ROLES,
  }
}

export function factoryPolicyFromApi(policy: Partial<OnboardingPolicy> | null | undefined): FactoryPolicyDefaults {
  return {
    blendTolerancePp: finiteNumber(policy?.blendTolerancePp, FACTORY_POLICY_DEFAULTS.blendTolerancePp),
    costDeviationPct: finiteNumber(policy?.costVariancePercent, FACTORY_POLICY_DEFAULTS.costDeviationPct),
    ccpHoldScope: FACTORY_POLICY_DEFAULTS.ccpHoldScope,
    ccpScopeFixed: true,
    editableRoles: EDITABLE_ROLES,
  }
}

export function isFactoryPolicyEditor(role: string | null | undefined, _isPlatform: boolean): boolean {
  return role === 'platform_admin' || role === 'super_admin' || role === 'factory_super_admin' || role === 'FACTORY_DIRECTOR'
}
