import { get, put } from './request'
import type { ApiResponse } from '@/types/api'

/** Factory-scoped onboarding controls. GET is safe to use while preparing a draft. */
export interface OnboardingPolicy {
  blendTolerancePp: number
  costVariancePercent: number
  /** Server invariant: affected batch and all downstream batches are included. */
  ccpAffectedBatchImmutable: boolean
}

export interface OnboardingPolicyUpdate {
  blendTolerancePp?: number
  costVariancePercent?: number
  ccpAffectedBatchImmutable?: boolean
}

export function getOnboardingPolicy(factoryId: string): Promise<ApiResponse<OnboardingPolicy>> {
  return get<OnboardingPolicy>(`/${encodeURIComponent(factoryId)}/onboarding/policy`)
}

export function updateOnboardingPolicy(
  factoryId: string,
  update: OnboardingPolicyUpdate,
): Promise<ApiResponse<OnboardingPolicy>> {
  return put<OnboardingPolicy>(`/${encodeURIComponent(factoryId)}/onboarding/policy`, update)
}
