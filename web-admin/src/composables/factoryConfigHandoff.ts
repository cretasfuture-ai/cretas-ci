import { reactive } from 'vue';

export const FACTORY_CONFIG_HANDOFF_EVENT = 'cretas:factory-config-handoff';

const availability = reactive(new Map<string, boolean>());

export interface FactoryConfigHandoff {
  factoryId: string;
  input: string;
}

export function setFactoryConfigAvailability(factoryId: string, enabled: boolean): void {
  availability.set(factoryId, enabled);
}

export function clearFactoryConfigAvailability(factoryId: string): void {
  availability.delete(factoryId);
}

export function isFactoryConfigAvailable(factoryId: string | undefined): boolean {
  return Boolean(factoryId && availability.get(factoryId) === true);
}

/** Pass a user sentence to the already-mounted factory config assistant. */
export function requestFactoryConfigHandoff(detail: FactoryConfigHandoff): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent<FactoryConfigHandoff>(FACTORY_CONFIG_HANDOFF_EVENT, { detail }));
}
