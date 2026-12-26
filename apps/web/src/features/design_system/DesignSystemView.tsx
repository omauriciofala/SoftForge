import React, { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ChatComposer } from "@/components/ui/chat-composer";
import {
  ChatDateDivider,
  ChatFeed,
  ChatFeedBubble,
  ChatFontAccessibilityControl,
  type ChatFeedHandle,
  buildFirstMessageIdByDayMap,
  getMessageLocalDayKey,
} from "@/components/ui/chat-feed";
import { Input } from "@/components/ui/input";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { StatusBadge } from "@/components/ui/status-badge";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { ChevronActionMenu } from "@/components/ui/chevron-action-menu";
import { ColumnSelector } from "@/components/ui/column-selector";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { PageFullscreenMenu } from "@/components/ui/page-fullscreen-menu";
import { ListingFilters, ListingHeader, PageHeader } from "@/components/ui/page-header";
import { PeriodListingFilters } from "@/components/ui/period-listing-filters";
import {
  SecondarySidebar,
  type SecondarySidebarItemCounter,
} from "@/components/ui/secondary-sidebar";
import { type ViewMode } from "@/components/ui/view-mode-toggle";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  getFeatureBasePath,
  getRegisteredFeatures,
  type SubNavGroup,
} from "@/features/registry";
import { useRouter } from "@/core/router";
import { useTheme } from "@/core/theme";
import {
  CODE_SNIPPETS,
  DESIGN_MD_RAW,
  DESIGN_SECTIONS,
  type DesignSectionMeta,
} from "./designSpec";
import { FEATURE_META } from "./meta";
import {
  SWISS_DESIGN_SECTIONS,
  type SwissDesignSectionMeta,
} from "./meta";
import { SwissDesignShowcase } from "./SwissDesignShowcase";
import { WireframeBlueprintSection } from "./WireframeBlueprintSection";
import { ComponentPlaygroundPanel } from "./ComponentPlaygroundPanel";
import { DesignXrayPanel } from "./DesignXrayPanel";
import { VisualStageBuilder } from "./VisualStageBuilder";
import {
  IconAlertTriangle,
  IconArrowBackUp,
  IconArrowForwardUp,
  IconBell,
  IconBrain,
  IconBrandWhatsapp,
  IconCalendar,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconCode,
  IconCopy,
  IconCreditCard,
  IconDatabase,
  IconDownload,
  IconEdit,
  IconExternalLink,
  IconEye,
  IconFileText,
  IconFilter,
  IconFolders,
  IconGridDots,
  IconInfoCircle,
  IconKey,
  IconLayout,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconMenu2,
  IconPalette,
  IconPaperclip,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconSearch,
  IconSettings,
  IconShieldCheck,
  IconSparkles,
  IconTrash,
  IconTypography,
  IconUpload,
  IconUserEdit,
  IconUsers,
  IconWebhook,
} from "@tabler/icons-react";

export { FEATURE_META };

const ICON_SHOWCASE = [
  { name: "IconFolders", Component: IconFolders, usage: "Projetos" },
  { name: "IconRobot", Component: IconRobot, usage: "Agentes IA" },
  { name: "IconBrain", Component: IconBrain, usage: "Conhecimento" },
  { name: "IconBrandWhatsapp", Component: IconBrandWhatsapp, usage: "WhatsApp" },
  { name: "IconCreditCard", Component: IconCreditCard, usage: "Faturamento" },
  { name: "IconShieldCheck", Component: IconShieldCheck, usage: "Auditoria" },
  { name: "IconWebhook", Component: IconWebhook, usage: "Webhooks" },
  { name: "IconKey", Component: IconKey, usage: "Chaves" },
  { name: "IconUsers", Component: IconUsers, usage: "Equipe" },
  { name: "IconUserEdit", Component: IconUserEdit, usage: "Perfil" },
  { name: "IconDatabase", Component: IconDatabase, usage: "Arquivos" },
  { name: "IconPalette", Component: IconPalette, usage: "Temas" },
  { name: "IconLayout", Component: IconLayout, usage: "Design System" },
  { name: "IconGridDots", Component: IconGridDots, usage: "Menu de Apps" },
  {
    name: "IconLayoutSidebarLeftCollapse",
    Component: IconLayoutSidebarLeftCollapse,
    usage: "Recolher",
  },
  {
    name: "IconLayoutSidebarLeftExpand",
    Component: IconLayoutSidebarLeftExpand,
    usage: "Expandir",
  },
  { name: "IconChevronLeft", Component: IconChevronLeft, usage: "Voltar" },
  { name: "IconChevronRight", Component: IconChevronRight, usage: "Avançar" },
  { name: "IconSearch", Component: IconSearch, usage: "Busca" },
  { name: "IconFilter", Component: IconFilter, usage: "Filtros" },
  { name: "IconPlus", Component: IconPlus, usage: "Novo" },
  { name: "IconEdit", Component: IconEdit, usage: "Editar" },
  { name: "IconEye", Component: IconEye, usage: "Visualizar" },
  { name: "IconTrash", Component: IconTrash, usage: "Excluir" },
  { name: "IconUpload", Component: IconUpload, usage: "Upload" },
  { name: "IconDownload", Component: IconDownload, usage: "Download" },
  { name: "IconPaperclip", Component: IconPaperclip, usage: "Anexos" },
  { name: "IconCalendar", Component: IconCalendar, usage: "Datas" },
  { name: "IconBell", Component: IconBell, usage: "Notificações" },
  { name: "IconSettings", Component: IconSettings, usage: "Configurações" },
];

const SAMPLE_CITIES: SearchableOption[] = [
  { value: "sp-capital", label: "São Paulo", subtitle: "Sudeste" },
  { value: "bh-mg", label: "Belo Horizonte", subtitle: "Minas Gerais" },
  { value: "curitiba-pr", label: "Curitiba", subtitle: "Sul" },
  { value: "recife-pe", label: "Recife", subtitle: "Nordeste" },
  { value: "goiania-go", label: "Goiânia", subtitle: "Centro-Oeste" },
];

const SAMPLE_CITY_FILTER_OPTIONS: SearchableOption[] = [
  { value: "Belo Horizonte", label: "Belo Horizonte", subtitle: "Minas Gerais" },
  { value: "São Paulo", label: "São Paulo", subtitle: "Sudeste" },
  { value: "Curitiba", label: "Curitiba", subtitle: "Sul" },
];

const DEMO_SUB_NAV_GROUPS: SubNavGroup[] = [
  {
    id: "operacao",
    label: "1. Operação",
    items: [
      {
        id: "visao-geral",
        title: "Visão Geral",
        icon: IconLayout,
        summary: "Painel consolidado da operação em campo",
      },
      {
        id: "ordens-ativas",
        title: "Ordens Ativas",
        icon: IconFolders,
        summary: "Execuções abertas com equipe alocada",
      },
      {
        id: "pendencias",
        title: "Pendências",
        summary: "Itens aguardando validação do gestor",
      },
    ],
  },
  {
    id: "governanca",
    label: "2. Governança",
    items: [
      {
        id: "relatorios",
        title: "Relatórios",
        icon: IconFileText,
        summary: "Indicadores mensais e exportação",
      },
      {
        id: "auditoria",
        title: "Auditoria",
        summary: "Trilha completa de eventos do módulo",
      },
    ],
  },
];

const DEMO_SUB_NAV_COUNTERS: Record<string, SecondarySidebarItemCounter> = {
  "ordens-ativas": {
    count: 18,
    testId: "demo-subsidebar-counter-active",
    title: "18 ordens ativas",
  },
  pendencias: {
    count: 4,
    testId: "demo-subsidebar-counter-pending",
    title: "4 pendências abertas",
  },
};

interface SampleRow {
  id: string;
  protocol: string;
  lpu: string;
  title: string;
  city: string;
  date: string;
  amount: string;
  status: "active" | "pending" | "critical";
}

const SAMPLE_ROWS: SampleRow[] = [
  {
    id: "row-1",
    protocol: "SF-2026-0104",
    lpu: "3.13",
    title: "Implantação de Enlace Óptico Subterrâneo",
    city: "Belo Horizonte",
    date: "23/10/2026",
    amount: "R$ 18.450,00",
    status: "active",
  },
  {
    id: "row-2",
    protocol: "SF-2026-0105",
    lpu: "2.55",
    title: "Vistoria Técnica e Certificação de POP",
    city: "São Paulo",
    date: "25/10/2026",
    amount: "R$ 4.920,00",
    status: "pending",
  },
  {
    id: "row-3",
    protocol: "SF-2026-0106",
    lpu: "1.08",
    title: "Substituição de Retificadora de Energia -48V",
    city: "Curitiba",
    date: "21/10/2026",
    amount: "R$ 32.100,00",
    status: "critical",
  },
];

const CodeSnippetBlock: React.FC<{ title: string; code: string }> = ({ title, code }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-950 text-zinc-100">
      <div className="flex items-center justify-between gap-2 flex-wrap border-b border-zinc-800 px-3.5 py-2 bg-zinc-900/70 rounded-t-lg">
        <span className="font-mono text-[11px] text-zinc-400 flex items-center gap-1.5 break-words">
          <IconCode size={14} className="text-primary shrink-0" />
          <span>{title}</span>
        </span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded bg-zinc-800 hover:bg-zinc-700 px-2 py-1 text-[11px] font-medium text-zinc-200 transition-colors shrink-0"
        >
          {copied ? (
            <>
              <IconCheck size={13} className="text-emerald-400" />
              <span className="text-emerald-400">Copiado!</span>
            </>
          ) : (
            <>
              <IconCopy size={13} />
              <span>Copiar</span>
            </>
          )}
        </button>
      </div>
      <pre className="whitespace-pre-wrap break-words p-4 text-xs font-mono leading-relaxed text-zinc-200">
        <code className="whitespace-pre-wrap break-words">{code}</code>
      </pre>
    </div>
  );
};

