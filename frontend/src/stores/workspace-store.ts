import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

/**
 * Workspace + sidebar UI state.
 *
 * Server state (workspace details, members, channels) lives in TanStack Query.
 * This store only tracks which workspace the user is actively viewing and a
 * couple of UI flags that should survive page reloads.
 */
export interface WorkspaceStore {
  activeWorkspaceId: string | null;
  sidebarCollapsed: boolean;
  setActiveWorkspace: (workspaceId: string | null) => void;
  setSidebarCollapsed: (collapsed: boolean) => void;
  toggleSidebar: () => void;
  reset: () => void;
}

export const useWorkspaceStore = create<WorkspaceStore>()(
  persist(
    (set) => ({
      activeWorkspaceId: null,
      sidebarCollapsed: false,
      setActiveWorkspace: (workspaceId) => set({ activeWorkspaceId: workspaceId }),
      setSidebarCollapsed: (collapsed) => set({ sidebarCollapsed: collapsed }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      reset: () => set({ activeWorkspaceId: null, sidebarCollapsed: false }),
    }),
    {
      name: 'postweave:workspace',
      storage: createJSONStorage(() => localStorage),
    },
  ),
);
