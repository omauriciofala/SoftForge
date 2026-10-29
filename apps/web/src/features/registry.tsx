import React from "react";
import {
  IconBell,
  IconBrain,
  IconBrandWhatsapp,
  IconCreditCard,
  IconDatabase,
  IconFolders,
  IconKey,
  IconLayout,
  IconPalette,
  IconPuzzle,
  IconRobot,
  IconShieldCheck,
  IconSparkles,
  IconUser,
  IconUsers,
  IconWebhook,
} from "@tabler/icons-react";

export interface SubNavItem {
  id: string;
  title: string;
  summary?: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  icon?: React.ComponentType<any>;
}

export interface SubNavGroup {
  id: string;
  label: string;
  items: SubNavItem[];
}

export interface FeatureMetadata {
  id: string;
  slug: string;
  aliases?: string[];
  label: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  icon: React.ComponentType<any>;
  exportName: string;
  category: "core" | "addon";
  order: number;
  showInSidebar?: boolean;
  customShellLayout?: boolean;
  subNav?: SubNavGroup[];
  subNavSearchPlaceholder?: string;
}

export interface RegisteredFeature extends FeatureMetadata {
  Component: React.ComponentType;
}

/**
 * Catálogo declarativo de features conhecidas do SoftForge.
 * O carregamento real do componente ocorre via `import.meta.glob` para passar no Deletion Test:
 * se uma pasta de fatia opcional (ex: `ai_chat`, `billing`, `whatsapp`, `knowledge`, `projects`, `dev_tasks`)
 * for removida pelo `prune_slices.py`, o build do Vite/TypeScript continua 100% íntegro.
 */
