import type React from "react";
export { slugifyIdentifier } from "@/lib/utils";

export interface AuxiliaryStringListDefinition {
  paramKey: string;
  title: string;
  description: string;
  placeholder: string;
  unitLabel: string;
  defaultItems: string[];
}

export interface RelatedModuleCardLink {
  title: string;
  description: string;
  href: string;
}

export interface AuxiliaryPageRouteLink {
  id: string;
  title: string;
  description: string;
  href: string;
  icon: React.ComponentType<any>;
}

export interface SliceParamPresetField {
  key: string;
  label: string;
  description: string;
  type: "boolean" | "text" | "number";
  defaultValue: boolean | string | number;
}

export interface SliceSettingsRenderContext {
  sliceId: string;
  sliceLabel: string;
  sliceSlug: string;
  workspaceId: string;
  workspaceName: string;
  workspaceSlug: string;
  userRole: "owner" | "admin" | "member" | "viewer";
  customParams: Record<string, any>;
  setCustomParams: React.Dispatch<React.SetStateAction<Record<string, any>>>;
  saving: boolean;
  activeCustomModalKey: string | null;
  openCustomModal: (key: string) => void;
  closeModal: () => void;
  openParametersModal: () => void;
  closeDrawer: () => void;
  navigate: (href: string) => void;
  persistSettingsAndCloseModal: (successMsg: string) => Promise<void>;
  copyToClipboard: (value: string, label: string) => Promise<void>;
}

export interface SliceSettingsContribution {
  sliceIds?: string[];
  matchSlice?: (sliceId: string) => boolean;
  auxiliaryRoutes?: AuxiliaryPageRouteLink[];
  auxiliaryLists?: AuxiliaryStringListDefinition[];
  paramPresets?: SliceParamPresetField[];
  relatedLinks?: RelatedModuleCardLink[];
  normalizeCustomParams?: (
    params: Record<string, any>,
    sliceId: string
  ) => Record<string, any>;
  renderTopBlocks?: (ctx: SliceSettingsRenderContext) => React.ReactNode;
  renderAuxCards?: (ctx: SliceSettingsRenderContext) => React.ReactNode;
  renderCustomModal?: (ctx: SliceSettingsRenderContext) => React.ReactNode;
}

export interface ResolvedSliceSettings {
  auxiliaryRoutes: AuxiliaryPageRouteLink[];
  auxiliaryLists: AuxiliaryStringListDefinition[];
  paramPresets: SliceParamPresetField[];
  relatedLinks: RelatedModuleCardLink[];
  normalizeFunctions: Array<
    (params: Record<string, any>, sliceId: string) => Record<string, any>
  >;
  topBlockRenderers: Array<(ctx: SliceSettingsRenderContext) => React.ReactNode>;
  auxCardRenderers: Array<(ctx: SliceSettingsRenderContext) => React.ReactNode>;
  customModalRenderers: Array<(ctx: SliceSettingsRenderContext) => React.ReactNode>;
}

interface SettingsModuleExports {
  SLICE_SETTINGS?: SliceSettingsContribution | SliceSettingsContribution[];
  default?: SliceSettingsContribution | SliceSettingsContribution[];
}

const settingsModules = import.meta.glob<SettingsModuleExports>("./*/settings.tsx", {
  eager: true,
});

let cachedContributions: SliceSettingsContribution[] | null = null;

function loadRegisteredContributions(): SliceSettingsContribution[] {
  if (cachedContributions !== null) {
    return cachedContributions;
  }
  const list: SliceSettingsContribution[] = [];
  const sortedPaths = Object.keys(settingsModules).sort();
  for (const modPath of sortedPaths) {
    const mod = settingsModules[modPath];
    const exported = mod.SLICE_SETTINGS ?? mod.default;
    if (!exported) continue;
    if (Array.isArray(exported)) {
      list.push(...exported);
    } else {
      list.push(exported);
    }
  }
  cachedContributions = list;
  return list;
}

export function getRegisteredSettingsContributions(): readonly SliceSettingsContribution[] {
  return loadRegisteredContributions();
}

function matchesContribution(
  contribution: SliceSettingsContribution,
  sliceId: string
): boolean {
  if (contribution.sliceIds?.includes(sliceId)) {
    return true;
  }
  if (contribution.matchSlice && contribution.matchSlice(sliceId)) {
    return true;
  }
  return false;
}

export function resolveSliceSettings(
  sliceId: string,
  contributions?: readonly SliceSettingsContribution[]
): ResolvedSliceSettings {
  const activeContributions = contributions ?? getRegisteredSettingsContributions();
  const resolved: ResolvedSliceSettings = {
    auxiliaryRoutes: [],
    auxiliaryLists: [],
    paramPresets: [],
    relatedLinks: [],
    normalizeFunctions: [],
    topBlockRenderers: [],
    auxCardRenderers: [],
    customModalRenderers: [],
  };

  if (!sliceId) return resolved;

  const seenRoutes = new Set<string>();
  const seenLists = new Set<string>();
  const seenPresets = new Set<string>();
  const seenLinks = new Set<string>();

  for (const c of activeContributions) {
    if (!matchesContribution(c, sliceId)) continue;

    if (c.auxiliaryRoutes) {
      for (const r of c.auxiliaryRoutes) {
        if (!seenRoutes.has(r.id)) {
          seenRoutes.add(r.id);
          resolved.auxiliaryRoutes.push(r);
        }
      }
    }
    if (c.auxiliaryLists) {
      for (const l of c.auxiliaryLists) {
        if (!seenLists.has(l.paramKey)) {
          seenLists.add(l.paramKey);
          resolved.auxiliaryLists.push(l);
        }
      }
    }
    if (c.paramPresets) {
      for (const p of c.paramPresets) {
        if (!seenPresets.has(p.key)) {
          seenPresets.add(p.key);
          resolved.paramPresets.push(p);
        }
      }
    }
    if (c.relatedLinks) {
      for (const lnk of c.relatedLinks) {
        const key = `${lnk.href}::${lnk.title}`;
        if (!seenLinks.has(key)) {
          seenLinks.add(key);
          resolved.relatedLinks.push(lnk);
        }
      }
    }
    if (c.normalizeCustomParams) {
      resolved.normalizeFunctions.push(c.normalizeCustomParams);
    }
    if (c.renderTopBlocks) {
      resolved.topBlockRenderers.push(c.renderTopBlocks);
    }
    if (c.renderAuxCards) {
      resolved.auxCardRenderers.push(c.renderAuxCards);
    }
    if (c.renderCustomModal) {
      resolved.customModalRenderers.push(c.renderCustomModal);
    }
  }

  return resolved;
}
