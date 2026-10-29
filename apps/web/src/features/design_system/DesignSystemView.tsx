import React, { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { StatusBadge } from "@/components/ui/status-badge";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { ListingFilters, ListingHeader, PageHeader } from "@/components/ui/page-header";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import { getRegisteredFeatures, type FeatureMetadata } from "@/features/registry";
import { useAuth } from "@/features/auth/AuthContext";
import { useRouter } from "@/core/router";
import { useTheme } from "@/core/theme";
import {
  CODE_SNIPPETS,
  DESIGN_MD_RAW,
  DESIGN_SECTIONS,
  DESIGN_SUB_NAV,
  type DesignSectionMeta,
} from "./designSpec";
import {
  IconAlertTriangle,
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
  IconX,
} from "@tabler/icons-react";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "design_system",
  slug: "design-system",
  aliases: ["design", "design_system", "design-md", "ui"],
  label: "Design.md & UI",
  icon: IconLayout,
  category: "core",
  order: 115,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar componente ou regra...",
  subNav: DESIGN_SUB_NAV,
};

const ICON_SHOWCASE = [
  { name: "IconFolders", Component: IconFolders, usage: "Projetos / Diretórios" },
  { name: "IconRobot", Component: IconRobot, usage: "Agentes & Tarefas de IA" },
  { name: "IconBrain", Component: IconBrain, usage: "Knowledge & RAG" },
  { name: "IconBrandWhatsapp", Component: IconBrandWhatsapp, usage: "WhatsApp Gateway" },
  { name: "IconCreditCard", Component: IconCreditCard, usage: "Billing & Pix" },
  { name: "IconShieldCheck", Component: IconShieldCheck, usage: "Auditoria & Segurança" },
  { name: "IconWebhook", Component: IconWebhook, usage: "Webhooks & Eventos" },
  { name: "IconKey", Component: IconKey, usage: "Chaves de API" },
  { name: "IconUsers", Component: IconUsers, usage: "Equipe & RBAC" },
  { name: "IconUserEdit", Component: IconUserEdit, usage: "Editar Perfil (/perfil)" },
  { name: "IconDatabase", Component: IconDatabase, usage: "Storage & Banco" },
  { name: "IconPalette", Component: IconPalette, usage: "Temas & Cores (/temas)" },
  { name: "IconLayout", Component: IconLayout, usage: "Design System (/design-system)" },
  { name: "IconGridDots", Component: IconGridDots, usage: "Menu de Apps (Ladrilho Topbar)" },
  {
    name: "IconLayoutSidebarLeftCollapse",
    Component: IconLayoutSidebarLeftCollapse,
    usage: "Recolher Sidebar / Sub-Sidebar",
  },
  {
    name: "IconLayoutSidebarLeftExpand",
    Component: IconLayoutSidebarLeftExpand,
    usage: "Expandir Sidebar / Sub-Sidebar",
  },
  { name: "IconChevronLeft", Component: IconChevronLeft, usage: "Seta Esquerda / Voltar" },
  { name: "IconChevronRight", Component: IconChevronRight, usage: "Seta Direita / Breadcrumb" },
  { name: "IconSearch", Component: IconSearch, usage: "Busca & Selects com Lupa" },
  { name: "IconFilter", Component: IconFilter, usage: "Filtros de Listagem" },
  { name: "IconPlus", Component: IconPlus, usage: "Ação Primária (+ Novo)" },
  { name: "IconEdit", Component: IconEdit, usage: "Editar Registro (Kebab)" },
  { name: "IconEye", Component: IconEye, usage: "Visualizar Detalhes (Kebab)" },
  { name: "IconTrash", Component: IconTrash, usage: "Excluir Registro (Kebab)" },
  { name: "IconUpload", Component: IconUpload, usage: "Upload de Arquivos" },
  { name: "IconDownload", Component: IconDownload, usage: "Download / Exportação" },
  { name: "IconPaperclip", Component: IconPaperclip, usage: "Anexos Polimórficos" },
  { name: "IconCalendar", Component: IconCalendar, usage: "Datas DD/MM/AAAA" },
  { name: "IconBell", Component: IconBell, usage: "Notificações" },
  { name: "IconSettings", Component: IconSettings, usage: "Configurações" },
];

