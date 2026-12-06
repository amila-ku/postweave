'use client';

import { useCallback } from 'react';

import { useComponentEvent } from '@/hooks/use-component-event';
import { useComposeStore } from '@/stores/compose-store';

import { A2UI_REGISTRY, isRegisteredType } from './A2uiRegistry';

interface AgUiRendererProps {
  /** Mounted component ids to render inline below an assistant bubble. */
  componentIds: string[];
}

/**
 * Renders the AG-UI cards attached to a chat message.
 *
 * Looks each id up in the live `componentStates` from the compose store —
 * STATE_DELTA events flow through the store, so cards re-render reactively
 * when the agent patches their props.
 *
 * Security model (ADR-015):
 *   - Hard allowlist via `A2UI_REGISTRY` — unknown types are warned + null.
 *   - Props are Zod-validated before mount. Validation failure → warn + null.
 */
export function AgUiRenderer({ componentIds }: AgUiRendererProps): JSX.Element | null {
  const mounted = useComposeStore((s) => s.mountedComponents);
  const states = useComposeStore((s) => s.componentStates);
  const eventMutation = useComponentEvent();

  const handleEvent = useCallback(
    (componentId: string, event: string, payload: unknown) => {
      eventMutation.mutate({ componentId, event, payload });
    },
    [eventMutation],
  );

  if (!componentIds.length) return null;

  return (
    <div className="mt-2 space-y-2">
      {componentIds.map((id) => {
        const component = mounted.get(id);
        if (!component) {
          // Component referenced but not mounted yet — silently skip; once
          // TOOL_CALL_START arrives, the next render will pick it up.
          return null;
        }

        if (!isRegisteredType(component.type)) {
          console.warn(
            '[agui] unknown A2UI type — refusing to render',
            component.type,
            'id=',
            component.id,
          );
          return null;
        }

        const entry = A2UI_REGISTRY[component.type];
        const liveProps = states.get(id) ?? component.props;
        const parsed = entry.schema.safeParse(liveProps);
        if (!parsed.success) {
          console.warn(
            '[agui] props failed Zod validation — refusing to render',
            component.type,
            parsed.error.issues,
          );
          return null;
        }

        const Component = entry.component;
        return (
          <div
            key={id}
            className="max-w-sm rounded-lg border border-gray-200 bg-white p-4"
            data-agui-type={component.type}
            data-agui-id={component.id}
          >
            <Component
              {...(parsed.data as Record<string, unknown>)}
              onEvent={(eventName: string, payload: unknown) =>
                handleEvent(id, eventName, payload)
              }
            />
          </div>
        );
      })}
    </div>
  );
}