const DesignMdDocumentBox: React.FC<{ title: string; markdown: string }> = ({
  title,
  markdown,
}) => {
  const [viewMode, setViewMode] = useState<"raw" | "formatted">("formatted");

  return (
    <Card className="border-border shadow-2xs">
      <div className="flex items-center justify-between gap-2 flex-wrap border-b border-border bg-muted/40 px-4 py-2.5 rounded-t-lg">
        <div className="flex items-center gap-2 min-w-0">
          <IconFileText size={15} className="text-primary shrink-0" />
          <span className="font-mono text-xs font-semibold text-foreground break-words">
            {title}
          </span>
        </div>

        <div className="inline-flex items-center rounded-md border border-border bg-background p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setViewMode("formatted")}
            className={`px-2.5 py-1 rounded transition-colors font-medium ${
              viewMode === "formatted"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Formatado
          </button>
          <button
            type="button"
            onClick={() => setViewMode("raw")}
            className={`px-2.5 py-1 rounded transition-colors font-medium ${
              viewMode === "raw"
                ? "bg-primary text-primary-foreground shadow-2xs"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Markdown
          </button>
        </div>
      </div>

      {viewMode === "raw" ? (
        <div className="p-4 bg-zinc-950 text-zinc-100 rounded-b-lg">
          <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed text-zinc-200">
            <code className="whitespace-pre-wrap break-words">{markdown}</code>
          </pre>
        </div>
      ) : (
        <CardContent className="p-5">
          <MarkdownRenderer content={markdown} size="sm" />
        </CardContent>
      )}
    </Card>
  );
};

export const DesignSystemView: React.FC = () => {
  const { segments, navigate } = useRouter();
  const { activeTheme } = useTheme();
  const registeredFeatures = useMemo(() => getRegisteredFeatures(), []);

  // Sub-rota ativa (/d/sf-design[/<secao>] ou legado /design[/<secao>])
  const isSwissDesignRoute =
    segments[0]?.toLowerCase() === "d" &&
    ["suico-design", "swiss-design", "design-suico"].includes(
      (segments[1] || "").toLowerCase()
    );
  const requestedSectionId =
    segments[0]?.toLowerCase() === "d"
      ? segments[2] || "design-md"
      : segments[1] || "design-md";
  const activeSection: DesignSectionMeta = useMemo(
    () =>
      DESIGN_SECTIONS.find((s) => s.id === requestedSectionId) ||
      DESIGN_SECTIONS[0],
    [requestedSectionId]
  );

  const activeSwissSection: SwissDesignSectionMeta = useMemo(() => {
    const req = (segments[2] || "swiss-md").toLowerCase();
    return (
      SWISS_DESIGN_SECTIONS.find((s) => s.id.toLowerCase() === req) ||
      SWISS_DESIGN_SECTIONS[0]
    );
  }, [segments]);

  useEffect(() => {
    if (!isSwissDesignRoute) return;
    const targetPath =
      activeSwissSection.id === "swiss-md"
        ? "/d/suico-design"
        : `/d/suico-design/${activeSwissSection.id}`;
    const isCanonicalPrefix =
      segments[0]?.toLowerCase() === "d" &&
      segments[1]?.toLowerCase() === "suico-design";
    const isCanonicalSection =
      activeSwissSection.id === "swiss-md"
        ? !segments[2]
        : segments[2] === activeSwissSection.id;
    if (!isCanonicalPrefix || !isCanonicalSection) {
      navigate(targetPath, { replace: true });
    }
  }, [isSwissDesignRoute, segments, activeSwissSection.id, navigate]);

  useEffect(() => {
    if (isSwissDesignRoute) return;
    const targetPath =
      activeSection.id === "design-md"
        ? "/d/sf-design"
        : `/d/sf-design/${activeSection.id}`;
    const isCanonicalPrefix =
      segments[0]?.toLowerCase() === "d" &&
      segments[1]?.toLowerCase() === "sf-design";
    const isCanonicalSection =
      activeSection.id === "design-md"
        ? !segments[2]
        : segments[2] === activeSection.id;
    if (!isCanonicalPrefix || !isCanonicalSection) {
      navigate(targetPath, { replace: true });
    }
  }, [isSwissDesignRoute, segments, activeSection.id, navigate]);

  const [copiedIcon, setCopiedIcon] = useState<string | null>(null);
  const [iconQuery, setIconQuery] = useState("");

  // Estados interativos do Playground de Formulários & Inputs
  const [clearableDemo, setClearableDemo] = useState("Enlace Fibra 48FO");
  const [dateDemo, setDateDemo] = useState("24/10/2026");
  const [dateTimeDemo, setDateTimeDemo] = useState("24/10/2026 14:30");
  const [cpfCnpjDemo, setCpfCnpjDemo] = useState("12.345.678/0001-90");
  const [phoneDemo, setPhoneDemo] = useState("(31) 99876-5432");
  const [cepDemo, setCepDemo] = useState("30140-071");
  const [currencyDemo, setCurrencyDemo] = useState("R$ 18.450,00");
  const [lpuDemo, setLpuDemo] = useState("3.13");
  const [selectedCity, setSelectedCity] = useState("bh-mg");
  const [switchRealtime, setSwitchRealtime] = useState(true);
  const [switchStrictRbac, setSwitchStrictRbac] = useState(true);
  const [switchCompactGrid, setSwitchCompactGrid] = useState(false);

  // Estados interativos do Playground de Topos, Filtros & Tabela Canônica
  const [demoSubNavActiveId, setDemoSubNavActiveId] = useState("visao-geral");
  const [demoHeaderVariant, setDemoHeaderVariant] = useState<"listing" | "detail">("listing");
  const [toposCityFilter, setToposCityFilter] = useState("");
  const [tableTab, setTableTab] = useState("all");
  const [tableSearch, setTableSearch] = useState("");
  const [demoViewMode, setDemoViewMode] = useState<ViewMode>("list");
  const [periodDemo, setPeriodDemo] = useState("2026-10");
  const [periodSearchDemo, setPeriodSearchDemo] = useState("");
  const [periodCityDemo, setPeriodCityDemo] = useState("all");
  const [periodStatusDemo, setPeriodStatusDemo] = useState("all");
  const [activeRowId, setActiveRowId] = useState<string | null>(null);
  const [showEmptyDemo, setShowEmptyDemo] = useState(false);
  const [demoModalOpen, setDemoModalOpen] = useState(false);
  const [demoFullscreenModalOpen, setDemoFullscreenModalOpen] = useState(false);
  const [lastActionFeedback, setLastActionFeedback] = useState<string | null>(null);

  const demoChatFeedRef = useRef<ChatFeedHandle>(null);
  const [demoChatMessages, setDemoChatMessages] = useState<
    Array<{
      id: string;
      role: "user" | "assistant";
      content: string;
      created_at: string;
      meta?: string;
    }>
  >(() => {
    const now = Date.now();
    return [
      {
        id: "demo-chat-1",
        role: "user",
        content: "Quais padrões garantem contraste e fluidez no feed de chat?",
        created_at: new Date(now - 86_400_000).toISOString(),
      },
      {
        id: "demo-chat-2",
        role: "assistant",
        content:
          "Bolhas do usuário em **pastel suave** (`bg-primary/10`), assistente em `bg-card`, divisor diário e carimbo clicável.",
        created_at: new Date(now - 86_340_000).toISOString(),
        meta: "OpenRouter · gpt-4o-mini · 120ms",
      },
      {
        id: "demo-chat-3",
        role: "user",
        content: "E como funciona a rolagem durante o streaming?",
        created_at: new Date(now - 300_000).toISOString(),
      },
      {
        id: "demo-chat-4",
        role: "assistant",
        content:
          "O `<ChatFeed />` acompanha o fundo automaticamente e exibe o botão flutuante **Ir para o final** ao rolar para cima.",
        created_at: new Date(now - 240_000).toISOString(),
        meta: "OpenRouter · gpt-4o-mini · 95ms",
      },
    ];
  });
  const demoChatFirstByDay = useMemo(
    () => buildFirstMessageIdByDayMap(demoChatMessages),
    [demoChatMessages]
  );

  const filteredIcons = useMemo(() => {
    const q = iconQuery.trim().toLowerCase();
    if (!q) return ICON_SHOWCASE;
    return ICON_SHOWCASE.filter(
      (ic) =>
        ic.name.toLowerCase().includes(q) || ic.usage.toLowerCase().includes(q)
    );
  }, [iconQuery]);

  const activeDemoSubNavItem = useMemo(() => {
    for (const group of DEMO_SUB_NAV_GROUPS) {
      const found = group.items.find((item) => item.id === demoSubNavActiveId);
      if (found) return found;
    }
    return DEMO_SUB_NAV_GROUPS[0].items[0];
  }, [demoSubNavActiveId]);

  const toposFilteredRows = useMemo(() => {
    return SAMPLE_ROWS.filter((r) => {
      if (tableTab !== "all" && r.status !== tableTab) return false;
      if (toposCityFilter && r.city !== toposCityFilter) return false;
      if (tableSearch.trim()) {
        const q = tableSearch.toLowerCase();
        return (
          r.title.toLowerCase().includes(q) ||
          r.protocol.toLowerCase().includes(q) ||
          r.city.toLowerCase().includes(q) ||
          r.lpu.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [tableTab, toposCityFilter, tableSearch]);

  const filteredTableRows = useMemo(() => {
    if (showEmptyDemo) return [];
    return SAMPLE_ROWS.filter((r) => {
      if (tableTab !== "all" && r.status !== tableTab) return false;
      if (tableSearch.trim()) {
        const q = tableSearch.toLowerCase();
        return (
          r.title.toLowerCase().includes(q) ||
          r.protocol.toLowerCase().includes(q) ||
          r.city.toLowerCase().includes(q) ||
          r.lpu.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [tableTab, tableSearch, showEmptyDemo]);

  const periodShowcaseRows = useMemo(() => {
    const q = periodSearchDemo.trim().toLowerCase();
    return SAMPLE_ROWS.filter((r) => {
      const [dd, mm, yyyy] = r.date.split("/");
      const rowIso = `${yyyy}-${mm}-${dd}`;
      if (periodDemo.includes("..")) {
        const [startIso, endIso] = periodDemo.split("..", 2);
        if (startIso && rowIso < startIso) return false;
        if (endIso && rowIso > endIso) return false;
      } else if (/^\d{4}-\d{2}-\d{2}$/.test(periodDemo)) {
        if (rowIso !== periodDemo) return false;
      } else if (periodDemo !== "all" && /^\d{4}-\d{2}$/.test(periodDemo)) {
        if (`${yyyy}-${mm}` !== periodDemo) return false;
      } else if (/^\d{4}$/.test(periodDemo)) {
        if (yyyy !== periodDemo) return false;
      }
      if (periodCityDemo !== "all" && r.city !== periodCityDemo) return false;
      if (periodStatusDemo !== "all" && r.status !== periodStatusDemo) return false;
      if (q) {
        return (
          r.title.toLowerCase().includes(q) ||
          r.protocol.toLowerCase().includes(q) ||
          r.city.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [periodDemo, periodCityDemo, periodStatusDemo, periodSearchDemo]);

  const periodDemoChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; onClear: () => void }> = [];
    if (periodCityDemo !== "all") {
      chips.push({
        key: "city",
        label: `Cidade: ${periodCityDemo}`,
        onClear: () => setPeriodCityDemo("all"),
      });
    }
    if (periodStatusDemo !== "all") {
      chips.push({
        key: "status",
        label: `Status: ${periodStatusDemo}`,
        onClear: () => setPeriodStatusDemo("all"),
      });
    }
    if (periodSearchDemo.trim()) {
      chips.push({
        key: "search",
        label: `Pesquisa: "${periodSearchDemo.trim()}"`,
        onClear: () => setPeriodSearchDemo(""),
      });
    }
    return chips;
  }, [periodCityDemo, periodStatusDemo, periodSearchDemo]);

  const currentPrimaryColor =
    activeTheme?.custom_primary_color ||
    activeTheme?.css_variables?.["--sf-color-primary"] ||
    "#2563eb";
  const currentRadius =
    activeTheme?.tokens_override?.geometry?.border_radius ||
    activeTheme?.tokens?.geometry?.border_radius ||
    activeTheme?.css_variables?.["--sf-radius"] ||
    "8px";

  if (isSwissDesignRoute) {
    return (
      <SwissDesignShowcase
        activeSection={activeSwissSection}
        renderDocumentBox={(title, markdown) => (
          <DesignMdDocumentBox title={title} markdown={markdown} />
        )}
      />
    );
  }

  return (
    <div>
      {/* Topo Canônico Tabler da Seção Ativa (somente título sr-only informativo, sem faixa externa acima do card) */}
      <PageHeader
        title={activeSection.title}
        subtitle={activeSection.summary}
        hideSliceSettings
      />

      {/* Área Principal da Seção Selecionada (A Sub-Sidebar fica fora do conteúdo, entre a Sidebar e o Main) */}
      <div className="w-full space-y-5">
        <div className="w-full space-y-5">
          {/* 1. SEÇÃO: DESIGN.MD & REGRAS IA */}
          {activeSection.id === "design-md" && (
            <div className="space-y-5">
              <DesignMdDocumentBox title="DESIGN.md" markdown={DESIGN_MD_RAW} />
            </div>
          )}

          {/* 1.5. SEÇÃO: WIREFRAME & ESQUELETO DE LAYOUT */}
          {activeSection.id === "wireframe" && <WireframeBlueprintSection />}

          {/* 2. SEÇÃO: CORES, TOKENS & STATUS */}
          {/* Regra Pétrea (DESIGN.md §2): Proibido usar Badges em Sidebars, Sub-Sidebars, Menus, Selects, PageHeaders ou CardHeaders. Utilize StatusBadge apenas sob pedido explícito. */}
          {activeSection.id === "cores-tokens" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">Tokens Semânticos</CardTitle>
                </CardHeader>
                <CardContent className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {[
                    {
                      name: "Primária",
                      previewClass: "bg-primary text-primary-foreground",
                      token: "bg-primary / --sf-color-primary",
                    },
                    {
                      name: "Fundo",
                      previewClass: "bg-background text-foreground border border-border",
                      token: "bg-background text-foreground",
                    },
                    {
                      name: "Superfície",
                      previewClass: "bg-card text-card-foreground border border-border",
                      token: "bg-card border-border",
                    },
                    {
                      name: "Secundário",
                      previewClass: "bg-muted text-muted-foreground border border-border",
                      token: "bg-muted text-muted-foreground",
                    },
                    {
                      name: "Perigo",
                      previewClass: "bg-destructive text-destructive-foreground",
                      token: "bg-destructive",
                    },
                    {
                      name: "Arredondamento",
                      previewClass: "bg-primary/15 text-primary border-2 border-primary",
                      token: `--sf-radius (${currentRadius})`,
                    },
                  ].map((item) => (
                    <div
                      key={item.name}
                      className="rounded-lg border border-border bg-card overflow-hidden shadow-2xs"
                    >
                      <div
                        className={`h-14 px-3 flex items-center justify-between text-xs font-bold ${item.previewClass}`}
                      >
                        <span>{item.name}</span>
                        <span className="font-mono text-[10px] opacity-85">Aa 123</span>
                      </div>
                      <div className="p-3">
                        <code className="text-[11px] font-mono text-primary block">
                          {item.token}
                        </code>
                      </div>
                    </div>
                  ))}
                </CardContent>
              </Card>

              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    StatusBadge (&lt;StatusBadge /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <StatusBadge variant="primary" dot>
                      Andamento
                    </StatusBadge>
                    <StatusBadge variant="success" dot>
                      Conectado
                    </StatusBadge>
                    <StatusBadge variant="warning" dot>
                      Pendente
                    </StatusBadge>
                    <StatusBadge variant="danger" dot>
                      Crítico
                    </StatusBadge>
                    <StatusBadge variant="info" dot>
                      Sincronizando
                    </StatusBadge>
                    <StatusBadge variant="purple" dot>
                      Agente
                    </StatusBadge>
                    <StatusBadge variant="neutral" dot>
                      Arquivado
                    </StatusBadge>
                  </div>

                  <CodeSnippetBlock
                    title="<StatusBadge />"
                    code={`import { StatusBadge } from "@/components/ui/status-badge";

<StatusBadge variant="success" dot>Conectado</StatusBadge>
<StatusBadge variant="warning" dot>Pendente</StatusBadge>
<StatusBadge variant="danger" dot>Crítico</StatusBadge>`}
                  />
                </CardContent>
              </Card>
            </div>
          )}

          {/* 3. SEÇÃO: TIPOGRAFIA & ÍCONES */}
          {activeSection.id === "tipografia-icones" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <CardTitle className="text-sm font-bold">
                        Escala Tipográfica & Ícones
                      </CardTitle>
                      <div className="flex items-center gap-2 flex-wrap">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => navigate("/conta/perfil")}
                          className="h-8 text-xs gap-1.5 shrink-0"
                        >
                          <IconUserEdit size={14} className="text-primary" />
                          <span>Perfil</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => navigate("/temas")}
                          className="h-8 text-xs gap-1.5 shrink-0"
                        >
                          <IconTypography size={14} className="text-primary" />
                          <span>Temas</span>
                        </Button>
                      </div>
                    </div>
                </CardHeader>
                <CardContent className="p-0">
                  <div className="overflow-x-auto">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                          <th className="py-2.5 px-4">Componente / Região da UI</th>
                          <th className="py-2.5 px-3">Fonte (px / rem)</th>
                          <th className="py-2.5 px-3">Ícone Tabler</th>
                          <th className="py-2.5 px-4">Preview Visual ao Vivo</th>
                          <th className="py-2.5 px-4 text-right">Classe Tailwind</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/70">
                        {[
                          {
                            region: "PageHeader — Título Principal (<h1>)",
                            fileRef: "page-header.tsx",
                            sizeSpec: "20px–24px (1.25rem–1.5rem) • Bold",
                            iconSpec: "—",
                            tailwindClass: "text-xl sm:text-2xl font-bold tracking-tight text-foreground truncate",
                            preview: (
                              <span className="text-xl sm:text-2xl font-bold tracking-tight text-foreground truncate">
                                Gestão de Projetos
                              </span>
                            ),
                          },
                          {
                            region: "PageHeader — Subtitle Descritivo (1 Linha)",
                            fileRef: "page-header.tsx",
                            sizeSpec: "12px–14px (0.75rem–0.875rem) • Regular (máx. 60 chars)",
                            iconSpec: "—",
                            tailwindClass: "text-xs sm:text-sm text-muted-foreground truncate",
                            preview: (
                              <span className="text-xs sm:text-sm text-muted-foreground truncate">
                                Gestão de projetos, metas e entregas do workspace.
                              </span>
                            ),
                          },
                          {
                            region: "Sidebar Principal — Itens de Menu (1º Nível)",
                            fileRef: "DashboardLayout.tsx",
                            sizeSpec: "14px (0.875rem) • Medium / Semibold (Ativo)",
                            iconSpec: "18px (stroke 1.7 / 2.0 ativo)",
                            tailwindClass: "text-sm font-semibold",
                            preview: (
                              <span className="inline-flex items-center gap-2.5 rounded-md bg-primary/10 text-primary font-semibold border-l-2 border-primary px-2.5 py-1 text-sm">
                                <IconLayout size={18} stroke={2} className="text-primary shrink-0" />
                                Design.md & UI
                              </span>
                            ),
                          },
                          {
                            region: "Sub-Sidebar Contextual — Itens de Sub-rota (2º Nível)",
                            fileRef: "secondary-sidebar.tsx",
                            sizeSpec: "13px (0.8125rem) • Regular / Semibold (Ativo)",
                            iconSpec: "15px (stroke 1.7 / 2.0 ativo)",
                            tailwindClass: "text-[13px] font-semibold",
                            preview: (
                              <span className="inline-flex items-center gap-2 rounded-md bg-primary/10 text-primary font-semibold border-l-2 border-primary px-2 py-1 text-[13px]">
                                <IconTypography size={15} stroke={2} className="text-primary shrink-0" />
                                Tipografia & Ícones
                              </span>
                            ),
                          },
                          {
                            region: "Sub-Sidebar Contextual — Rótulo de Grupo",
                            fileRef: "secondary-sidebar.tsx",
                            sizeSpec: "10px (0.625rem) • Bold Uppercase",
                            iconSpec: "—",
                            tailwindClass: "text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85",
                            preview: (
                              <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85">
                                1. FUNDAÇÃO & ESPECIFICAÇÃO
                              </span>
                            ),
                          },
                          {
                            region: "Topbar Global — Breadcrumb Ativo",
                            fileRef: "DashboardLayout.tsx",
                            sizeSpec: "14px (0.875rem) • Semibold",
                            iconSpec: "16px (stroke 1.8)",
                            tailwindClass: "text-sm font-semibold text-foreground",
                            preview: (
                              <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-foreground">
                                <span>SF Design</span>
                                <span className="text-[11px] font-mono text-muted-foreground">/d/sf-design</span>
                              </span>
                            ),
                          },
                          {
                            region: "CardHeader / Modal — Título de Seção",
                            fileRef: "card.tsx",
                            sizeSpec: "14px–16px (0.875rem–1rem) • Bold",
                            iconSpec: "16px–18px",
                            tailwindClass: "text-sm sm:text-base font-bold text-foreground",
                            preview: (
                              <span className="text-sm sm:text-base font-bold text-foreground">
                                Configurações de Segurança e Escopos
                              </span>
                            ),
                          },
                          {
                            region: "Rótulos de Campos de Formulário (<label>)",
                            fileRef: "index.css / Views",
                            sizeSpec: "12px (0.75rem) • Regular (400 • Sem Negrito)",
                            iconSpec: "—",
                            tailwindClass: "text-xs font-normal text-muted-foreground",
                            preview: (
                              <span className="text-xs font-normal text-muted-foreground">
                                Razão Social *
                              </span>
                            ),
                          },
                          {
                            region: "Inputs, Selects & Botões Operacionais",
                            fileRef: "input.tsx / button.tsx",
                            sizeSpec: "12px–14px (0.75rem–0.875rem) • Medium",
                            iconSpec: "14px–16px",
                            tailwindClass: "text-xs sm:text-sm font-medium",
                            preview: (
                              <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-background px-2.5 py-1 text-xs sm:text-sm font-medium">
                                <IconPlus size={15} className="text-primary" />
                                Novo
                              </span>
                            ),
                          },
                          {
                            region: "DataTable (<DataTableCard />) — Cabeçalho (<th>)",
                            fileRef: "data-table-card.tsx",
                            sizeSpec: "11px (0.6875rem) • Bold Uppercase",
                            iconSpec: "—",
                            tailwindClass: "text-[11px] font-bold uppercase tracking-wider text-muted-foreground",
                            preview: (
                              <span className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                                AÇÕES • Nº TAREFA • SLICE • PRIORIDADE
                              </span>
                            ),
                          },
                          {
                            region: "DataTable (<DataTableCard />) — Células de Dados (<td>)",
                            fileRef: "data-table-card.tsx",
                            sizeSpec: "12px–13px (0.75rem–0.8125rem) • Regular",
                            iconSpec: "15px (Kebab 28x28px)",
                            tailwindClass: "text-xs text-foreground",
                            preview: (
                              <span className="text-xs text-foreground">
                                Texto operacional em 12px.
                              </span>
                            ),
                          },
                          {
                            region: "Monospace Técnico — Códigos, #001, Datas, Moeda e LPU",
                            fileRef: "masked-input.tsx",
                            sizeSpec: "11px–12px (0.6875rem–0.75rem) • Monospace Semibold",
                            iconSpec: "—",
                            tailwindClass: "font-mono text-xs font-semibold text-primary",
                            preview: (
                              <span className="font-mono text-xs font-semibold text-primary">
                                #004 • LPU 3.13 • R$ 18.450,00 • 25/10/2026
                              </span>
                            ),
                          },
                        ].map((row) => (
                          <tr key={row.region} className="hover:bg-muted/30 transition-colors">
                            <td className="py-2.5 px-4 align-middle">
                              <div className="font-semibold text-foreground">{row.region}</div>
                              <div className="text-[10px] font-mono text-muted-foreground">{row.fileRef}</div>
                            </td>
                            <td className="py-2.5 px-3 align-middle font-mono text-[11px] text-foreground">
                              {row.sizeSpec}
                            </td>
                            <td className="py-2.5 px-3 align-middle font-mono text-[11px] text-muted-foreground">
                              {row.iconSpec}
                            </td>
                            <td className="py-2.5 px-4 align-middle">{row.preview}</td>
                            <td className="py-2.5 px-4 align-middle text-right">
                              <button
                                type="button"
                                onClick={() => {
                                  navigator.clipboard.writeText(row.tailwindClass);
                                  setCopiedIcon(row.tailwindClass);
                                  setTimeout(() => setCopiedIcon(null), 1800);
                                }}
                                title="Copiar classe"
                                className="inline-flex items-center gap-1.5 rounded border border-border bg-muted/40 hover:border-primary hover:bg-primary/5 px-2 py-1 font-mono text-[11px] text-muted-foreground hover:text-primary transition-colors"
                              >
                                <span>
                                  {copiedIcon === row.tailwindClass ? "Copiado!" : row.tailwindClass}
                                </span>
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </CardContent>
              </Card>

              <Card className="border-border">
                <CardHeader>
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <CardTitle className="text-sm font-bold">
                      Ícones (@tabler/icons-react)
                    </CardTitle>
                    <ClearableInput
                      value={iconQuery}
                      onChange={(e) => setIconQuery(e.target.value)}
                      onClear={() => setIconQuery("")}
                      placeholder="Buscar ícone..."
                      leftIcon={<IconSearch size={13} />}
                      containerClassName="w-full sm:w-64"
                      className="h-8 text-xs"
                    />
                  </div>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2.5">
                    {filteredIcons.map((item) => {
                      const IconComp = item.Component;
                      const isCopied = copiedIcon === item.name;
                      return (
                        <button
                          key={item.name}
                          type="button"
                          onClick={() => {
                            navigator.clipboard.writeText(`<${item.name} size={16} stroke={1.8} />`);
                            setCopiedIcon(item.name);
                            setTimeout(() => setCopiedIcon(null), 1800);
                          }}
                          className="flex items-center gap-2.5 rounded-md border border-border bg-background p-2.5 text-left hover:border-primary hover:bg-primary/5 transition-all group"
                        >
                          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded bg-muted text-foreground group-hover:bg-primary/15 group-hover:text-primary">
                            <IconComp size={18} stroke={1.8} />
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="font-mono text-[11px] font-semibold text-foreground truncate">
                              {isCopied ? "Copiado!" : item.name}
                            </div>
                            <div className="text-[10px] text-muted-foreground truncate">
                              {item.usage}
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* 4. SEÇÃO: FORMULÁRIOS & INPUTS */}
          {/* Regra Pétrea (DESIGN.md §3): Proibido <input type="date"> nativo; usar sempre <MaskedInput mask="date" /> (DD/MM/AAAA) e <ClearableInput />. */}
          {activeSection.id === "formularios-inputs" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Campos & Máscaras (&lt;ClearableInput /&gt; • &lt;MaskedInput /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Bloco 1: ClearableInput e Estados de Input */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="space-y-1.5">
                      <label className="text-xs font-normal text-muted-foreground block">
                        Busca (&lt;ClearableInput /&gt;)
                      </label>
                      <ClearableInput
                        value={clearableDemo}
                        onChange={(e) => setClearableDemo(e.target.value)}
                        onClear={() => setClearableDemo("")}
                        leftIcon={<IconSearch size={14} />}
                        placeholder="Digite para buscar..."
                      />
                    </div>

                    <div className="space-y-1.5">
                      <label className="text-xs font-normal text-muted-foreground block">
                        Erro
                      </label>
                      <Input
                        defaultValue="email-invalido@"
                        className="h-9 text-xs border-destructive focus-visible:ring-destructive"
                      />
                      <p className="text-[11px] text-destructive font-medium">
                        E-mail inválido.
                      </p>
                    </div>
                  </div>

                  <hr className="border-border" />

                  {/* Bloco 2: MaskedInputs (Datas DD/MM/AAAA, Documentos, Moeda, LPU) */}
                  <div>
                    <h4 className="mb-3 text-xs font-bold uppercase tracking-wider text-foreground">
                      Máscaras (&lt;MaskedInput /&gt;)
                    </h4>

                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Data *
                        </label>
                        <MaskedInput
                          mask="date"
                          value={dateDemo}
                          onValueChange={(val) => setDateDemo(val)}
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Data e Hora
                        </label>
                        <MaskedInput
                          mask="datetime"
                          value={dateTimeDemo}
                          onValueChange={(val) => setDateTimeDemo(val)}
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Documento
                        </label>
                        <MaskedInput
                          mask="cpf_cnpj"
                          value={cpfCnpjDemo}
                          onValueChange={(val) => setCpfCnpjDemo(val)}
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          WhatsApp
                        </label>
                        <MaskedInput
                          mask="phone"
                          value={phoneDemo}
                          onValueChange={(val) => setPhoneDemo(val)}
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          CEP
                        </label>
                        <MaskedInput
                          mask="cep"
                          value={cepDemo}
                          onValueChange={(val) => setCepDemo(val)}
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Moeda
                        </label>
                        <MaskedInput
                          mask="currency"
                          value={currencyDemo}
                          onValueChange={(val) => setCurrencyDemo(val)}
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          LPU *
                        </label>
                        <MaskedInput
                          mask="lpu"
                          value={lpuDemo}
                          onValueChange={(val) => setLpuDemo(val)}
                        />
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>

              <CodeSnippetBlock
                title="<ClearableInput /> e <MaskedInput />"
                code={CODE_SNIPPETS.clearableAndMasked}
              />
            </div>
          )}

          {/* 5. SEÇÃO: SELECTS (LUPA) & SWITCHES */}
          {activeSection.id === "selects-switches" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Seletores & Alternadores (&lt;SearchableSelect /&gt; • &lt;Switch /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="space-y-2">
                    <label className="text-xs font-normal text-muted-foreground block">
                      Cidade (&lt;SearchableSelect /&gt;)
                    </label>
                    <SearchableSelect
                      options={SAMPLE_CITIES}
                      value={selectedCity}
                      onChange={setSelectedCity}
                      placeholder="Pesquisar cidade..."
                    />
                  </div>

                  <div className="space-y-3 rounded-lg border border-border bg-muted/20 p-3.5">
                    <div className="text-xs font-semibold text-foreground">
                      Alternadores (&lt;Switch /&gt;)
                    </div>
                    <div className="space-y-3">
                      <Switch
                        checked={switchRealtime}
                        onCheckedChange={setSwitchRealtime}
                        label="Sincronização automática"
                      />
                      <Switch
                        checked={switchStrictRbac}
                        onCheckedChange={setSwitchStrictRbac}
                        label="Isolamento multi-tenant"
                      />
                      <Switch
                        size="sm"
                        checked={switchCompactGrid}
                        onCheckedChange={setSwitchCompactGrid}
                        label="Modo compacto"
                      />
                    </div>
                  </div>
                </CardContent>
              </Card>

              <CodeSnippetBlock
                title="<SearchableSelect /> e <Switch />"
                code={CODE_SNIPPETS.searchableSelectAndSwitch}
              />
            </div>
          )}

          {/* 6. SEÇÃO: UPLOAD, ANEXOS & PASTE */}
          {activeSection.id === "upload-midia" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Anexos (&lt;EntityAttachments /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  <EntityAttachments
                    entityType="design_system"
                    entityId="showcase-demo"
                    title="Anexos"
                  />
                </CardContent>
              </Card>

              <CodeSnippetBlock
                title="<EntityAttachments />"
                code={`import { EntityAttachments } from "@/features/storage/EntityAttachments";

<EntityAttachments
  entityType="project"
  entityId={project.id}
  defaultCategory="evidencia"
  title="Anexos"
/>`}
              />
            </div>
          )}

          {/* 7. SEÇÃO: BOTÕES */}
          {activeSection.id === "botoes-acoes" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Botões (&lt;Button /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <Button size="sm" className="gap-1.5">
                      <IconPlus size={15} stroke={2} />
                      <span>Primária</span>
                    </Button>
                    <Button size="sm" variant="outline" className="gap-1.5">
                      <IconDownload size={15} />
                      <span>Secundária</span>
                    </Button>
                    <Button size="sm" variant="secondary" className="gap-1.5">
                      <IconRefresh size={15} />
                      <span>Auxiliar</span>
                    </Button>
                    <Button size="sm" variant="ghost" className="gap-1.5">
                      <IconEye size={15} />
                      <span>Discreta</span>
                    </Button>
                    <Button size="sm" variant="destructive" className="gap-1.5">
                      <IconTrash size={15} />
                      <span>Excluir</span>
                    </Button>
                  </div>

                  <CodeSnippetBlock
                    title="<Button />"
                    code={CODE_SNIPPETS.buttonsOnly}
                  />
                </CardContent>
              </Card>
            </div>
          )}

          {/* 8. SEÇÃO: MENUS DE AÇÃO */}
          {activeSection.id === "menus-acao" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Menu Kebab (&lt;ActionMenu /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex items-center gap-4 rounded-lg border border-border bg-muted/20 p-4">
                    <ActionMenu title="Ações">
                      <ActionMenuItem
                        icon={<IconEye size={14} />}
                        label="Visualizar"
                        onClick={() => setLastActionFeedback("Visualizar")}
                      />
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        label="Editar"
                        onClick={() => setLastActionFeedback("Editar")}
                      />
                      <ActionMenuItem
                        icon={<IconPaperclip size={14} />}
                        label="Anexos"
                        onClick={() => setLastActionFeedback("Anexos")}
                      />
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        label="Excluir"
                        variant="danger"
                        onClick={() => setLastActionFeedback("Excluir")}
                      />
                    </ActionMenu>

                    {lastActionFeedback && (
                      <span className="text-xs text-primary font-medium">
                        {lastActionFeedback}
                      </span>
                    )}
                  </div>
                </CardContent>
              </Card>

              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Menu de Seta (&lt;ChevronActionMenu /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                    <div className="group relative rounded-lg border border-border bg-card p-3.5 pr-9">
                      <ChevronActionMenu
                        title="Opções do cartão"
                        triggerTestId="demo-chevron-default"
                        onOpenChange={() => {}}
                      >
                        <ActionMenuItem
                          icon={<IconArrowBackUp size={14} />}
                          label="Responder"
                          onClick={() => setLastActionFeedback("Responder")}
                        />
                        <ActionMenuItem
                          icon={<IconArrowForwardUp size={14} />}
                          label="Encaminhar"
                          onClick={() => setLastActionFeedback("Encaminhar")}
                        />
                        <ActionMenuItem
                          icon={<IconDownload size={14} />}
                          label="Baixar"
                          onClick={() => setLastActionFeedback("Baixar")}
                        />
                      </ChevronActionMenu>
                      <div className="text-xs font-semibold text-foreground">Cartão padrão</div>
                      <div className="mt-1 text-[11px] text-muted-foreground">
                        Hover (revealOnHover)
                      </div>
                    </div>

                    <div className="group relative h-24 overflow-hidden rounded-lg border border-border bg-white p-3.5 pr-9">
                      <ChevronActionMenu
                        title="Opções da mídia"
                        surface="media"
                        triggerTestId="demo-chevron-media"
                      >
                        <ActionMenuItem
                          icon={<IconArrowForwardUp size={14} />}
                          label="Encaminhar"
                          onClick={() => setLastActionFeedback("Encaminhar")}
                        />
                        <ActionMenuItem
                          icon={<IconDownload size={14} />}
                          label="Baixar"
                          onClick={() => setLastActionFeedback("Baixar")}
                        />
                        <ActionMenuItem
                          icon={<IconFolders size={14} />}
                          label="Arquivos"
                          onClick={() => setLastActionFeedback("Arquivos")}
                        />
                      </ChevronActionMenu>
                      <div className="text-xs font-semibold text-slate-900">Mídia / PDF</div>
                      <div className="mt-1 text-[11px] text-slate-600">
                        Contraste alto (surface="media")
                      </div>
                    </div>

                    <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-muted/20 p-3.5">
                      <div>
                        <div className="text-xs font-semibold text-foreground">Fixo inline</div>
                        <div className="mt-1 text-[11px] text-muted-foreground">
                          Sempre visível
                        </div>
                      </div>
                      <ChevronActionMenu
                        title="Opções fixas"
                        revealOnHover={false}
                        placement="inline"
                        triggerTestId="demo-chevron-inline"
                      >
                        <ActionMenuItem
                          icon={<IconEye size={14} />}
                          label="Visualizar"
                          onClick={() => setLastActionFeedback("Visualizar")}
                        />
                        <ActionMenuItem
                          icon={<IconDownload size={14} />}
                          label="Baixar"
                          onClick={() => setLastActionFeedback("Baixar")}
                        />
                      </ChevronActionMenu>
                    </div>
                  </div>

                  {lastActionFeedback && (
                    <div className="text-xs font-medium text-primary">
                      {lastActionFeedback}
                    </div>
                  )}

                  <CodeSnippetBlock
                    title="<ActionMenu />, <ChevronActionMenu /> e <ColumnSelector />"
                    code={CODE_SNIPPETS.actionMenus}
                  />
                </CardContent>
              </Card>

              <Card className="border-border">
                <CardHeader>
                  <div className="flex items-center justify-between gap-3">
                    <CardTitle className="text-sm font-bold">
                      Menu de Colunas (&lt;ColumnSelector /&gt;)
                    </CardTitle>
                    <ColumnSelector tableKey="design-menus-acao-demo" />
                  </div>
                </CardHeader>
                <CardContent>
                  <DataTableCard tableKey="design-menus-acao-demo">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                          <th className="w-12 px-3 py-2 text-center">Ações</th>
                          <th className="w-24 px-3 py-2">Código</th>
                          <th className="px-3 py-2">Título</th>
                          <th className="w-32 px-3 py-2">Responsável</th>
                          <th className="w-28 px-3 py-2">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        <tr>
                          <td className="px-3 py-2 text-center">
                            <ActionMenu title="Ações da linha">
                              <ActionMenuItem
                                icon={<IconEye size={14} />}
                                label="Visualizar"
                                onClick={() => setLastActionFeedback("Visualizar")}
                              />
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                label="Editar"
                                onClick={() => setLastActionFeedback("Editar")}
                              />
                            </ActionMenu>
                          </td>
                          <td className="px-3 py-2 font-mono font-semibold text-primary">
                            SF-101
                          </td>
                          <td className="px-3 py-2">Portal em tabelas</td>
                          <td className="px-3 py-2 text-muted-foreground">Ana</td>
                          <td className="px-3 py-2 text-muted-foreground">Ativo</td>
                        </tr>
                        <tr>
                          <td className="px-3 py-2 text-center">
                            <ActionMenu title="Ações da linha">
                              <ActionMenuItem
                                icon={<IconEye size={14} />}
                                label="Visualizar"
                                onClick={() => setLastActionFeedback("Visualizar")}
                              />
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                label="Editar"
                                onClick={() => setLastActionFeedback("Editar")}
                              />
                            </ActionMenu>
                          </td>
                          <td className="px-3 py-2 font-mono font-semibold text-primary">
                            SF-102
                          </td>
                          <td className="px-3 py-2">Filtro de colunas</td>
                          <td className="px-3 py-2 text-muted-foreground">Bruno</td>
                          <td className="px-3 py-2 text-muted-foreground">Ativo</td>
                        </tr>
                        <tr>
                          <td className="px-3 py-2 text-center">
                            <ActionMenu title="Ações da linha">
                              <ActionMenuItem
                                icon={<IconEye size={14} />}
                                label="Visualizar"
                                onClick={() => setLastActionFeedback("Visualizar")}
                              />
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                label="Editar"
                                onClick={() => setLastActionFeedback("Editar")}
                              />
                            </ActionMenu>
                          </td>
                          <td className="px-3 py-2 font-mono font-semibold text-primary">
                            SF-103
                          </td>
                          <td className="px-3 py-2">Ordem persistida</td>
                          <td className="px-3 py-2 text-muted-foreground">Carla</td>
                          <td className="px-3 py-2 text-muted-foreground">Revisão</td>
                        </tr>
                      </tbody>
                    </table>
                  </DataTableCard>
                </CardContent>
              </Card>
            </div>
          )}

          {/* 8. SEÇÃO: TOPOS DE PÁGINA & BARRA DE FILTROS */}
          {activeSection.id === "topos-filtros" && (
            <div className="space-y-5">
              {/* 1. Sub-Sidebar Contextual */}
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Sub-Sidebar (&lt;SecondarySidebar /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div
                    data-testid="demo-secondary-sidebar-frame"
                    className="flex flex-col sm:flex-row overflow-hidden rounded-lg border border-border bg-background"
                  >
                    <SecondarySidebar
                      title="Operações"
                      featureSlug="operacoes"
                      groups={DEMO_SUB_NAV_GROUPS}
                      activeSubId={demoSubNavActiveId}
                      onNavigate={(href) => {
                        const nextId = href.split("/").filter(Boolean).pop();
                        if (nextId) setDemoSubNavActiveId(nextId);
                      }}
                      searchPlaceholder="Filtrar seção..."
                      itemCounters={DEMO_SUB_NAV_COUNTERS}
                      storageKey="softforge_demo_secondary_sidebar_width"
                      className="!static !top-auto !h-72"
                    />
                    <div className="flex-1 p-4 flex flex-col justify-between gap-4 bg-card/40">
                      <div className="space-y-1.5">
                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                          <span>Operações</span>
                          <span>›</span>
                          <span className="font-semibold text-foreground">
                            {activeDemoSubNavItem.title}
                          </span>
                        </div>
                        <p className="text-xs text-muted-foreground">
                          {activeDemoSubNavItem.summary}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-[11px] text-muted-foreground">
                        <span className="font-mono">
                          ZONA 3 • 224px (180px–480px)
                        </span>
                        {DEMO_SUB_NAV_COUNTERS[activeDemoSubNavItem.id] ? (
                          <span className="font-mono font-semibold text-primary tabular-nums">
                            {DEMO_SUB_NAV_COUNTERS[activeDemoSubNavItem.id].count} registros
                          </span>
                        ) : (
                          <span className="font-mono">/{activeDemoSubNavItem.id}</span>
                        )}
                      </div>
                    </div>
                  </div>

                  <CodeSnippetBlock
                    title="FEATURE_META.subNav"
                    code={CODE_SNIPPETS.secondarySidebarSpec}
                  />
                </CardContent>
              </Card>

              {/* 2. Topos de Página & KPIs */}
              <Card className="border-border">
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <CardTitle className="text-sm font-bold">
                      Topos de Página & KPIs (&lt;PageHeader /&gt; • &lt;ListingHeader /&gt; • &lt;KpiGrid /&gt;)
                    </CardTitle>
                    <div className="inline-flex h-8 items-center gap-0.5 rounded-md border border-border/60 bg-muted/50 p-0.5">
                      <button
                        type="button"
                        aria-pressed={demoHeaderVariant === "listing"}
                        onClick={() => setDemoHeaderVariant("listing")}
                        className={`h-full rounded px-2.5 text-xs font-semibold transition-all ${
                          demoHeaderVariant === "listing"
                            ? "border border-border bg-background text-primary shadow-2xs"
                            : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        Listagem
                      </button>
                      <button
                        type="button"
                        aria-pressed={demoHeaderVariant === "detail"}
                        onClick={() => setDemoHeaderVariant("detail")}
                        className={`h-full rounded px-2.5 text-xs font-semibold transition-all ${
                          demoHeaderVariant === "detail"
                            ? "border border-border bg-background text-primary shadow-2xs"
                            : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        Página Interna
                      </button>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div
                    data-testid="demo-shell-header-frame"
                    className="overflow-hidden rounded-lg border border-border bg-background"
                  >
                    {/* ZONA 2.1 — Topbar Global (48px) */}
                    <div className="flex h-12 items-center justify-between gap-3 border-b border-border bg-card/95 px-4">
                      <div className="flex items-center gap-2.5 min-w-0 text-xs sm:text-sm">
                        <IconLayoutSidebarLeftCollapse
                          size={16}
                          className="shrink-0 text-muted-foreground"
                        />
                        <nav
                          aria-label="Breadcrumb de exemplo"
                          className="flex items-center gap-1.5 truncate"
                        >
                          <span className="text-muted-foreground">Operações</span>
                          <span className="text-muted-foreground">/</span>
                          {demoHeaderVariant === "listing" ? (
                            <span className="font-semibold text-foreground truncate">
                              Ordens de Serviço
                            </span>
                          ) : (
                            <>
                              <span className="text-muted-foreground">Ordens de Serviço</span>
                              <span className="text-muted-foreground">/</span>
                              <span className="font-semibold text-foreground truncate">
                                OS #0104
                              </span>
                            </>
                          )}
                        </nav>
                      </div>
                      <div className="flex items-center gap-2.5 shrink-0 text-muted-foreground">
                        <span className="hidden sm:inline font-mono text-[11px]">
                          ZONA 2.1 • 48px
                        </span>
                        <IconGridDots size={16} />
                      </div>
                    </div>

                    {/* ZONA 2.2 — Barra de Abas (38px) + Hambúrguer Canônico */}
                    <div className="flex h-[38px] items-stretch justify-between border-b border-border bg-muted/20">
                      <div className="flex items-stretch min-w-0">
                        <div className="flex items-center border-r border-border px-3 text-xs text-muted-foreground">
                          Início
                        </div>
                        <div className="flex items-center border-r border-border border-t-2 border-t-primary bg-card px-3 text-xs font-semibold text-foreground">
                          {demoHeaderVariant === "listing" ? "Ordens de Serviço" : "OS #0104"}
                        </div>
                      </div>
                      <div
                        title="ZONA 2.2 • Menu Hambúrguer do Drawer"
                        className="flex h-full w-10 shrink-0 items-center justify-center border-l border-border text-muted-foreground"
                      >
                        <IconMenu2 size={15} />
                      </div>
                    </div>

                    {/* ZONA 4 — Área Útil */}
                    <div className="space-y-3.5 p-4">
                      {demoHeaderVariant === "listing" ? (
                        <>
                          <ListingHeader
                            title="Ordens de Serviço"
                            subtitle="Controle operacional em campo"
                            hideSliceSettings
                            actions={
                              <Button
                                size="sm"
                                variant="outline"
                                className="h-8 gap-1.5 text-xs"
                                onClick={() => setLastActionFeedback("Exportar")}
                              >
                                <IconDownload size={14} />
                                <span>Exportar</span>
                              </Button>
                            }
                            primaryActionLabel="Nova"
                            onPrimaryAction={() => setLastActionFeedback("Nova")}
                          />
                          <KpiGrid cols={4}>
                            <KpiCard
                              label="Total"
                              value="42"
                              subtitle="Ordens registradas"
                              icon={<IconFolders size={18} />}
                            />
                            <KpiCard
                              label="Ativas"
                              value="34"
                              subtitle="Em execução"
                              variant="success"
                              icon={<IconCheck size={18} />}
                            />
                            <KpiCard
                              label="Pendentes"
                              value="6"
                              subtitle="Aguardando aceite"
                              variant="warning"
                              icon={<IconCalendar size={18} />}
                            />
                            <KpiCard
                              label="Críticas"
                              value="2"
                              subtitle="SLA em atenção"
                              variant="danger"
                              icon={<IconAlertTriangle size={18} />}
                            />
                          </KpiGrid>
                        </>
                      ) : (
                        <>
                          <PageHeader
                            title="OS #0104"
                            subtitle="Implantação de enlace óptico"
                            hideSliceSettings
                          />
                          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card px-3.5 py-2.5 text-xs">
                            <span className="font-medium text-foreground">
                              SF-2026-0104 • Implantação de Enlace Óptico Subterrâneo
                            </span>
                            <span className="font-mono text-[11px] text-muted-foreground">
                              ZONA 4.1 • 0px
                            </span>
                          </div>
                        </>
                      )}
                    </div>
                  </div>

                  <CodeSnippetBlock
                    title="<ListingHeader />, <PageHeader /> e <KpiGrid />"
                    code={CODE_SNIPPETS.pageHeaderAndKpis}
                  />
                </CardContent>
              </Card>

              {/* 3. Barra de Filtros Compacta (32px / h-8) */}
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Barra de Filtros Compacta (&lt;ListingFilters /&gt; • 32px)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div data-testid="demo-listing-filters-section" className="space-y-3">
                    <ListingFilters
                      tabs={[
                        { id: "all", label: "Todas", count: SAMPLE_ROWS.length },
                        { id: "active", label: "Ativas", count: 1 },
                        { id: "pending", label: "Pendentes", count: 1 },
                        { id: "critical", label: "Críticas", count: 1 },
                      ]}
                      activeTab={tableTab}
                      onTabChange={setTableTab}
                      searchValue={tableSearch}
                      onSearchChange={setTableSearch}
                      searchPlaceholder="Buscar..."
                      rightSlot={
                        <SearchableSelect
                          options={SAMPLE_CITY_FILTER_OPTIONS}
                          value={toposCityFilter}
                          onChange={setToposCityFilter}
                          placeholder="Cidade..."
                          searchPlaceholder="Filtrar cidade..."
                          triggerClassName="h-8"
                          className="w-full sm:w-44"
                        />
                      }
                      viewMode={demoViewMode}
                      onViewModeChange={setDemoViewMode}
                      tableKey="design-topos-listing-demo"
                      kebabMenu={
                        <ActionMenu align="right" title="Ações">
                          <ActionMenuItem
                            icon={<IconDownload size={14} />}
                            label="Exportar"
                            onClick={() => setLastActionFeedback("Exportar")}
                          />
                          <ActionMenuItem
                            icon={<IconFileText size={14} />}
                            label="Relatório"
                            onClick={() => setLastActionFeedback("Relatório")}
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconRefresh size={14} />}
                            label="Atualizar"
                            onClick={() => setLastActionFeedback("Atualizar")}
                          />
                        </ActionMenu>
                      }
                    />

                    {toposFilteredRows.length === 0 ? (
                      <div className="rounded-lg border border-border bg-card">
                        <EmptyState
                          title="Nenhum registro"
                          actionLabel="Limpar"
                          onAction={() => {
                            setTableTab("all");
                            setTableSearch("");
                            setToposCityFilter("");
                          }}
                        />
                      </div>
                    ) : demoViewMode === "list" ? (
                      <DataTableCard tableKey="design-topos-listing-demo">
                        <table className="w-full text-left text-xs border-collapse">
                          <thead>
                            <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                              <th className="w-12 min-w-12 max-w-12 px-2 py-2 text-center">
                                Ações
                              </th>
                              <th className="px-3 py-2">Protocolo</th>
                              <th className="px-3 py-2">Descrição</th>
                              <th className="px-3 py-2">Cidade</th>
                              <th className="px-3 py-2">Data</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border">
                            {toposFilteredRows.map((row) => (
                              <tr key={row.id}>
                                <td className="w-12 min-w-12 max-w-12 px-2 py-2 text-center">
                                  <ActionMenu title="Ações da linha">
                                    <ActionMenuItem
                                      icon={<IconEye size={14} />}
                                      label="Visualizar"
                                      onClick={() => setLastActionFeedback("Visualizar")}
                                    />
                                    <ActionMenuItem
                                      icon={<IconEdit size={14} />}
                                      label="Editar"
                                      onClick={() => setLastActionFeedback("Editar")}
                                    />
                                  </ActionMenu>
                                </td>
                                <td className="px-3 py-2 font-mono font-semibold text-primary">
                                  {row.protocol}
                                </td>
                                <td className="px-3 py-2 font-medium text-foreground">
                                  {row.title}
                                </td>
                                <td className="px-3 py-2 text-muted-foreground">{row.city}</td>
                                <td className="px-3 py-2 font-mono text-muted-foreground">
                                  {row.date}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </DataTableCard>
                    ) : (
                      <div
                        data-testid="demo-listing-grid-preview"
                        className="grid grid-cols-1 gap-3 sm:grid-cols-3"
                      >
                        {toposFilteredRows.map((row) => (
                          <div
                            key={row.id}
                            className="rounded-lg border border-border bg-card p-3.5 space-y-1.5 shadow-2xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono text-xs font-semibold text-primary">
                                {row.protocol}
                              </span>
                              <span className="font-mono text-[11px] text-muted-foreground">
                                {row.date}
                              </span>
                            </div>
                            <p className="text-xs font-medium text-foreground line-clamp-2">
                              {row.title}
                            </p>
                            <p className="text-[11px] text-muted-foreground">{row.city}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <CodeSnippetBlock
                    title="<ListingFilters /> e <DataTableCard />"
                    code={CODE_SNIPPETS.listingTemplate}
                  />
                </CardContent>
              </Card>

              {/* 4. Barra de Filtros por Período (36px / h-9) */}
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Barra de Filtros por Período (&lt;PeriodListingFilters /&gt; • 36px)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <PeriodListingFilters
                    period={periodDemo}
                    onPeriodChange={setPeriodDemo}
                    searchValue={periodSearchDemo}
                    onSearchChange={setPeriodSearchDemo}
                    searchPlaceholder="Pesquisar protocolo ou descrição..."
                    primaryFilterSlot={
                      <div className="flex flex-col gap-1 min-w-[190px]">
                        <label className="text-xs font-normal text-muted-foreground">
                          Cidade
                        </label>
                        <SearchableSelect
                          options={SAMPLE_CITY_FILTER_OPTIONS}
                          value={periodCityDemo === "all" ? "" : periodCityDemo}
                          onChange={(val) => setPeriodCityDemo(val || "all")}
                          placeholder="Todas as cidades"
                          searchPlaceholder="Filtrar cidade..."
                        />
                      </div>
                    }
                    hasMoreFiltersActive={periodStatusDemo !== "all"}
                    onClearAllFilters={() => {
                      setPeriodCityDemo("all");
                      setPeriodStatusDemo("all");
                      setPeriodSearchDemo("");
                    }}
                    chips={periodDemoChips}
                    tableKey="design-topos-period-demo"
                    moreFiltersContent={
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Status Operacional
                        </label>
                        <select
                          value={periodStatusDemo}
                          onChange={(e) => setPeriodStatusDemo(e.target.value)}
                          className="w-full h-8 px-2.5 text-xs font-medium rounded-lg border border-input bg-background text-foreground focus:outline-none focus:border-primary"
                        >
                          <option value="all">Todos</option>
                          <option value="active">Ativo</option>
                          <option value="pending">Pendente</option>
                          <option value="critical">Crítico</option>
                        </select>
                      </div>
                    }
                    totals={[
                      {
                        key: "active",
                        label: "Ativos",
                        value: periodShowcaseRows.filter((r) => r.status === "active").length,
                        valueClassName: "text-emerald-600 dark:text-emerald-400",
                        active: periodStatusDemo === "active",
                        onClick: () =>
                          setPeriodStatusDemo((prev) => (prev === "active" ? "all" : "active")),
                      },
                      {
                        key: "pending",
                        label: "Pendentes",
                        value: periodShowcaseRows.filter((r) => r.status === "pending").length,
                        valueClassName: "text-amber-600 dark:text-amber-400",
                        active: periodStatusDemo === "pending",
                        onClick: () =>
                          setPeriodStatusDemo((prev) =>
                            prev === "pending" ? "all" : "pending"
                          ),
                      },
                      {
                        key: "critical",
                        label: "Críticos",
                        value: periodShowcaseRows.filter((r) => r.status === "critical").length,
                        valueClassName: "text-rose-600 dark:text-rose-400",
                        active: periodStatusDemo === "critical",
                        onClick: () =>
                          setPeriodStatusDemo((prev) =>
                            prev === "critical" ? "all" : "critical"
                          ),
                      },
                      {
                        key: "period-total",
                        label: "Total no período",
                        value: periodShowcaseRows.length,
                        highlight: true,
                        tooltip: "Total de registros filtrados no período selecionado.",
                      },
                    ]}
                  />

                  <DataTableCard tableKey="design-topos-period-demo">
                    {periodShowcaseRows.length === 0 ? (
                      <EmptyState
                        title="Nenhum registro"
                        actionLabel="Limpar"
                        onAction={() => {
                          setPeriodDemo("2026-10");
                          setPeriodCityDemo("all");
                          setPeriodStatusDemo("all");
                          setPeriodSearchDemo("");
                        }}
                      />
                    ) : (
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                            <th className="w-12 min-w-12 max-w-12 px-2 py-2 text-center">
                              Ações
                            </th>
                            <th className="px-3 py-2">Protocolo</th>
                            <th className="px-3 py-2">Descrição</th>
                            <th className="px-3 py-2">Cidade</th>
                            <th className="px-3 py-2">Data</th>
                            <th className="px-3 py-2 text-right">Valor</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border">
                          {periodShowcaseRows.map((row) => (
                            <tr key={row.id}>
                              <td className="w-12 min-w-12 max-w-12 px-2 py-2 text-center">
                                <ActionMenu title="Ações da linha">
                                  <ActionMenuItem
                                    icon={<IconEye size={14} />}
                                    label="Visualizar"
                                    onClick={() => setLastActionFeedback("Visualizar")}
                                  />
                                  <ActionMenuItem
                                    icon={<IconEdit size={14} />}
                                    label="Editar"
                                    onClick={() => setLastActionFeedback("Editar")}
                                  />
                                </ActionMenu>
                              </td>
                              <td className="px-3 py-2 font-mono font-semibold text-primary">
                                {row.protocol}
                              </td>
                              <td className="px-3 py-2 font-medium text-foreground">
                                {row.title}
                              </td>
                              <td className="px-3 py-2 text-muted-foreground">{row.city}</td>
                              <td className="px-3 py-2 font-mono text-muted-foreground">
                                {row.date}
                              </td>
                              <td className="px-3 py-2 font-mono font-semibold text-right text-foreground">
                                {row.amount}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </DataTableCard>

                  <CodeSnippetBlock
                    title="Exemplo de Uso — <PeriodListingFilters /> (Listagens com Período & Totalizadores)"
                    code={CODE_SNIPPETS.periodListingTemplate}
                  />
                </CardContent>
              </Card>

              {/* 5. Menu de Página & Tela Cheia */}
              <Card className="border-border">
                <CardHeader>
                  <div className="flex items-center justify-between gap-3">
                    <CardTitle className="text-sm font-bold">
                      Tela Cheia (&lt;PageFullscreenMenu /&gt;)
                    </CardTitle>
                    <PageFullscreenMenu
                      enableFullscreen
                      menuItems={
                        <ActionMenuItem
                          icon={<IconDownload size={14} />}
                          label="Exportar"
                          onClick={() => setLastActionFeedback("Exportar")}
                        />
                      }
                    />
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/20 px-3.5 py-2.5 text-xs text-muted-foreground">
                    <span>
                      Tela Cheia (100vw × 100vh • Esc) • Copiar link • Abrir em nova aba
                    </span>
                    {lastActionFeedback && (
                      <span className="font-medium text-primary">{lastActionFeedback}</span>
                    )}
                  </div>

                  <CodeSnippetBlock
                    title="<PageFullscreenMenu enableFullscreen />"
                    code={CODE_SNIPPETS.pageFullscreenMenu}
                  />
                </CardContent>
              </Card>
            </div>
          )}

          {/* 9. SEÇÃO: TABELAS & GRIDS CANÔNICAS */}
          {activeSection.id === "tabelas-grids" && (
            <div className="space-y-5">
              <div className="flex justify-end">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setShowEmptyDemo((prev) => !prev)}
                  className="h-8 text-xs"
                >
                  {showEmptyDemo ? "Mostrar Dados" : "Estado Vazio"}
                </Button>
              </div>

              <ListingFilters
                tabs={[
                  { id: "all", label: "Todos", count: SAMPLE_ROWS.length },
                  { id: "active", label: "Ativos", count: 1 },
                  { id: "pending", label: "Pendentes", count: 1 },
                  { id: "critical", label: "Críticos", count: 1 },
                ]}
                activeTab={tableTab}
                onTabChange={setTableTab}
                searchValue={tableSearch}
                onSearchChange={setTableSearch}
                searchPlaceholder="Filtrar..."
                tableKey="design-tabelas-grids-demo"
              />

              <DataTableCard
                tableKey="design-tabelas-grids-demo"
                pagination={{
                  page: 1,
                  pageSize: 10,
                  totalItems: filteredTableRows.length,
                  onPageChange: () => undefined,
                }}
              >
                {filteredTableRows.length === 0 ? (
                  <EmptyState
                    title="Nenhum registro"
                    actionLabel="Restaurar"
                    onAction={() => {
                      setShowEmptyDemo(false);
                      setTableTab("all");
                      setTableSearch("");
                    }}
                  />
                ) : (
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                        <th className="w-12 min-w-12 max-w-12 px-2 py-2.5 text-center">
                          Ações
                        </th>
                        <th className="px-3 py-2.5">Protocolo</th>
                        <th className="w-20 px-3 py-2.5 text-right pr-3">LPU</th>
                        <th className="px-3 py-2.5">Descrição</th>
                        <th className="px-3 py-2.5">Cidade</th>
                        <th className="px-3 py-2.5">Data</th>
                        <th className="px-3 py-2.5 text-right">Valor</th>
                        <th className="px-3 py-2.5">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {filteredTableRows.map((row, idx) => {
                        const isRowActive = activeRowId === row.id;
                        return (
                          <tr
                            key={row.id}
                            className={`transition-colors ${
                              isRowActive
                                ? "bg-amber-100/80 dark:bg-amber-950/40"
                                : idx % 2 === 1
                                ? "bg-muted/20 hover:bg-muted/50"
                                : "bg-card hover:bg-muted/50"
                            }`}
                          >
                            <td className="w-12 min-w-12 max-w-12 px-2 py-2 text-center align-middle">
                              <ActionMenu
                                onOpenChange={(open) =>
                                  setActiveRowId(open ? row.id : null)
                                }
                              >
                                <ActionMenuItem
                                  icon={<IconEye size={14} />}
                                  label="Visualizar"
                                />
                                <ActionMenuItem
                                  icon={<IconEdit size={14} />}
                                  label="Editar"
                                />
                                <ActionMenuSeparator />
                                <ActionMenuItem
                                  icon={<IconTrash size={14} />}
                                  label="Excluir"
                                  variant="danger"
                                />
                              </ActionMenu>
                            </td>
                            <td className="px-3 py-2.5 font-mono font-semibold text-foreground">
                              {row.protocol}
                            </td>
                            <td className="w-20 px-3 py-2.5 text-right pr-3 font-mono font-bold text-primary">
                              {row.lpu}
                            </td>
                            <td className="px-3 py-2.5 font-medium text-foreground">
                              {row.title}
                            </td>
                            <td className="px-3 py-2.5 text-muted-foreground">
                              {row.city}
                            </td>
                            <td className="px-3 py-2.5 font-mono text-muted-foreground">
                              {row.date}
                            </td>
                            <td className="px-3 py-2.5 font-mono font-semibold text-right text-foreground">
                              {row.amount}
                            </td>
                            <td className="px-3 py-2.5">
                              {row.status === "active" && (
                                <StatusBadge variant="success" dot>
                                  Ativo
                                </StatusBadge>
                              )}
                              {row.status === "pending" && (
                                <StatusBadge variant="warning" dot>
                                  Pendente
                                </StatusBadge>
                              )}
                              {row.status === "critical" && (
                                <StatusBadge variant="danger" dot>
                                  Crítico
                                </StatusBadge>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </DataTableCard>
            </div>
          )}

          {/* 10. SEÇÃO: CARDS, ALERTAS & MODAIS */}
          {activeSection.id === "modais-feedback" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Alertas & Modais (&lt;Modal /&gt;)
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex items-start gap-2.5 rounded-lg border border-sky-500/25 bg-sky-500/10 p-3 text-xs text-sky-800 dark:text-sky-300">
                    <IconInfoCircle size={16} className="shrink-0 mt-0.5" />
                    <div>
                      <strong>Nota:</strong> Os tokens visuais do workspace são aplicados via CSS.
                    </div>
                  </div>

                  <div className="flex items-start gap-2.5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-300">
                    <IconAlertTriangle size={16} className="shrink-0 mt-0.5" />
                    <div>
                      <strong>Atenção:</strong> Verifique o vínculo antes de substituir um arquivo.
                    </div>
                  </div>

                  <div className="pt-2 flex flex-wrap items-center gap-2.5">
                    <Button size="sm" variant="outline" onClick={() => setDemoModalOpen(true)}>
                      Modal Padrão
                    </Button>
                    <Button size="sm" onClick={() => setDemoFullscreenModalOpen(true)}>
                      Modal Tela Cheia
                    </Button>
                  </div>
                </CardContent>
              </Card>

              <Modal
                open={demoModalOpen}
                onClose={() => setDemoModalOpen(false)}
                size="md"
                icon={<IconSparkles size={16} />}
                title="Confirmação"
                footer={
                  <div className="flex w-full justify-end gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setDemoModalOpen(false)}
                    >
                      Cancelar
                    </Button>
                    <Button size="sm" onClick={() => setDemoModalOpen(false)}>
                      Confirmar
                    </Button>
                  </div>
                }
              >
                <p className="text-muted-foreground">
                  Raio de borda <code>{currentRadius}</code> e cor primária <code>{currentPrimaryColor}</code>.
                </p>
              </Modal>

              <Modal
                open={demoFullscreenModalOpen}
                onClose={() => setDemoFullscreenModalOpen(false)}
                size="full"
                allowFullscreenToggle
                icon={<IconLayout size={18} />}
                title="Conferência de Materiais"
                subHeader={
                  <div className="text-xs font-mono font-semibold text-primary">
                    2 itens
                  </div>
                }
                bodyClassName="p-0"
                footer={
                  <>
                    <span className="text-xs text-muted-foreground">2 itens</span>
                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setDemoFullscreenModalOpen(false)}
                      >
                        Fechar
                      </Button>
                      <Button size="sm" onClick={() => setDemoFullscreenModalOpen(false)}>
                        Salvar
                      </Button>
                    </div>
                  </>
                }
              >
                <table className="w-full text-xs border-collapse sf-canonical-table">
                  <thead className="sticky top-0 z-10 bg-muted/95 backdrop-blur border-b border-border text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="py-2.5 px-4 text-left w-28 whitespace-nowrap">Código</th>
                      <th className="py-2.5 px-4 text-left whitespace-nowrap">Material</th>
                      <th className="py-2.5 px-4 text-right w-36 whitespace-nowrap">Saldo Sistema</th>
                      <th className="py-2.5 px-4 text-right w-36 whitespace-nowrap">Contagem Física</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    <tr className="hover:bg-muted/40">
                      <td className="py-2.5 px-4 font-mono font-semibold text-primary whitespace-nowrap">MAT-00104</td>
                      <td className="py-2.5 px-4 font-medium text-foreground whitespace-nowrap">
                        CABO ÓPTICO DIELÉTRICO AUTO-SUSTENTADO CFOA-SM-AS80-G 36 FIBRAS VÃO 80M ABNT
                      </td>
                      <td className="py-2.5 px-4 text-right font-mono whitespace-nowrap">1.250,00</td>
                      <td className="py-2.5 px-4 text-right font-mono font-semibold whitespace-nowrap">1.250,00</td>
                    </tr>
                    <tr className="hover:bg-muted/40">
                      <td className="py-2.5 px-4 font-mono font-semibold text-primary whitespace-nowrap">MAT-00219</td>
                      <td className="py-2.5 px-4 font-medium text-foreground whitespace-nowrap">
                        CAIXA DE EMENDA ÓPTICA SUBTERRÂNEA SELADA MECÂNICA 144FO COM BANDEJAS DE FUSÃO
                      </td>
                      <td className="py-2.5 px-4 text-right font-mono whitespace-nowrap">48,00</td>
                      <td className="py-2.5 px-4 text-right font-mono font-semibold whitespace-nowrap">48,00</td>
                    </tr>
                  </tbody>
                </table>
              </Modal>
            </div>
          )}

          {/* 10.5. SEÇÃO: FEED DE CHAT & MENSAGENS */}
          {activeSection.id === "feed-chat" && (
            <div className="space-y-5">
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
                <div className="lg:col-span-2 flex flex-col h-[440px] rounded-lg border border-border overflow-hidden bg-background shadow-2xs">
                  <div className="h-12 border-b border-border bg-card px-4 flex items-center justify-between gap-2 shrink-0">
                    <span className="text-xs font-semibold text-foreground">
                      Demonstração (&lt;ChatFeed /&gt; + &lt;ChatComposer /&gt;)
                    </span>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        const nowIso = new Date().toISOString();
                        setDemoChatMessages((prev) => [
                          ...prev,
                          {
                            id: `demo-chat-sim-${prev.length + 1}`,
                            role: "assistant",
                            content: "Nova resposta adicionada respeitando a escala `--sf-chat-font-size`.",
                            created_at: nowIso,
                            meta: "OpenRouter · gpt-4o-mini · 80ms",
                          },
                        ]);
                      }}
                      className="h-7 text-xs"
                    >
                      Simular Resposta
                    </Button>
                  </div>

                  <ChatFeed
                    ref={demoChatFeedRef}
                    scrollKey="design-system-demo"
                    followTrigger={demoChatMessages.length}
                  >
                    {demoChatMessages.map((msg, idx) => {
                      const isUser = msg.role === "user";
                      const dayKey = getMessageLocalDayKey(msg.created_at);
                      const prevDayKey =
                        idx > 0
                          ? getMessageLocalDayKey(demoChatMessages[idx - 1].created_at)
                          : "";
                      const showDateDivider = Boolean(dayKey && dayKey !== prevDayKey);

                      return (
                        <React.Fragment key={msg.id}>
                          {showDateDivider && <ChatDateDivider isoDate={msg.created_at} />}
                          <ChatFeedBubble
                            messageId={msg.id}
                            surface={isUser ? "outbound" : "inbound"}
                            timestamp={msg.created_at}
                            firstDayMessageId={
                              dayKey ? demoChatFirstByDay.get(dayKey) : undefined
                            }
                            onJumpToFirstOfDay={(id) =>
                              demoChatFeedRef.current?.jumpToMessage(id)
                            }
                            footerLeft={
                              msg.meta ? (
                                <span className="font-mono">{msg.meta}</span>
                              ) : undefined
                            }
                          >
                            <MarkdownRenderer content={msg.content} variant="default" />
                          </ChatFeedBubble>
                        </React.Fragment>
                      );
                    })}
                  </ChatFeed>

                  <ChatComposer
                    entityKey="design-system-demo"
                    placeholder="Escreva uma mensagem de teste... (Enter envia, Shift+Enter quebra linha)"
                    onSend={(text) => {
                      const nowIso = new Date().toISOString();
                      setDemoChatMessages((prev) => [
                        ...prev,
                        {
                          id: `demo-chat-user-${prev.length + 1}`,
                          role: "user",
                          content: text,
                          created_at: nowIso,
                        },
                      ]);
                    }}
                  />
                </div>

                <div className="rounded-lg border border-border bg-card p-3.5">
                  <ChatFontAccessibilityControl description="Ajuste compartilhado entre Chat IA, Inbox e Grupos." />
                </div>
              </div>

              <CodeSnippetBlock
                title="Exemplo de Uso — <ChatFeed /> + <ChatComposer />"
                code={CODE_SNIPPETS.chatFeedTemplate}
              />
            </div>
          )}

          {/* PLAYGROUND E REGISTRO CENTRAL (ADR-0024 FASE 2) */}
          {activeSection.id === "playground" && <ComponentPlaygroundPanel />}

          {/* RAIO-X AST E PADRONIZAÇÃO (ADR-0024 FASE 2) */}
          {activeSection.id === "raio-x" && <DesignXrayPanel />}

          {/* PALCO VISUAL GRID 12 E BLUEPRINTS (ADR-0024 FASE 3) */}
          {activeSection.id === "palco" && <VisualStageBuilder />}

          {/* 11. SEÇÃO: INVENTÁRIO DE FATIAS & ROTAS */}
          {activeSection.id === "inventario-telas" && (
            <div className="space-y-4">
              <DataTableCard
                pagination={{
                  page: 1,
                  pageSize: 20,
                  totalItems: registeredFeatures.length,
                }}
              >
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                      <th className="px-3 py-2.5">Ordem</th>
                      <th className="px-3 py-2.5">Módulo</th>
                      <th className="px-3 py-2.5">ID da Fatia</th>
                      <th className="px-3 py-2.5">Slug Canônico</th>
                      <th className="px-3 py-2.5">Aliases Aceitos</th>
                      <th className="px-3 py-2.5">Categoria</th>
                      <th className="px-3 py-2.5 text-right">Navegar</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {registeredFeatures.map((feat, idx) => {
                      const FeatIcon = feat.icon;
                      return (
                        <tr
                          key={feat.id}
                          className={
                            idx % 2 === 1
                              ? "bg-muted/20 hover:bg-muted/50"
                              : "bg-card hover:bg-muted/50"
                          }
                        >
                          <td className="px-3 py-2.5 font-mono text-muted-foreground">
                            {feat.order}
                          </td>
                          <td className="px-3 py-2.5 font-semibold text-foreground">
                            <div className="flex items-center gap-2">
                              <FeatIcon size={16} className="text-primary shrink-0" />
                              <span>{feat.label}</span>
                            </div>
                          </td>
                          <td className="px-3 py-2.5 font-mono text-muted-foreground">
                            {feat.id}
                          </td>
                          <td className="px-3 py-2.5">
                            <code className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-primary">
                              /{feat.slug}
                            </code>
                          </td>
                          <td className="px-3 py-2.5 font-mono text-[11px] text-muted-foreground">
                            {feat.aliases && feat.aliases.length > 0
                              ? feat.aliases.map((a) => `/${a}`).join(", ")
                              : "—"}
                          </td>
                          <td className="px-3 py-2.5">
                            {feat.category === "core" ? (
                              <span className="font-mono text-[11px] font-semibold text-primary">
                                Core
                              </span>
                            ) : (
                              <span className="font-mono text-[11px] text-muted-foreground">
                                Addon
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => navigate(getFeatureBasePath(feat))}
                              className="h-7 px-2.5 text-[11px] gap-1"
                            >
                              <span>Abrir</span>
                              <IconExternalLink size={12} />
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </DataTableCard>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default DesignSystemView;