const SAMPLE_CITIES: SearchableOption[] = [
  {
    value: "sp-capital",
    label: "São Paulo — SP",
    subtitle: "Regional Sudeste • Hub Principal",
  },
  {
    value: "bh-mg",
    label: "Belo Horizonte — MG",
    subtitle: "Regional Sudeste • Base Operacional",
  },
  {
    value: "curitiba-pr",
    label: "Curitiba — PR",
    subtitle: "Regional Sul • Fibra & Backbone",
  },
  {
    value: "recife-pe",
    label: "Recife — PE",
    subtitle: "Regional Nordeste • POP Atlântico",
  },
  {
    value: "goiania-go",
    label: "Goiânia — GO",
    subtitle: "Regional Centro-Oeste • Frotas & Campo",
  },
];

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
    city: "Belo Horizonte — MG",
    date: "24/10/2026",
    amount: "R$ 18.450,00",
    status: "active",
  },
  {
    id: "row-2",
    protocol: "SF-2026-0105",
    lpu: "2.55",
    title: "Vistoria Técnica e Certificação de POP",
    city: "São Paulo — SP",
    date: "23/10/2026",
    amount: "R$ 4.920,00",
    status: "pending",
  },
  {
    id: "row-3",
    protocol: "SF-2026-0106",
    lpu: "1.08",
    title: "Substituição de Retificadora de Energia -48V",
    city: "Curitiba — PR",
    date: "22/10/2026",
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

const renderInlineMarkdown = (text: string): React.ReactNode[] => {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={idx} className="font-semibold text-foreground">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={idx}
          className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-primary border border-border/60 break-words"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
};

const DesignMdDocumentBox: React.FC<{ title: string; markdown: string }> = ({
  title,
  markdown,
}) => {
  const [viewMode, setViewMode] = useState<"raw" | "formatted">("raw");
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(markdown);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const lines = useMemo(() => markdown.trim().split("\n"), [markdown]);

  return (
    <Card className="border-border shadow-2xs">
      <div className="flex items-center justify-between gap-2 flex-wrap border-b border-border bg-muted/40 px-4 py-2.5 rounded-t-lg">
        <div className="flex items-center gap-2 min-w-0">
          <IconFileText size={15} className="text-primary shrink-0" />
          <span className="font-mono text-xs font-semibold text-foreground break-words">
            {title}
          </span>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex items-center rounded-md border border-border bg-background p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setViewMode("raw")}
              className={`px-2.5 py-1 rounded transition-colors font-medium ${
                viewMode === "raw"
                  ? "bg-primary text-primary-foreground shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Fonte Markdown (DESIGN.md)
            </button>
            <button
              type="button"
              onClick={() => setViewMode("formatted")}
              className={`px-2.5 py-1 rounded transition-colors font-medium ${
                viewMode === "formatted"
                  ? "bg-primary text-primary-foreground shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Texto Formatado
            </button>
          </div>

          <Button
            size="sm"
            variant="outline"
            onClick={handleCopy}
            className="h-7 px-2.5 text-[11px] gap-1"
          >
            {copied ? (
              <>
                <IconCheck size={13} className="text-emerald-600" />
                <span className="text-emerald-600">Copiado!</span>
              </>
            ) : (
              <>
                <IconCopy size={13} />
                <span>Copiar Markdown</span>
              </>
            )}
          </Button>
        </div>
      </div>

      {viewMode === "raw" ? (
        <div className="p-4 bg-zinc-950 text-zinc-100 rounded-b-lg">
          <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed text-zinc-200">
            <code className="whitespace-pre-wrap break-words">{markdown}</code>
          </pre>
        </div>
      ) : (
        <CardContent className="p-5 space-y-2.5 text-xs leading-relaxed break-words">
          {lines.map((line, idx) => {
            const trimmed = line.trim();
            if (!trimmed) {
              return <div key={idx} className="h-1" />;
            }
            if (trimmed === "---") {
              return <hr key={idx} className="my-3 border-border" />;
            }
            if (trimmed.startsWith("# ")) {
              return (
                <h2
                  key={idx}
                  className="text-base font-bold text-foreground tracking-tight pb-1 border-b border-border"
                >
                  {renderInlineMarkdown(trimmed.slice(2))}
                </h2>
              );
            }
            if (trimmed.startsWith("## ")) {
              return (
                <h3
                  key={idx}
                  className="text-sm font-bold text-foreground pt-2"
                >
                  {renderInlineMarkdown(trimmed.slice(3))}
                </h3>
              );
            }
            if (trimmed.startsWith("> ")) {
              return (
                <div
                  key={idx}
                  className="border-l-2 border-primary bg-primary/5 px-3 py-1.5 text-xs text-muted-foreground rounded-r"
                >
                  {renderInlineMarkdown(trimmed.slice(2))}
                </div>
              );
            }
            const isSubBullet = line.startsWith("  - ") || line.startsWith("   - ");
            if (isSubBullet) {
              return (
                <div key={idx} className="pl-6 flex items-start gap-2 text-muted-foreground">
                  <span className="text-primary font-bold">◦</span>
                  <span className="flex-1 break-words">
                    {renderInlineMarkdown(trimmed.replace(/^-\s+/, ""))}
                  </span>
                </div>
              );
            }
            if (trimmed.startsWith("- ")) {
              return (
                <div key={idx} className="pl-2 flex items-start gap-2 text-muted-foreground">
                  <span className="text-primary font-bold">•</span>
                  <span className="flex-1 break-words">
                    {renderInlineMarkdown(trimmed.slice(2))}
                  </span>
                </div>
              );
            }
            if (/^\d+\.\s/.test(trimmed)) {
              const match = trimmed.match(/^(\d+\.)\s+(.*)$/);
              return (
                <div key={idx} className="pl-2 flex items-start gap-2 text-muted-foreground">
                  <span className="font-mono font-bold text-primary shrink-0">
                    {match ? match[1] : "•"}
                  </span>
                  <span className="flex-1 break-words">
                    {renderInlineMarkdown(match ? match[2] : trimmed)}
                  </span>
                </div>
              );
            }
            return (
              <p key={idx} className="text-muted-foreground break-words">
                {renderInlineMarkdown(trimmed)}
              </p>
            );
          })}
        </CardContent>
      )}
    </Card>
  );
};

const DoDontGrid: React.FC<{ dos: string[]; donts: string[] }> = ({ dos, donts }) => (
  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
    <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-3.5 space-y-2">
      <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
        <IconCheck size={15} stroke={2.5} />
        <span>Padrão Canônico Obrigatório (DO)</span>
      </div>
      <ul className="space-y-1.5 text-xs text-muted-foreground">
        {dos.map((item, i) => (
          <li key={i} className="flex items-start gap-2">
            <span className="text-emerald-600 font-bold">•</span>
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>

    <div className="rounded-lg border border-red-500/25 bg-red-500/5 p-3.5 space-y-2">
      <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-red-700 dark:text-red-400">
        <IconX size={15} stroke={2.5} />
        <span>Proibições Estritas (DON'T)</span>
      </div>
      <ul className="space-y-1.5 text-xs text-muted-foreground">
        {donts.map((item, i) => (
          <li key={i} className="flex items-start gap-2">
            <span className="text-red-600 font-bold">•</span>
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>
  </div>
);

export const DesignSystemView: React.FC = () => {
  const { segments, navigate } = useRouter();
  const { activeTheme } = useTheme();
  const { user } = useAuth();
  const registeredFeatures = useMemo(() => getRegisteredFeatures(), []);

  // Sub-rota ativa (/design-system/<secao>)
  const requestedSectionId = segments[1] || "design-md";
  const activeSection: DesignSectionMeta = useMemo(
    () =>
      DESIGN_SECTIONS.find((s) => s.id === requestedSectionId) ||
      DESIGN_SECTIONS[0],
    [requestedSectionId]
  );

  useEffect(() => {
    if (!segments[1] || segments[1] !== activeSection.id) {
      navigate(`/design-system/${activeSection.id}`, { replace: true });
    }
  }, [segments, activeSection.id, navigate]);

  const [copiedMd, setCopiedMd] = useState(false);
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

  // Estados interativos do Playground de Listagem & Tabela Canônica
  const [tableTab, setTableTab] = useState("all");
  const [tableSearch, setTableSearch] = useState("");
  const [activeRowId, setActiveRowId] = useState<string | null>(null);
  const [showEmptyDemo, setShowEmptyDemo] = useState(false);
  const [demoModalOpen, setDemoModalOpen] = useState(false);
  const [lastActionFeedback, setLastActionFeedback] = useState<string | null>(null);

  const filteredIcons = useMemo(() => {
    const q = iconQuery.trim().toLowerCase();
    if (!q) return ICON_SHOWCASE;
    return ICON_SHOWCASE.filter(
      (ic) =>
        ic.name.toLowerCase().includes(q) || ic.usage.toLowerCase().includes(q)
    );
  }, [iconQuery]);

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

  const currentPrimaryColor =
    activeTheme?.custom_primary_color ||
    activeTheme?.css_variables?.["--sf-color-primary"] ||
    "#2563eb";
  const currentRadius =
    activeTheme?.tokens_override?.geometry?.border_radius ||
    activeTheme?.tokens?.geometry?.border_radius ||
    activeTheme?.css_variables?.["--sf-radius"] ||
    "8px";
  const currentFontScale =
    (user?.preferred_font_scale && user.preferred_font_scale.trim() !== ""
      ? user.preferred_font_scale.trim()
      : null) ||
    activeTheme?.tokens_override?.typography?.font_scale ||
    activeTheme?.tokens?.typography?.font_scale ||
    (activeTheme?.css_variables?.["--sf-font-scale"]
      ? `${Math.round(parseFloat(activeTheme.css_variables["--sf-font-scale"]) * 100)}%`
      : "100%");
  const isUserFontOverride = Boolean(
    user?.preferred_font_scale && user.preferred_font_scale.trim() !== ""
  );
  const currentFontFactor = useMemo(() => {
    const raw = String(currentFontScale).trim();
    if (raw.endsWith("%")) {
      const v = parseFloat(raw.slice(0, -1));
      return isNaN(v) ? 1 : v / 100;
    }
    const v = parseFloat(raw);
    return isNaN(v) ? 1 : v > 10 ? v / 100 : v;
  }, [currentFontScale]);

  const copyDesignMd = () => {
    navigator.clipboard.writeText(DESIGN_MD_RAW);
    setCopiedMd(true);
    setTimeout(() => setCopiedMd(false), 2500);
  };

  return (
    <div className="space-y-5">
      {/* Topo Canônico Tabler da Seção Ativa (border-b pb-4, sem Card empilhado abaixo) */}
      <PageHeader
        pretitle={`DESIGN.MD • ${activeSection.groupId.toUpperCase()} (/design-system/${activeSection.id})`}
        title={activeSection.title}
        subtitle={activeSection.summary}
        icon={<IconLayout size={22} />}
        actions={
          <div className="flex items-center gap-2 flex-wrap">
            <Button
              size="sm"
              variant="outline"
              onClick={() => navigate("/temas")}
              className="h-8 text-xs gap-1.5"
              title="Ir para configurações do operador (/temas)"
            >
              <IconPalette size={14} />
              <span>Opções do Tema (/temas)</span>
            </Button>

            <Button
              size="sm"
              onClick={copyDesignMd}
              className="h-8 text-xs gap-1.5"
            >
              {copiedMd ? <IconCheck size={14} /> : <IconCopy size={14} />}
              <span>{copiedMd ? "DESIGN.md Copiado!" : "Copiar DESIGN.md"}</span>
            </Button>
          </div>
        }
      />

      {/* Área Principal da Seção Selecionada (A Sub-Sidebar fica fora do conteúdo, entre a Sidebar e o Main) */}
      <div className="w-full space-y-5">
        <div className="w-full space-y-5">
          {/* 1. SEÇÃO: DESIGN.MD & REGRAS IA */}
          {activeSection.id === "design-md" && (
            <div className="space-y-5">
              {/* Comparativo /temas vs /design-system */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <Card className="border-border">
                  <CardHeader className="pb-2">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary">
                        <IconPalette size={14} />
                        <span>/temas (Operador)</span>
                      </span>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => navigate("/temas")}
                        className="h-7 text-xs gap-1 text-primary"
                      >
                        <span>Abrir /temas</span>
                        <IconExternalLink size={12} />
                      </Button>
                    </div>
                    <CardTitle className="text-sm font-bold mt-1">
                      Opções do Tema & White-Labeling por Tenant
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground space-y-1.5">
                    <p>
                      Manipulado pelo <strong>operador/administrador do workspace</strong> para personalizar a identidade da empresa:
                    </p>
                    <ul className="list-disc ml-4 space-y-1">
                      <li>Cor primária do tenant (ex.: <code>{currentPrimaryColor}</code>)</li>
                      <li>Intensidade de arredondamento (<code>border-radius: {currentRadius}</code>, de <code>0px</code> reto a <code>24px</code>)</li>
                      <li>Escala global de tipografia (<code>--sf-font-scale: {currentFontScale}</code>, de <code>85%</code> a <code>125%</code>)</li>
                      <li>Logotipo customizado e CSS de override por workspace</li>
                    </ul>
                  </CardContent>
                </Card>

                <Card className="border-primary/40 bg-primary/5">
                  <CardHeader className="pb-2">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary">
                        <IconLayout size={14} />
                        <span>/design-system (Devs & IA)</span>
                      </span>
                      <span className="font-mono text-[10px] text-primary font-semibold">
                        Você está aqui
                      </span>
                    </div>
                    <CardTitle className="text-sm font-bold mt-1">
                      Catálogo de Componentes, Templates & Regras UX/UI
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground space-y-1.5">
                    <p>
                      Consultado por <strong>desenvolvedores e agentes de IA</strong> ao construir ou refatorar telas:
                    </p>
                    <ul className="list-disc ml-4 space-y-1">
                      <li>Componentes reais importáveis de <code>@/components/ui/*</code></li>
                      <li>Contratos de Formulários & Inputs (máscara <code>DD/MM/AAAA</code>, lupa, botão <code>×</code>)</li>
                      <li>Templates canônicos de Topos (<code>60px</code>), Filtros e Tabelas com Kebab à esquerda</li>
                    </ul>
                  </CardContent>
                </Card>
              </div>

              <DoDontGrid
                dos={[
                  "Importe sempre os componentes oficiais de @/components/ui/ (ClearableInput, MaskedInput, SearchableSelect, Switch, ActionMenu, ListingHeader, ListingFilters, DataTableCard).",
                  "Use apenas tokens semânticos (bg-primary, bg-card, text-muted-foreground, border-border) para que as escolhas feitas pelo operador em /temas funcionem em 100% das telas.",
                  "Garanta que caixas de texto, especificações Markdown (DESIGN.md) e blocos <pre> quebrem a linha normalmente (whitespace-pre-wrap break-words) e fluam em altura natural, sem scroll interno.",
                  "Mantenha o arquivo /DESIGN.md na raiz e esta vitrine /design-system sincronizados sempre que criar um novo componente universal.",
                ]}
                donts={[
                  "NUNCA use cores hexadecimais ou classes Tailwind fixas (como bg-blue-600) em botões primários ou cabeçalhos estruturais.",
                  "NUNCA use <input type='date'> nativo do HTML5 (use <MaskedInput mask='date' /> no formato brasileiro DD/MM/AAAA).",
                  "NUNCA crie itens em menus Kebab (<ActionMenu />) contendo apenas ícone sem rótulo textual descritivo.",
                  "NUNCA use barras de rolagem internas (max-h-* overflow-y-auto ou white-space: pre sem quebra de linha) dentro de caixas de texto, blocos de código ou colunas do shell.",
                ]}
              />

              <DesignMdDocumentBox
                title="DESIGN.md (Especificação Oficial na Raiz do Repositório)"
                markdown={DESIGN_MD_RAW}
              />
            </div>
          )}

          {/* 2. SEÇÃO: CORES, TOKENS & STATUS */}
          {activeSection.id === "cores-tokens" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Tokens Semânticos Universais (Conectados ao /temas)
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Estes tokens refletem instantaneamente a cor primária (<code>{currentPrimaryColor}</code>) e o raio de borda (<code>{currentRadius}</code>) ativos no workspace.
                  </CardDescription>
                </CardHeader>
                <CardContent className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {[
                    {
                      name: "Primary (Ação Principal)",
                      previewClass: "bg-primary text-primary-foreground",
                      token: "bg-primary / --sf-color-primary",
                      desc: "Botões primários, abas ativas, links de destaque e indicadores.",
                    },
                    {
                      name: "Background & Foreground",
                      previewClass: "bg-background text-foreground border border-border",
                      token: "bg-background text-foreground",
                      desc: "Plano de fundo geral da aplicação e texto principal.",
                    },
                    {
                      name: "Card & Superfície",
                      previewClass: "bg-card text-card-foreground border border-border",
                      token: "bg-card border-border",
                      desc: "Containers de tabelas, painéis, modais e barra lateral.",
                    },
                    {
                      name: "Muted / Secundário",
                      previewClass: "bg-muted text-muted-foreground border border-border",
                      token: "bg-muted text-muted-foreground",
                      desc: "Fundos suaves de filtros, zebra striping e subtítulos.",
                    },
                    {
                      name: "Destructive / Perigo",
                      previewClass: "bg-destructive text-destructive-foreground",
                      token: "bg-destructive",
                      desc: "Exclusões críticas, erros de validação e alertas severos.",
                    },
                    {
                      name: "Geometria (Border Radius)",
                      previewClass: "bg-primary/15 text-primary border-2 border-primary",
                      token: `--sf-radius (${currentRadius})`,
                      desc: "Controla cantos retos (0px) a arredondados (24px) globalmente.",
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
                      <div className="p-3 space-y-1">
                        <code className="text-[11px] font-mono text-primary block">
                          {item.token}
                        </code>
                        <p className="text-[11px] text-muted-foreground">{item.desc}</p>
                      </div>
                    </div>
                  ))}
                </CardContent>
              </Card>

              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Badges Semânticos Suaves (&lt;StatusBadge /&gt;) — Uso Exclusivo sob Pedido Explícito
                  </CardTitle>
                  <CardDescription className="text-xs">
                    <strong>Regra Pétrea:</strong> É estritamente proibido usar Badges em Sidebars, Sub-Sidebars, Menus, Selects, PageHeaders ou CardHeaders. Utilize apenas quando explicitamente solicitado pelo usuário (ex.: coluna de status de tabela).
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <StatusBadge variant="primary" dot>
                      Primary / Em Andamento
                    </StatusBadge>
                    <StatusBadge variant="success" dot>
                      Success / Conectado
                    </StatusBadge>
                    <StatusBadge variant="warning" dot>
                      Warning / Homologação
                    </StatusBadge>
                    <StatusBadge variant="danger" dot>
                      Danger / Falha Crítica
                    </StatusBadge>
                    <StatusBadge variant="info" dot>
                      Info / Sincronizando
                    </StatusBadge>
                    <StatusBadge variant="purple" dot>
                      Purple / Agente IA
                    </StatusBadge>
                    <StatusBadge variant="neutral" dot>
                      Neutral / Arquivado
                    </StatusBadge>
                  </div>

                  <CodeSnippetBlock
                    title="Importação e Uso do <StatusBadge />"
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
                      <div>
                        <CardTitle className="text-sm font-bold">
                          Matriz Oficial de Tamanhos de Fonte e Ícones por Componente (Padrão Tabler)
                        </CardTitle>
                        <CardDescription className="text-xs mt-0.5">
                          Família principal sem serifa (<code>Inter</code> / <code>system-ui</code>) combinada com fonte monoespaçada para códigos, protocolos, datas, valores e LPU. Escala ativa em <code>/temas</code>: <strong>{currentFontScale}</strong> (<code>--sf-font-scale: {Number(currentFontFactor.toFixed(2))}</code> • base <code>{Number((16 * currentFontFactor).toFixed(1))}px</code>).
                        </CardDescription>
                      </div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => navigate("/perfil")}
                          className="h-8 text-xs gap-1.5 shrink-0"
                        >
                          <IconUserEdit size={14} className="text-primary" />
                          <span>
                            Minha Sessão (/perfil{isUserFontOverride ? `: ${currentFontScale}` : ""})
                          </span>
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => navigate("/temas")}
                          className="h-8 text-xs gap-1.5 shrink-0"
                        >
                          <IconTypography size={14} className="text-primary" />
                          <span>Escala Global (/temas)</span>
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
                          <th className="py-2.5 px-4 text-right">Classe Tailwind (Clique p/ Copiar)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/70">
                        {[
                          {
                            region: "PageHeader — Título Principal (<h1>)",
                            fileRef: "page-header.tsx",
                            sizeSpec: "20px–24px (1.25rem–1.5rem) • Bold",
                            iconSpec: "22px (stroke 1.8)",
                            tailwindClass: "text-xl sm:text-2xl font-bold tracking-tight text-foreground",
                            preview: (
                              <span className="inline-flex items-center gap-2 text-xl sm:text-2xl font-bold tracking-tight text-foreground">
                                <IconLayout size={22} className="text-primary shrink-0" />
                                Gestão de Projetos
                              </span>
                            ),
                          },
                          {
                            region: "PageHeader — Pretitle (Kicker Superior)",
                            fileRef: "page-header.tsx",
                            sizeSpec: "11px (0.6875rem) • Semibold Uppercase",
                            iconSpec: "—",
                            tailwindClass: "text-[11px] font-semibold uppercase tracking-wider text-muted-foreground",
                            preview: (
                              <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                                DESIGN.MD • FUNDAÇÃO (/DESIGN-SYSTEM)
                              </span>
                            ),
                          },
                          {
                            region: "PageHeader — Subtitle Descritivo",
                            fileRef: "page-header.tsx",
                            sizeSpec: "12px–14px (0.75rem–0.875rem) • Regular",
                            iconSpec: "—",
                            tailwindClass: "text-xs sm:text-sm text-muted-foreground",
                            preview: (
                              <span className="text-xs sm:text-sm text-muted-foreground">
                                Gerencie o portfólio de projetos e tarefas do workspace.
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
                                <span>Design.md & UI</span>
                                <span className="text-[11px] font-mono text-muted-foreground">/design-system</span>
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
                            region: "Inputs, Selects & Botões Operacionais",
                            fileRef: "input.tsx / button.tsx",
                            sizeSpec: "12px–14px (0.75rem–0.875rem) • Medium",
                            iconSpec: "14px–16px",
                            tailwindClass: "text-xs sm:text-sm font-medium",
                            preview: (
                              <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-background px-2.5 py-1 text-xs sm:text-sm font-medium">
                                <IconPlus size={15} className="text-primary" />
                                Novo Registro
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
                            iconSpec: "15px (Kebab 32x32px)",
                            tailwindClass: "text-xs text-foreground",
                            preview: (
                              <span className="text-xs text-foreground">
                                Corpo de texto operacional denso para tabelas e listagens técnicas (12px).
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
                                title="Clique para copiar a classe Tailwind"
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
                    <div>
                      <CardTitle className="text-sm font-bold">
                        Catálogo Interativo de Ícones (@tabler/icons-react)
                      </CardTitle>
                      <CardDescription className="text-xs">
                        Clique em qualquer ícone abaixo para copiar a tag JSX pronta para uso.
                      </CardDescription>
                    </div>
                    <ClearableInput
                      value={iconQuery}
                      onChange={(e) => setIconQuery(e.target.value)}
                      onClear={() => setIconQuery("")}
                      placeholder="Buscar ícone (ex: folder, trash)..."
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
          {activeSection.id === "formularios-inputs" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Playground Interativo — Tipos de Campos de Formulários & Inputs
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Teste em tempo real os componentes reais importados de <code>@/components/ui/</code>. Todos obedecem ao arredondamento configurado em <code>/temas</code>.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Bloco 1: ClearableInput e Estados de Input */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="space-y-1.5">
                      <label className="text-xs font-semibold text-foreground flex items-center justify-between">
                        <span>1. Input Limpável Canônico (&lt;ClearableInput /&gt;)</span>
                        <span className="font-mono text-[10px] text-primary">Botão (×) automático</span>
                      </label>
                      <ClearableInput
                        value={clearableDemo}
                        onChange={(e) => setClearableDemo(e.target.value)}
                        onClear={() => setClearableDemo("")}
                        leftIcon={<IconSearch size={14} />}
                        placeholder="Digite algo para ver o botão (×)..."
                      />
                      <p className="text-[11px] text-muted-foreground">
                        O botão <code>×</code> só aparece quando há texto preenchido e devolve o foco ao campo ao limpar.
                      </p>
                    </div>

                    <div className="space-y-1.5">
                      <label className="text-xs font-semibold text-foreground flex items-center justify-between">
                        <span>2. Input com Estado de Erro / Validação</span>
                        <span className="font-mono text-[10px] text-destructive">border-destructive</span>
                      </label>
                      <Input
                        defaultValue="email-invalido@"
                        className="h-9 text-xs border-destructive focus-visible:ring-destructive"
                      />
                      <p className="text-[11px] text-destructive font-medium">
                        Informe um endereço de e-mail corporativo válido.
                      </p>
                    </div>
                  </div>

                  <hr className="border-border" />

                  {/* Bloco 2: MaskedInputs (Datas DD/MM/AAAA, Documentos, Moeda, LPU) */}
                  <div>
                    <div className="mb-3 flex items-center justify-between flex-wrap gap-2">
                      <h4 className="text-xs font-bold uppercase tracking-wider text-foreground">
                        Máscaras Brasileiras e Técnicas (&lt;MaskedInput /&gt;)
                      </h4>
                      <span className="font-mono text-[10px] text-amber-600 dark:text-amber-400">
                        Proibido &lt;input type=&quot;date&quot;&gt; nativo
                      </span>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                      <div className="space-y-1">
                        <label className="text-xs font-medium text-foreground">
                          Data Canônica (<code>mask=&quot;date&quot;</code>) *
                        </label>
                        <MaskedInput
                          mask="date"
                          value={dateDemo}
                          onValueChange={(val) => setDateDemo(val)}
                        />
                        <span className="text-[10px] text-muted-foreground block">
                          Sempre <code>DD/MM/AAAA</code> (10 caracteres)
                        </span>
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-medium text-foreground">
                          Data e Hora (<code>mask=&quot;datetime&quot;</code>)
                        </label>
                        <MaskedInput
                          mask="datetime"
                          value={dateTimeDemo}
                          onValueChange={(val) => setDateTimeDemo(val)}
                        />
                        <span className="text-[10px] text-muted-foreground block">
                          Padrão <code>DD/MM/AAAA HH:mm</code>
                        </span>
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-medium text-foreground">
                          CPF / CNPJ Dinâmico (<code>mask=&quot;cpf_cnpj&quot;</code>)
                        </label>
                        <MaskedInput
                          mask="cpf_cnpj"
                          value={cpfCnpjDemo}
                          onValueChange={(val) => setCpfCnpjDemo(val)}
                        />
                        <span className="text-[10px] text-muted-foreground block">
                          Alterna automaticamente entre 11 e 14 dígitos
                        </span>
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-medium text-foreground">
                          Telefone / WhatsApp (<code>mask=&quot;phone&quot;</code>)
                        </label>
                        <MaskedInput
                          mask="phone"
                          value={phoneDemo}
                          onValueChange={(val) => setPhoneDemo(val)}
                        />
                        <span className="text-[10px] text-muted-foreground block">
                          Formato <code>(00) 00000-0000</code>
                        </span>
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-medium text-foreground">
                          CEP (<code>mask=&quot;cep&quot;</code>)
                        </label>
                        <MaskedInput
                          mask="cep"
                          value={cepDemo}
                          onValueChange={(val) => setCepDemo(val)}
                        />
                        <span className="text-[10px] text-muted-foreground block">
                          Formato <code>00000-000</code>
                        </span>
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-medium text-foreground">
                          Moeda BRL (<code>mask=&quot;currency&quot;</code>)
                        </label>
                        <MaskedInput
                          mask="currency"
                          value={currencyDemo}
                          onValueChange={(val) => setCurrencyDemo(val)}
                        />
                        <span className="text-[10px] text-muted-foreground block">
                          Alinhado à direita (<code>text-right font-mono</code>)
                        </span>
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-medium text-foreground">
                          LPU * (<code>mask=&quot;lpu&quot;</code>)
                        </label>
                        <MaskedInput
                          mask="lpu"
                          value={lpuDemo}
                          onValueChange={(val) => setLpuDemo(val)}
                        />
                        <span className="text-[10px] text-muted-foreground block">
                          Rótulo estrito <code>LPU *</code>, <code>font-mono text-right</code>
                        </span>
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>

              <DoDontGrid
                dos={[
                  "Use <ClearableInput /> em todas as barras de busca e filtros textuais.",
                  "Use <MaskedInput mask='date' /> com placeholder 'DD/MM/AAAA' para datas.",
                  "Alinhe campos monetários e códigos LPU à direita com tipografia monoespaçada (font-mono).",
                ]}
                donts={[
                  "NUNCA utilize <input type='date'> nativo do HTML5 (ele depende do locale do sistema operacional e quebra o padrão DD/MM/AAAA).",
                  "NUNCA crie campos de filtro sem botão rápido para limpar o valor digitado.",
                ]}
              />

              <CodeSnippetBlock
                title="Exemplos de Formulários & Inputs Canônicos"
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
                    Select Padronizado com Lupa (&lt;SearchableSelect /&gt;) & Switches Modernos
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Substitui o <code>&lt;select&gt;</code> nativo em listas relacionais (cidades, usuários, projetos, categorias) adicionando busca instantânea e botão <code>×</code>.
                  </CardDescription>
                </CardHeader>
                <CardContent className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="space-y-2">
                    <label className="text-xs font-semibold text-foreground block">
                      Seleção de Cidade / Unidade Operacional (&lt;SearchableSelect /&gt;)
                    </label>
                    <SearchableSelect
                      options={SAMPLE_CITIES}
                      value={selectedCity}
                      onChange={setSelectedCity}
                      placeholder="Pesquisar cidade ou regional..."
                    />
                    <p className="text-[11px] text-muted-foreground">
                      Valor selecionado:{" "}
                      <code className="font-mono text-primary">
                        {selectedCity || "(nenhum)"}
                      </code>
                    </p>
                  </div>

                  <div className="space-y-3 rounded-lg border border-border bg-muted/20 p-3.5">
                    <div className="text-xs font-semibold text-foreground">
                      Alternadores Modernos (&lt;Switch /&gt;)
                    </div>
                    <div className="space-y-3">
                      <Switch
                        checked={switchRealtime}
                        onCheckedChange={setSwitchRealtime}
                        label="Sincronização em Tempo Real (WebSockets)"
                        description="Atualiza contadores e eventos sem recarregar a página."
                      />
                      <Switch
                        checked={switchStrictRbac}
                        onCheckedChange={setSwitchStrictRbac}
                        label="Isolamento Estrito Multi-Tenant (RBAC)"
                        description="Exige verificação de papel (owner/admin/member) em todas as mutações."
                      />
                      <Switch
                        size="sm"
                        checked={switchCompactGrid}
                        onCheckedChange={setSwitchCompactGrid}
                        label="Modo de Densidade Compacta (Tamanho sm)"
                      />
                    </div>
                  </div>
                </CardContent>
              </Card>

              <CodeSnippetBlock
                title="Uso de <SearchableSelect /> e <Switch />"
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
                    Widget Plugável de Anexos & Imagens (&lt;EntityAttachments /&gt;)
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Qualquer entidade do sistema (Projeto, RDO, Tarefa, Chamado) pode plugar este componente em 1 linha para ganhar upload com <code>Ctrl+V</code>, Drag & Drop, Lightbox e Recorte (Crop).
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <EntityAttachments
                    entityType="design_system"
                    entityId="showcase-demo"
                    title="Anexos de Demonstração do Design System"
                  />
                </CardContent>
              </Card>

              <CodeSnippetBlock
                title="Plugando o Hub de Anexos em Qualquer Tela"
                code={`import { EntityAttachments } from "@/features/storage/components/EntityAttachments";

<EntityAttachments
  entityType="project"
  entityId={project.id}
  defaultCategory="evidencia"
  title="Evidências e Documentos do Projeto"
/>`}
              />
            </div>
          )}

          {/* 7. SEÇÃO: BOTÕES & MENU KEBAB */}
          {activeSection.id === "botoes-acoes" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Hierarquia de Botões Canônicos (&lt;Button /&gt;)
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Estilizados via Class Variance Authority (CVA) e variáveis semânticas <code>--sf-*</code>.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <Button size="sm" className="gap-1.5">
                      <IconPlus size={15} stroke={2} />
                      <span>Ação Primária (Default)</span>
                    </Button>
                    <Button size="sm" variant="outline" className="gap-1.5">
                      <IconDownload size={15} />
                      <span>Secundária (Outline)</span>
                    </Button>
                    <Button size="sm" variant="secondary" className="gap-1.5">
                      <IconRefresh size={15} />
                      <span>Auxiliar (Secondary)</span>
                    </Button>
                    <Button size="sm" variant="ghost" className="gap-1.5">
                      <IconEye size={15} />
                      <span>Discreta (Ghost)</span>
                    </Button>
                    <Button size="sm" variant="destructive" className="gap-1.5">
                      <IconTrash size={15} />
                      <span>Destrutiva (Danger)</span>
                    </Button>
                  </div>
                </CardContent>
              </Card>

              <Card className="border-border">
                <CardHeader>
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div>
                      <CardTitle className="text-sm font-bold">
                        Menu Kebab Canônico 32x32px (&lt;ActionMenu /&gt;)
                      </CardTitle>
                      <CardDescription className="text-xs">
                        Gatilho quadrado <code>h-8 w-8</code> sem caret. Obrigatório na 1ª coluna de tabelas e no canto direito da barra de filtros.
                      </CardDescription>
                    </div>
                    <span className="font-mono text-[10px] font-semibold text-destructive">
                      Regra Pétrea: Ícone + Rótulo Obrigatórios
                    </span>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex items-center gap-4 rounded-lg border border-border bg-muted/20 p-4">
                    <ActionMenu title="Exemplo de Menu Kebab">
                      <ActionMenuItem
                        icon={<IconEye size={14} />}
                        label="Visualizar Detalhes"
                        onClick={() => setLastActionFeedback("Visualizar Detalhes acionado")}
                      />
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        label="Editar Registro"
                        onClick={() => setLastActionFeedback("Editar Registro acionado")}
                      />
                      <ActionMenuItem
                        icon={<IconPaperclip size={14} />}
                        label="Gerenciar Anexos"
                        onClick={() => setLastActionFeedback("Gerenciar Anexos acionado")}
                      />
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        label="Excluir Registro"
                        variant="danger"
                        onClick={() => setLastActionFeedback("Excluir Registro acionado")}
                      />
                    </ActionMenu>

                    <div className="text-xs">
                      <div className="font-semibold text-foreground">
                        Clique no botão Kebab (⋮) ao lado para inspecionar os itens
                      </div>
                      <div className="text-muted-foreground">
                        {lastActionFeedback ? (
                          <span className="text-primary font-medium">
                            Última ação clicada: {lastActionFeedback}
                          </span>
                        ) : (
                          "Observe que cada item possui ícone à esquerda + rótulo descritivo à direita."
                        )}
                      </div>
                    </div>
                  </div>

                  <CodeSnippetBlock
                    title="Uso de <Button /> e <ActionMenu />"
                    code={CODE_SNIPPETS.buttonsAndKebab}
                  />
                </CardContent>
              </Card>
            </div>
          )}

          {/* 8. SEÇÃO: TOPOS DE PÁGINA & BARRA DE FILTROS */}
          {activeSection.id === "topos-filtros" && (
            <div className="space-y-5">
              <Card className="border-primary/30 bg-primary/5">
                <CardHeader>
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <CardTitle className="text-sm font-bold">
                      Sub-Sidebar Contextual do Shell (&lt;SecondarySidebar /&gt; / FEATURE_META.subNav)
                    </CardTitle>
                    <span className="font-mono text-[10px] font-semibold text-primary">
                      Entre a Sidebar e o Conteúdo • Sem Badges
                    </span>
                  </div>
                  <CardDescription className="text-xs">
                    A barra lateral secundária que você está usando à esquerda fica <strong>fora da área de conteúdo (<code>&lt;main&gt;</code>)</strong>, posicionada abaixo da Topbar existente, entre a Sidebar Principal (<code>w-60</code>) e o Conteúdo, sem nenhum Badge nos itens de menu.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <CodeSnippetBlock
                    title="Ativando a Sub-Sidebar Contextual em Qualquer Slice (FEATURE_META.subNav)"
                    code={CODE_SNIPPETS.secondarySidebarSpec}
                  />
                </CardContent>
              </Card>

              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    1. Topo de Página Padrão Tabler (&lt;PageHeader /&gt; e &lt;ListingHeader /&gt; com border-b pb-4)
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Anatomia limpa no padrão Tabler (sem caixa de Card), com divisor inferior <code>border-b border-border pb-4</code>, <code>pretitle</code> opcional, título em <code>&lt;h1&gt;</code> de alto contraste, <code>subtitle</code> e slot de ações à direita.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <ListingHeader
                    pretitle="Operacional • Atendimento de Campo"
                    title="Gestão de Ordens de Serviço e Campo"
                    subtitle="Acompanhamento em tempo real de equipes, SLA e materiais aplicados"
                    icon={<IconFolders size={22} />}
                    primaryActionLabel="Nova Ordem de Serviço"
                    onPrimaryAction={() =>
                      setLastActionFeedback("Botão + Nova Ordem de Serviço clicado")
                    }
                  />

                  <ListingFilters
                    tabs={[
                      { id: "all", label: "Todas", count: 3 },
                      { id: "active", label: "Ativas", count: 1 },
                      { id: "pending", label: "Pendentes", count: 1 },
                      { id: "critical", label: "Críticas", count: 1 },
                    ]}
                    activeTab={tableTab}
                    onTabChange={setTableTab}
                    searchValue={tableSearch}
                    onSearchChange={setTableSearch}
                    searchPlaceholder="Buscar protocolo, LPU ou cidade..."
                    kebabMenu={
                      <ActionMenu align="right" title="Ações globais da listagem">
                        <ActionMenuItem icon={<IconDownload size={14} />} label="Exportar Planilha CSV" />
                        <ActionMenuItem icon={<IconFileText size={14} />} label="Relatório em PDF" />
                        <ActionMenuSeparator />
                        <ActionMenuItem icon={<IconRefresh size={14} />} label="Atualizar Listagem" />
                      </ActionMenu>
                    }
                  />
                </CardContent>
              </Card>

              <CodeSnippetBlock
                title="Template Canônico de Topo + Barra de Filtros"
                code={CODE_SNIPPETS.listingTemplate}
              />
            </div>
          )}

          {/* 9. SEÇÃO: TABELAS & GRIDS CANÔNICAS */}
          {activeSection.id === "tabelas-grids" && (
            <div className="space-y-5">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div className="text-xs text-muted-foreground">
                  Abra o menu Kebab (<code>⋮</code>) de qualquer linha abaixo para ver o <strong>destaque automático em amarelo suave (<code>.row-active</code>)</strong>.
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setShowEmptyDemo((prev) => !prev)}
                  className="h-8 text-xs"
                >
                  {showEmptyDemo ? "Mostrar Dados na Tabela" : "Simular Estado Vazio (<EmptyState />)"}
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
                searchPlaceholder="Filtrar por protocolo, título ou LPU..."
              />

              <DataTableCard
                pagination={{
                  page: 1,
                  pageSize: 10,
                  totalItems: filteredTableRows.length,
                  onPageChange: () => undefined,
                }}
              >
                {filteredTableRows.length === 0 ? (
                  <EmptyState
                    title="Nenhum registro encontrado para os filtros aplicados"
                    description="Tente limpar o termo de busca ou alternar a aba de status acima."
                    actionLabel="Restaurar Listagem"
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
                        <th className="px-3 py-2.5">Descrição da Demanda</th>
                        <th className="px-3 py-2.5">Cidade / Regional</th>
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
                                  label="Abrir Detalhes"
                                />
                                <ActionMenuItem
                                  icon={<IconEdit size={14} />}
                                  label="Editar Registro"
                                />
                                <ActionMenuSeparator />
                                <ActionMenuItem
                                  icon={<IconTrash size={14} />}
                                  label="Excluir Registro"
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

              <DoDontGrid
                dos={[
                  "Posicione a coluna Ações obrigatoriamente na 1ª coluna à esquerda (w-12 min-w-12 max-w-12) com <ActionMenu />.",
                  "Destaque a linha ativa em amarelo suave quando o menu Kebab daquela linha estiver aberto.",
                  "Mantenha o rodapé de paginação do lado de fora da moldura do card da tabela (<DataTableCard />).",
                  "Nomeie colunas de código LPU estritamente como 'LPU' com largura w-20 e alinhamento à direita (text-right pr-3 font-mono).",
                ]}
                donts={[
                  "NUNCA aninhe a barra de busca dentro da moldura da tabela (ela pertence ao <ListingFilters /> acima).",
                  "NUNCA espalhe vários botões soltos de ação dentro da célula da tabela.",
                ]}
              />
            </div>
          )}

          {/* 10. SEÇÃO: CARDS, ALERTAS & MODAIS */}
          {activeSection.id === "modais-feedback" && (
            <div className="space-y-5">
              <Card className="border-border">
                <CardHeader>
                  <CardTitle className="text-sm font-bold">
                    Alertas Contextuais Fixos & Modais de Confirmação
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Avisos permanentes de tela utilizam caixas contextuais fixas sem botões de fechar desalinhados; confirmações críticas utilizam modais acessíveis.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex items-start gap-2.5 rounded-lg border border-sky-500/25 bg-sky-500/10 p-3 text-xs text-sky-800 dark:text-sky-300">
                    <IconInfoCircle size={16} className="shrink-0 mt-0.5" />
                    <div>
                      <strong>Nota Informativa Canônica:</strong> Os tokens visuais deste workspace são sincronizados automaticamente via variáveis CSS.
                    </div>
                  </div>

                  <div className="flex items-start gap-2.5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-300">
                    <IconAlertTriangle size={16} className="shrink-0 mt-0.5" />
                    <div>
                      <strong>Atenção Operacional:</strong> Verifique o vínculo polimórfico antes de substituir um arquivo assinado digitalmente.
                    </div>
                  </div>

                  <div className="pt-2">
                    <Button size="sm" onClick={() => setDemoModalOpen(true)}>
                      Abrir Modal Canônico de Demonstração
                    </Button>
                  </div>
                </CardContent>
              </Card>

              {demoModalOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 animate-in fade-in duration-150">
                  <Card className="w-full max-w-md border-border shadow-xl">
                    <CardHeader className="flex flex-row items-center justify-between border-b border-border pb-3">
                      <div className="flex items-center gap-2">
                        <div className="flex h-7 w-7 items-center justify-center rounded-md bg-primary/10 text-primary">
                          <IconSparkles size={16} />
                        </div>
                        <CardTitle className="text-sm font-bold uppercase tracking-wide">
                          Confirmação de Operação Canônica
                        </CardTitle>
                      </div>
                      <button
                        type="button"
                        onClick={() => setDemoModalOpen(false)}
                        className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                      >
                        <IconX size={15} />
                      </button>
                    </CardHeader>
                    <CardContent className="pt-4 space-y-4 text-xs">
                      <p className="text-muted-foreground">
                        Este modal herda automaticamente o <code>border-radius: {currentRadius}</code> e a cor primária <code>{currentPrimaryColor}</code> definidos em <code>/temas</code>.
                      </p>
                      <div className="flex justify-end gap-2 pt-2 border-t border-border">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => setDemoModalOpen(false)}
                        >
                          Cancelar
                        </Button>
                        <Button size="sm" onClick={() => setDemoModalOpen(false)}>
                          Confirmar Ação
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                </div>
              )}
            </div>
          )}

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
                      <th className="px-3 py-2.5">Módulo / View</th>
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
                                Addon Opcional
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => navigate(`/${feat.slug}`)}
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
