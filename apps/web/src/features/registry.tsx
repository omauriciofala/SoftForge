import React from "react";
import {
  IconBell,
  IconBrain,
  IconBrandWhatsapp,
  IconCreditCard,
  IconDatabase,
  IconFolders,
  IconKey,
  IconPalette,
  IconPuzzle,
  IconRobot,
  IconShieldCheck,
  IconUsers,
  IconWebhook,
} from "@tabler/icons-react";

export interface FeatureMetadata {
  id: string;
  label: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  icon: React.ComponentType<any>;
  exportName: string;
  category: "core" | "addon";
  order: number;
  showInSidebar?: boolean;
}

export interface RegisteredFeature extends FeatureMetadata {
  Component: React.ComponentType;
}

/**
 * Catálogo declarativo de features conhecidas do SoftForge.
 * O carregamento real do componente ocorre via `import.meta.glob` para passar no Deletion Test:
 * se uma pasta de fatia opcional (ex: `billing`, `whatsapp`, `knowledge`, `projects`, `dev_tasks`)
 * for removida pelo `prune_slices.py`, o build do Vite/TypeScript continua 100% íntegro.
 */
const FEATURE_CATALOG: Record<string, FeatureMetadata> = {
  projects: {
    id: "projects",
    label: "Projetos",
    icon: IconFolders,
    exportName: "ProjectsView",
    category: "addon",
    order: 10,
    showInSidebar: true,
  },
  dev_tasks: {
    id: "dev_tasks",
    label: "Tarefas de IA",
    icon: IconRobot,
    exportName: "DevTasksView",
    category: "addon",
    order: 20,
    showInSidebar: true,
  },
  knowledge: {
    id: "knowledge",
    label: "Base & pgvector",
    icon: IconBrain,
    exportName: "KnowledgeView",
    category: "addon",
    order: 30,
    showInSidebar: true,
  },
  whatsapp: {
    id: "whatsapp",
    label: "WhatsApp",
    icon: IconBrandWhatsapp,
    exportName: "WhatsAppView",
    category: "addon",
    order: 40,
    showInSidebar: true,
  },
  billing: {
    id: "billing",
    label: "Billing & Pix",
    icon: IconCreditCard,
    exportName: "BillingView",
    category: "addon",
    order: 50,
    showInSidebar: true,
  },
  notifications: {
    id: "notifications",
    label: "Notificações",
    icon: IconBell,
    exportName: "NotificationsView",
    category: "core",
    order: 55,
    showInSidebar: false,
  },
  audit: {
    id: "audit",
    label: "Auditoria",
    icon: IconShieldCheck,
    exportName: "AuditView",
    category: "core",
    order: 60,
    showInSidebar: true,
  },
  webhooks: {
    id: "webhooks",
    label: "Webhooks",
    icon: IconWebhook,
    exportName: "WebhooksView",
    category: "core",
    order: 70,
    showInSidebar: true,
  },
  apikeys: {
    id: "apikeys",
    label: "Chaves de API",
    icon: IconKey,
    exportName: "ApiKeysView",
    category: "core",
    order: 80,
    showInSidebar: true,
  },
  members: {
    id: "members",
    label: "Equipe & RBAC",
    icon: IconUsers,
    exportName: "MembersView",
    category: "core",
    order: 90,
    showInSidebar: true,
  },
  storage: {
    id: "storage",
    label: "Arquivos & Storage",
    icon: IconDatabase,
    exportName: "StorageView",
    category: "core",
    order: 100,
    showInSidebar: true,
  },
  themes: {
    id: "themes",
    label: "Temas & Cores",
    icon: IconPalette,
    exportName: "ThemesView",
    category: "core",
    order: 110,
    showInSidebar: true,
  },
};

// Descoberta dinâmica de todas as views presentes em apps/web/src/features/<feature>/*View.tsx
const viewModules = import.meta.glob<Record<string, unknown>>("./*/*View.tsx", {
  eager: true,
});

function humanizeSliceName(sliceId: string): string {
  return sliceId
    .split(/[_-]/)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function getRegisteredFeatures(): RegisteredFeature[] {
  const discovered: Map<string, RegisteredFeature> = new Map();

  for (const [modulePath, mod] of Object.entries(viewModules)) {
    const parts = modulePath.split("/");
    if (parts.length < 3) continue;
    const featureId = parts[1];
    if (
      featureId === "dashboard" ||
      featureId === "auth" ||
      featureId === "docs" ||
      featureId === "workspaces"
    ) {
      continue;
    }

    const catalogEntry = FEATURE_CATALOG[featureId];
    const exportName = catalogEntry?.exportName;

    let Component: React.ComponentType | undefined;
    if (exportName && typeof mod[exportName] === "function") {
      Component = mod[exportName] as React.ComponentType;
    } else if (typeof mod.default === "function") {
      Component = mod.default as React.ComponentType;
    } else {
      const firstFn = Object.entries(mod).find(
        ([key, val]) => key.endsWith("View") && typeof val === "function"
      );
      if (firstFn) {
        Component = firstFn[1] as React.ComponentType;
      }
    }

    if (!Component) continue;

    const customMeta = (mod.FEATURE_META as Partial<FeatureMetadata> | undefined) || {};

    discovered.set(featureId, {
      id: featureId,
      label: customMeta.label || catalogEntry?.label || humanizeSliceName(featureId),
      icon: customMeta.icon || catalogEntry?.icon || IconPuzzle,
      exportName: exportName || "default",
      category: customMeta.category || catalogEntry?.category || "addon",
      order: customMeta.order ?? catalogEntry?.order ?? 45,
      showInSidebar: customMeta.showInSidebar ?? catalogEntry?.showInSidebar ?? true,
      Component,
    });
  }

  return Array.from(discovered.values()).sort((a, b) => a.order - b.order);
}
