/**
 * Pure re-export of the A2UI registry so non-React code (and the SSE reducer
 * in unit tests) can introspect the allowlist without importing JSX modules.
 *
 * The actual schema + component pairings live in
 * `src/components/agui/A2uiRegistry.tsx`. This file simply forwards the keys
 * + Zod schemas so consumers like server-side validators (future) or unit
 * tests can use them without pulling in React.
 */
export { A2UI_REGISTRY, isRegisteredType, type A2uiType, type ComponentEntry } from '@/components/agui/A2uiRegistry';