const FEATURE_CATALOG: Record<string, FeatureMetadata> = {
  ai_chat: {
    id: "ai_chat",
    slug: "inicio",
    aliases: ["ai_chat", "ai-chat", "chat-ia", "assistant", "home"],
    label: "Início",
    icon: IconSparkles,
    exportName: "AiChatView",
    category: "addon",
    order: 1,
    showInSidebar: true,
    customShellLayout: true,
  },
  projects: {
    id: "projects",
    slug: "projetos",
    aliases: ["projects"],
    label: "Projetos",
    icon: IconFolders,
    exportName: "ProjectsView",
    category: "addon",
    order: 10,
    showInSidebar: true,
  },
  dev_tasks: {
    id: "dev_tasks",
    slug: "tarefas",
    aliases: ["tarefas-ia", "dev_tasks", "dev-tasks", "agent-tasks"],
    label: "Tarefas",
    icon: IconRobot,
    exportName: "DevTasksView",
    category: "addon",
    order: 20,
    showInSidebar: true,
  },
  knowledge: {
    id: "knowledge",
    slug: "conhecimento",
    aliases: ["knowledge", "pgvector"],
    label: "Base & pgvector",
    icon: IconBrain,
    exportName: "KnowledgeView",
    category: "addon",
    order: 30,
    showInSidebar: true,
  },
  whatsapp: {
    id: "whatsapp",
    slug: "whatsapp",
    aliases: ["wpp"],
    label: "WhatsApp",
    icon: IconBrandWhatsapp,
    exportName: "WhatsAppView",
    category: "addon",
    order: 40,
    showInSidebar: true,
  },
  billing: {
    id: "billing",
    slug: "faturamento",
    aliases: ["billing", "pix"],
    label: "Billing & Pix",
    icon: IconCreditCard,
    exportName: "BillingView",
    category: "addon",
    order: 50,
    showInSidebar: true,
  },
  notifications: {
    id: "notifications",
    slug: "notificacoes",
    aliases: ["notifications"],
    label: "Notificações",
    icon: IconBell,
    exportName: "NotificationsView",
    category: "core",
    order: 55,
    showInSidebar: false,
  },
  audit: {
    id: "audit",
    slug: "auditoria",
    aliases: ["audit"],
    label: "Auditoria",
    icon: IconShieldCheck,
    exportName: "AuditView",
    category: "core",
    order: 60,
    showInSidebar: true,
  },
  webhooks: {
    id: "webhooks",
    slug: "webhooks",
    aliases: ["webhook"],
    label: "Webhooks",
    icon: IconWebhook,
    exportName: "WebhooksView",
    category: "core",
    order: 70,
    showInSidebar: true,
  },
  apikeys: {
    id: "apikeys",
    slug: "chaves-api",
    aliases: ["apikeys", "api-keys"],
    label: "Chaves de API",
    icon: IconKey,
    exportName: "ApiKeysView",
    category: "core",
    order: 80,
    showInSidebar: true,
  },
  members: {
    id: "members",
    slug: "equipe",
    aliases: ["members", "rbac"],
    label: "Equipe & RBAC",
    icon: IconUsers,
    exportName: "MembersView",
    category: "core",
    order: 90,
    showInSidebar: true,
  },
  storage: {
    id: "storage",
    slug: "storage",
    aliases: ["arquivos", "anexos", "files"],
    label: "Arquivos & Storage",
    icon: IconDatabase,
    exportName: "StorageView",
    category: "core",
    order: 100,
    showInSidebar: true,
  },
  themes: {
    id: "themes",
    slug: "temas",
    aliases: ["themes", "cores"],
    label: "Temas & Cores",
    icon: IconPalette,
    exportName: "ThemesView",
    category: "core",
    order: 110,
    showInSidebar: true,
  },
  design_system: {
    id: "design_system",
    slug: "design-system",
    aliases: ["design", "design_system", "design-md", "ui"],
    label: "Design.md & UI",
    icon: IconLayout,
    exportName: "DesignSystemView",
    category: "core",
    order: 115,
    showInSidebar: true,
  },
  profile: {
    id: "profile",
    slug: "perfil",
    aliases: ["profile", "meu-perfil", "minha-conta"],
    label: "Meu Perfil",
    icon: IconUser,
    exportName: "ProfileView",
    category: "core",
    order: 120,
    showInSidebar: false,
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

function slugifySliceName(sliceId: string): string {
  return sliceId.trim().toLowerCase().replace(/_/g, "-");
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
    const canonicalSlug =
      customMeta.slug || catalogEntry?.slug || slugifySliceName(featureId);
    const aliasSet = new Set<string>([
      featureId.toLowerCase(),
      slugifySliceName(featureId),
      ...(catalogEntry?.aliases || []),
      ...(customMeta.aliases || []),
    ]);
    aliasSet.delete(canonicalSlug);

    discovered.set(featureId, {
      id: featureId,
      slug: canonicalSlug,
      aliases: Array.from(aliasSet),
      label: customMeta.label || catalogEntry?.label || humanizeSliceName(featureId),
      icon: customMeta.icon || catalogEntry?.icon || IconPuzzle,
      exportName: exportName || "default",
      category: customMeta.category || catalogEntry?.category || "addon",
      order: customMeta.order ?? catalogEntry?.order ?? 45,
      showInSidebar: customMeta.showInSidebar ?? catalogEntry?.showInSidebar ?? true,
      customShellLayout:
        customMeta.customShellLayout ?? catalogEntry?.customShellLayout ?? false,
      subNav: customMeta.subNav ?? catalogEntry?.subNav,
      subNavSearchPlaceholder:
        customMeta.subNavSearchPlaceholder ?? catalogEntry?.subNavSearchPlaceholder,
      Component,
    });
  }

  return Array.from(discovered.values()).sort((a, b) => a.order - b.order);
}

export function resolveFeatureBySlug(
  slugOrId: string | undefined,
  features?: RegisteredFeature[]
): RegisteredFeature | undefined {
  if (!slugOrId) return undefined;
  const normalized = slugOrId.trim().toLowerCase();
  const list = features ?? getRegisteredFeatures();
  return list.find(
    (f) =>
      f.slug.toLowerCase() === normalized ||
      f.id.toLowerCase() === normalized ||
      (f.aliases && f.aliases.some((a) => a.toLowerCase() === normalized))
  );
}
