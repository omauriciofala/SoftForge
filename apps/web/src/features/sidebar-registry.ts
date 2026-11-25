import type React from "react";

export interface DynamicSidebarSubItem {
  id: string;
  label: string;
  href: string;
  count?: number;
  title?: string;
}

export type SidebarIconComponent = React.ComponentType<{
  size?: string | number;
  stroke?: string | number;
  className?: string;
}>;

export interface DynamicSidebarItemAction {
  id: string;
  title: string;
  ariaLabel: string;
  icon: SidebarIconComponent;
  onClick: () => void;
}

export interface DynamicSidebarItemState {
  href?: string;
  count?: number;
  subItems?: DynamicSidebarSubItem[];
  defaultExpanded?: boolean;
}

export interface DynamicSidebarExtraItem {
  id: string;
  label: string;
  href: string;
  icon: SidebarIconComponent;
  count?: number;
  title?: string;
  actions?: DynamicSidebarItemAction[];
}

export interface DynamicSidebarExtraSection {
  id: string;
  label: string;
  headerAction?: DynamicSidebarItemAction;
  items: DynamicSidebarExtraItem[];
  emptyMessage?: string;
  emptyActionLabel?: string;
  onEmptyAction?: () => void;
}

export interface DynamicAppSidebarContribution {
  itemsByFeatureId?: Record<string, DynamicSidebarItemState>;
  extraSections?: DynamicSidebarExtraSection[];
  breadcrumbSuffix?: string | null;
  modals?: React.ReactNode;
}

export type AppSidebarHook = (params: {
  workspaceId?: string;
  workspaceRole?: "owner" | "admin" | "member" | "viewer";
  pathname: string;
  navigate: (to: string, opts?: { replace?: boolean }) => void;
}) => DynamicAppSidebarContribution | null;

export interface RegisteredAppSidebarPlugin {
  appId: string;
  useAppSidebarContribution: AppSidebarHook;
}

const sidebarModules = import.meta.glob<{
  APP_SIDEBAR_PLUGIN?: RegisteredAppSidebarPlugin;
  useAppSidebarContribution?: AppSidebarHook;
}>("./*/sidebar.{ts,tsx}", { eager: true });

const SIDEBAR_PLUGIN_MAP: Record<string, RegisteredAppSidebarPlugin> = {};

for (const mod of Object.values(sidebarModules)) {
  if (
    mod.APP_SIDEBAR_PLUGIN?.appId &&
    typeof mod.APP_SIDEBAR_PLUGIN.useAppSidebarContribution === "function"
  ) {
    SIDEBAR_PLUGIN_MAP[mod.APP_SIDEBAR_PLUGIN.appId] = mod.APP_SIDEBAR_PLUGIN;
  }
}

export function getSidebarPluginForApp(
  appId: string | null | undefined
): RegisteredAppSidebarPlugin | null {
  if (!appId) return null;
  return SIDEBAR_PLUGIN_MAP[appId] ?? null;
}
