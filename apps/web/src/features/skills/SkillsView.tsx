import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconBook2,
  IconCheck,
  IconCopy,
  IconDownload,
  IconEdit,
  IconExternalLink,
  IconEye,
  IconFilePlus,
  IconLock,
  IconPlugConnected,
  IconTrash,
  IconUpload,
  IconWorld,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import { parseAppRouteSegments } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";
import { SkillPostView } from "./components/SkillPostArticle";

export { FEATURE_META, SKILLS_SUB_NAV } from "./meta";

interface SkillCatalogSummary {
  id: string;
  slug: string;
  name: string;
  is_public: boolean;
  is_default: boolean;
  is_active: boolean;
}

interface SkillCatalogItem {
  id: string;
  workspace_id: string;
  slug: string;
  name: string;
  description: string;
  instructions: string;
  is_public: boolean;
  is_default: boolean;
  is_active: boolean;
  skills_count: number;
  skill_ids: string[];
  mcp_path: string;
  created_at: string;
  updated_at: string;
}

interface SkillSummaryItem {
  id: string;
  workspace_id: string;
  slug: string;
  name: string;
  description: string;
  tags: string[];
  version: string;
  content_sha256: string;
  is_public: boolean;
  is_active: boolean;
  view_count: number;
  download_count: number;
  files_count: number;
  catalogs: SkillCatalogSummary[];
  created_at: string;
  updated_at: string;
}

interface SkillFileItem {
  id: string;
  skill_id: string;
  path: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  content_text?: string | null;
  is_binary: boolean;
}

interface SkillDetailItem extends SkillSummaryItem {
  skill_md: string;
  files: SkillFileItem[];
}

interface BootstrapResponse {
  workspace_id: string;
  total_skills: number;
  public_skills: number;
  total_catalogs: number;
  total_downloads: number;
  skills: SkillSummaryItem[];
  catalogs: SkillCatalogItem[];
}

type VisibilityTab = "all" | "public" | "private";
type SkillModalTab = "editor" | "preview" | "files" | "catalogs";

const DEFAULT_SKILL_TEMPLATE = `---
name: minha-skill
description: Descreva objetivamente quando o agente deve ativar esta skill.
version: 1.0.0
---

# Minha Skill

## Passos
1. Verifique o contexto antes de executar comandos.
2. Valide o resultado ao final.
`;

function buildMcpConfigSnippet(catalog: SkillCatalogItem, origin: string): string {
  const endpoint = `${origin}${catalog.mcp_path}`;
  const serverEntry: Record<string, unknown> = {
    serverUrl: endpoint,
  };
  if (!catalog.is_public) {
    serverEntry.headers = {
      "X-API-Key": "SUA_CHAVE_API_SOFTFORGE",
    };
  }
  return JSON.stringify(
    {
      mcpServers: {
        [`skills-${catalog.slug}`]: serverEntry,
      },
    },
    null,
    2
  );
}

export function resolveSkillsHubOrigin(hostname: string): string {
  const clean = (hostname || "").trim().toLowerCase().split(":")[0];
  if (
    clean.startsWith("dev-") ||
    clean.startsWith("dev.") ||
    clean === "localhost" ||
    clean === "127.0.0.1"
  ) {
    return "https://dev-skills.redepronta.com";
  }
  return "https://skills.redepronta.com";
}

export const SkillsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { search, segments, navigate } = useRouter();
  const parsedRoute = useMemo(() => parseAppRouteSegments(segments), [segments]);
  const subSeg = (parsedRoute.subSegment || "").toLowerCase();
  const section = subSeg === "catalogos" ? "catalogos" : "acervo";
  const viewingSlug = useMemo(() => {
    if (subSeg === "catalogos") return null;
    if (subSeg === "acervo") {
      return parsedRoute.restSegments[1] || null;
    }
    return subSeg ? parsedRoute.restSegments[0] || subSeg : null;
  }, [subSeg, parsedRoute.restSegments]);
  const selectedFileParam = useMemo(() => new URLSearchParams(search).get("file"), [search]);

  const [loading, setLoading] = useState(false);
  const [bootstrapLoaded, setBootstrapLoaded] = useState(false);
  const [skills, setSkills] = useState<SkillSummaryItem[]>([]);
  const [catalogs, setCatalogs] = useState<SkillCatalogItem[]>([]);
  const [kpis, setKpis] = useState({
    total_skills: 0,
    public_skills: 0,
    total_catalogs: 0,
    total_downloads: 0,
  });

  // Filtros do acervo
  const [visibilityTab, setVisibilityTab] = useState<VisibilityTab>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [catalogFilter, setCatalogFilter] = useState("ALL");

  // Página dedicada estilo post (/ia/skills/acervo/<slug>)
  const [postSkill, setPostSkill] = useState<SkillDetailItem | null>(null);
  const [loadingPost, setLoadingPost] = useState(false);
  const [postNotFound, setPostNotFound] = useState(false);

  // Modal Criar/Editar Skill
  const [skillModalOpen, setSkillModalOpen] = useState(false);
  const [editingSkillId, setEditingSkillId] = useState<string | null>(null);
  const [skillModalTab, setSkillModalTab] = useState<SkillModalTab>("editor");
  const [formSlug, setFormSlug] = useState("");
  const [formName, setFormName] = useState("");
  const [formDesc, setFormDesc] = useState("");
  const [formTags, setFormTags] = useState("");
  const [formVersion, setFormVersion] = useState("1.0.0");
  const [formSkillMd, setFormSkillMd] = useState(DEFAULT_SKILL_TEMPLATE);
  const [formIsPublic, setFormIsPublic] = useState(false);
  const [formCatalogIds, setFormCatalogIds] = useState<string[]>([]);
  const [editingFiles, setEditingFiles] = useState<SkillFileItem[]>([]);
  const [newFilePath, setNewFilePath] = useState("");
  const [newFileContent, setNewFileContent] = useState("");
  const [savingSkill, setSavingSkill] = useState(false);
  const [skillFormError, setSkillFormError] = useState<string | null>(null);

  // Modal Importar .zip
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importCatalogId, setImportCatalogId] = useState("");
  const [importIsPublic, setImportIsPublic] = useState(false);
  const [importingZip, setImportingZip] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Modal Criar/Editar Catálogo
  const [catModalOpen, setCatModalOpen] = useState(false);
  const [editingCatId, setEditingCatId] = useState<string | null>(null);
  const [catSlug, setCatSlug] = useState("");
  const [catName, setCatName] = useState("");
  const [catDesc, setCatDesc] = useState("");
  const [catInstructions, setCatInstructions] = useState("");
  const [catIsPublic, setCatIsPublic] = useState(false);
  const [catIsDefault, setCatIsDefault] = useState(false);
  const [catIsActive, setCatIsActive] = useState(true);
  const [catSkillIds, setCatSkillIds] = useState<string[]>([]);
  const [savingCat, setSavingCat] = useState(false);
  const [catError, setCatError] = useState<string | null>(null);

  // Modal Conectar MCP
  const [connectCatalog, setConnectCatalog] = useState<SkillCatalogItem | null>(null);
  const [copiedSnippet, setCopiedSnippet] = useState(false);

  const loadBootstrap = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<BootstrapResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/bootstrap`
      );
      setSkills(res.data.skills || []);
      setCatalogs(res.data.catalogs || []);
      setKpis({
        total_skills: res.data.total_skills || 0,
        public_skills: res.data.public_skills || 0,
        total_catalogs: res.data.total_catalogs || 0,
        total_downloads: res.data.total_downloads || 0,
      });
    } catch (err) {
      console.error("Erro ao carregar Hub de Skills:", err);
    } finally {
      setLoading(false);
      setBootstrapLoaded(true);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  // Carrega detalhe completo da skill quando em rota dedicada /ia/skills/acervo/<slug>
  useEffect(() => {
    if (!viewingSlug || !activeWorkspace) {
      setPostSkill(null);
      setPostNotFound(false);
      setLoadingPost(false);
      return;
    }

    const matched = skills.find((s) => s.slug.toLowerCase() === viewingSlug.toLowerCase());
    if (!matched) {
      if (bootstrapLoaded) {
        setPostSkill(null);
        setPostNotFound(true);
        setLoadingPost(false);
      } else {
        setLoadingPost(true);
      }
      return;
    }

    let cancelled = false;
    setLoadingPost(true);
    setPostNotFound(false);

    void AXIOS_INSTANCE.get<SkillDetailItem>(
      `/api/v1/workspaces/${activeWorkspace.id}/skills/${matched.id}`
    )
      .then((res) => {
        if (!cancelled) {
          setPostSkill(res.data);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setPostNotFound(true);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingPost(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [viewingSlug, activeWorkspace, skills, bootstrapLoaded]);

  const catalogOptions: SearchableOption[] = useMemo(
    () => [
      { value: "ALL", label: "Todos os catálogos" },
      ...catalogs.map((c) => ({
        value: c.id,
        label: c.name,
        subtitle: c.mcp_path,
      })),
    ],
    [catalogs]
  );

  const filteredSkills = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return skills.filter((s) => {
      if (visibilityTab === "public" && !s.is_public) return false;
      if (visibilityTab === "private" && s.is_public) return false;
      if (
        catalogFilter !== "ALL" &&
        !s.catalogs.some((c) => c.id === catalogFilter)
      ) {
        return false;
      }
      if (!q) return true;
      return (
        s.name.toLowerCase().includes(q) ||
        s.slug.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q) ||
        s.tags.some((t) => t.toLowerCase().includes(q))
      );
    });
  }, [skills, visibilityTab, catalogFilter, searchQuery]);

  const filteredCatalogs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return catalogs;
    return catalogs.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.slug.toLowerCase().includes(q) ||
        c.description.toLowerCase().includes(q)
    );
  }, [catalogs, searchQuery]);

  const openCreateSkill = () => {
    setEditingSkillId(null);
    setSkillModalTab("editor");
    setFormSlug("");
    setFormName("");
    setFormDesc("");
    setFormTags("");
    setFormVersion("1.0.0");
    setFormSkillMd(DEFAULT_SKILL_TEMPLATE);
    setFormIsPublic(false);
    setFormCatalogIds([]);
    setEditingFiles([]);
    setNewFilePath("");
    setNewFileContent("");
    setSkillFormError(null);
    setSkillModalOpen(true);
  };

  const openEditSkill = async (skillId: string) => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.get<SkillDetailItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/${skillId}`
      );
      const d = res.data;
      setEditingSkillId(d.id);
      setSkillModalTab("editor");
      setFormSlug(d.slug);
      setFormName(d.name);
      setFormDesc(d.description);
      setFormTags((d.tags || []).join(", "));
      setFormVersion(d.version || "1.0.0");
      setFormSkillMd(d.skill_md);
      setFormIsPublic(d.is_public);
      setFormCatalogIds((d.catalogs || []).map((c) => c.id));
      setEditingFiles(d.files || []);
      setNewFilePath("");
      setNewFileContent("");
      setSkillFormError(null);
      setSkillModalOpen(true);
    } catch (err) {
      console.error("Erro ao carregar skill:", err);
    }
  };

  const handleSaveSkill = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    setSavingSkill(true);
    setSkillFormError(null);
    const parsedTags = formTags
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    try {
      const payload = {
        slug: formSlug.trim() || undefined,
        name: formName.trim(),
        description: formDesc.trim(),
        skill_md: formSkillMd,
        tags: parsedTags,
        version: formVersion.trim() || "1.0.0",
        is_public: formIsPublic,
        catalog_ids: formCatalogIds,
      };
      if (editingSkillId) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/skills/${editingSkillId}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/skills`,
          payload
        );
      }
      setSkillModalOpen(false);
      await loadBootstrap();
    } catch (err: any) {
      const msg =
        err?.response?.data?.message ||
        err?.response?.data?.detail ||
        "Não foi possível salvar a skill.";
      setSkillFormError(String(msg));
    } finally {
      setSavingSkill(false);
    }
  };

  const handleAddAuxFile = async () => {
    if (!activeWorkspace || !editingSkillId || !newFilePath.trim()) return;
    setSkillFormError(null);
    try {
      const res = await AXIOS_INSTANCE.post<SkillFileItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/${editingSkillId}/files`,
        {
          path: newFilePath.trim(),
          content_text: newFileContent,
        }
      );
      setEditingFiles((prev) => {
        const filtered = prev.filter((f) => f.path !== res.data.path);
        return [...filtered, res.data].sort((a, b) => a.path.localeCompare(b.path));
      });
      setNewFilePath("");
      setNewFileContent("");
      await loadBootstrap();
    } catch (err: any) {
      setSkillFormError(String(err?.response?.data?.message || "Falha ao adicionar arquivo."));
    }
  };

  const handleRemoveAuxFile = async (fileId: string) => {
    if (!activeWorkspace || !editingSkillId) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/${editingSkillId}/files/${fileId}`
      );
      setEditingFiles((prev) => prev.filter((f) => f.id !== fileId));
      await loadBootstrap();
    } catch (err) {
      console.error("Erro ao remover arquivo auxiliar:", err);
    }
  };

  const handleDeleteSkill = async (skill: SkillSummaryItem) => {
    if (!activeWorkspace || !window.confirm(`Excluir a skill "${skill.name}"?`)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/${skill.id}`
      );
      await loadBootstrap();
    } catch (err) {
      console.error("Erro ao excluir skill:", err);
    }
  };

  const handleDownloadSkill = (skill: SkillSummaryItem) => {
    if (!activeWorkspace) return;
    window.open(
      `/api/v1/workspaces/${activeWorkspace.id}/skills/${skill.id}/download`,
      "_blank",
      "noopener,noreferrer"
    );
  };

  const handleImportZip = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !importFile) return;
    setImportingZip(true);
    setImportError(null);
    try {
      const form = new FormData();
      form.append("file", importFile);
      if (importCatalogId) form.append("catalog_id", importCatalogId);
      form.append("is_public", String(importIsPublic));
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/import-zip`,
        form,
        { headers: { "Content-Type": "multipart/form-data" } }
      );
      setImportModalOpen(false);
      setImportFile(null);
      await loadBootstrap();
    } catch (err: any) {
      setImportError(String(err?.response?.data?.message || "Falha ao importar pacote .zip."));
    } finally {
      setImportingZip(false);
    }
  };

  const openCreateCatalog = () => {
    setEditingCatId(null);
    setCatSlug("");
    setCatName("");
    setCatDesc("");
    setCatInstructions("");
    setCatIsPublic(false);
    setCatIsDefault(false);
    setCatIsActive(true);
    setCatSkillIds([]);
    setCatError(null);
    setCatModalOpen(true);
  };

  const openEditCatalog = (cat: SkillCatalogItem) => {
    setEditingCatId(cat.id);
    setCatSlug(cat.slug);
    setCatName(cat.name);
    setCatDesc(cat.description);
    setCatInstructions(cat.instructions);
    setCatIsPublic(cat.is_public);
    setCatIsDefault(cat.is_default);
    setCatIsActive(cat.is_active);
    setCatSkillIds(cat.skill_ids || []);
    setCatError(null);
    setCatModalOpen(true);
  };

  const handleSaveCatalog = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    setSavingCat(true);
    setCatError(null);
    try {
      const payload = {
        slug: catSlug.trim() || catName.trim(),
        name: catName.trim(),
        description: catDesc.trim(),
        instructions: catInstructions.trim(),
        is_public: catIsPublic,
        is_default: catIsDefault,
        is_active: catIsActive,
        skill_ids: catSkillIds,
      };
      if (editingCatId) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/skills/catalogs/${editingCatId}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/skills/catalogs`,
          payload
        );
      }
      setCatModalOpen(false);
      await loadBootstrap();
    } catch (err: any) {
      setCatError(String(err?.response?.data?.message || "Não foi possível salvar o catálogo."));
    } finally {
      setSavingCat(false);
    }
  };

  const handleDeleteCatalog = async (cat: SkillCatalogItem) => {
    if (!activeWorkspace || !window.confirm(`Excluir o catálogo "${cat.name}"?`)) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/skills/catalogs/${cat.id}`
      );
      await loadBootstrap();
    } catch (err) {
      console.error("Erro ao excluir catálogo:", err);
    }
  };

  const originUrl = resolveSkillsHubOrigin(
    typeof window !== "undefined" ? window.location.hostname : ""
  );

  const handleCopySnippet = async () => {
    if (!connectCatalog) return;
    try {
      await navigator.clipboard.writeText(buildMcpConfigSnippet(connectCatalog, originUrl));
      setCopiedSnippet(true);
      window.setTimeout(() => setCopiedSnippet(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  if (!activeWorkspace) return null;

  return (
    <div className="space-y-4">
      {section === "acervo" && viewingSlug ? (
        <SkillPostView
          skill={postSkill}
          loading={loadingPost}
          notFound={postNotFound}
          mcpOriginUrl={originUrl}
          shareUrl={
            postSkill?.is_public
              ? `${originUrl}/skills/${encodeURIComponent(postSkill.slug)}`
              : typeof window !== "undefined"
                ? window.location.href
                : `/ia/skills/acervo/${encodeURIComponent(viewingSlug)}`
          }
          selectedFileParam={selectedFileParam}
          onSelectFileParam={(filePath) => {
            const nextParams = new URLSearchParams(search);
            if (filePath) nextParams.set("file", filePath);
            else nextParams.delete("file");
            const qs = nextParams.toString();
            navigate(
              `/ia/skills/acervo/${encodeURIComponent(viewingSlug)}${qs ? `?${qs}` : ""}`,
              { replace: true }
            );
          }}
          onBack={() => navigate("/ia/skills/acervo")}
          onDownloadZip={() => {
            if (postSkill) handleDownloadSkill(postSkill);
          }}
          onEdit={postSkill ? () => void openEditSkill(postSkill.id) : undefined}
        />
      ) : section === "acervo" ? (
        <>
          <ListingHeader
            title="Skills"
            subtitle="Pacotes SKILL.md e arquivos auxiliares para agentes"
            primaryActionLabel="Criar"
            onPrimaryAction={openCreateSkill}
            actions={
              <>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => window.open(originUrl, "_blank", "noopener,noreferrer")}
                  className="gap-1.5 h-8 text-xs"
                >
                  <IconExternalLink size={14} />
                  <span>Vitrine</span>
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setImportError(null);
                    setImportFile(null);
                    setImportModalOpen(true);
                  }}
                  className="gap-1.5 h-8 text-xs"
                >
                  <IconUpload size={14} />
                  <span>Importar</span>
                </Button>
              </>
            }
          />

          <KpiGrid cols={4}>
            <KpiCard
              label="Total"
              value={kpis.total_skills}
              icon={<IconBook2 size={18} />}
            />
            <KpiCard
              label="Públicas"
              value={kpis.public_skills}
              variant="info"
              icon={<IconWorld size={18} />}
            />
            <KpiCard
              label="Catálogos"
              value={kpis.total_catalogs}
              variant="success"
              icon={<IconPlugConnected size={18} />}
            />
            <KpiCard
              label="Downloads"
              value={kpis.total_downloads}
              icon={<IconDownload size={18} />}
            />
          </KpiGrid>

          <ListingFilters
            tabs={[
              { id: "all", label: "Todas", count: skills.length },
              {
                id: "public",
                label: "Públicas",
                count: skills.filter((s) => s.is_public).length,
              },
              {
                id: "private",
                label: "Privadas",
                count: skills.filter((s) => !s.is_public).length,
              },
            ]}
            activeTab={visibilityTab}
            onTabChange={(id) => setVisibilityTab(id as VisibilityTab)}
            searchValue={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Buscar por nome, slug ou tag..."
            showColumnSelector={false}
            rightSlot={
              <div className="w-56">
                <SearchableSelect
                  options={catalogOptions}
                  value={catalogFilter}
                  onChange={(v) => setCatalogFilter(v || "ALL")}
                  placeholder="Filtrar catálogo..."
                />
              </div>
            }
          />

          <DataTableCard tableKey="skills-acervo">
            {loading && skills.length === 0 ? (
              <div className="py-12 text-center text-xs text-muted-foreground">
                Carregando skills...
              </div>
            ) : filteredSkills.length === 0 ? (
              <EmptyState
                title="Nenhuma skill encontrada"
                description="Crie sua primeira skill ou importe um pacote .zip no padrão agentskills.io."
                actionLabel="Criar"
                onAction={openCreateSkill}
              />
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                    <th className="py-2.5 px-3">Skill</th>
                    <th className="py-2.5 px-3">Descrição</th>
                    <th className="py-2.5 px-3">Catálogos</th>
                    <th className="py-2.5 px-3">Acesso</th>
                    <th className="py-2.5 px-3">Versão</th>
                    <th className="py-2.5 px-3 text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {filteredSkills.map((skill) => (
                    <tr key={skill.id} className="hover:bg-muted/25 transition-colors">
                      <td className="py-2 px-3 align-middle">
                        <button
                          type="button"
                          onClick={() =>
                            navigate(`/ia/skills/acervo/${encodeURIComponent(skill.slug)}`)
                          }
                          className="text-left group"
                        >
                          <div className="text-xs font-semibold text-foreground group-hover:text-primary transition-colors">
                            {skill.name}
                          </div>
                          <div className="font-mono text-[11px] text-primary">{skill.slug}</div>
                        </button>
                      </td>
                      <td className="py-2 px-3 align-middle max-w-md">
                        <p className="text-xs text-muted-foreground truncate" title={skill.description}>
                          {skill.description}
                        </p>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="text-xs text-foreground">
                          {skill.catalogs.length > 0
                            ? skill.catalogs.map((c) => c.slug).join(", ")
                            : "—"}
                        </span>
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                          {skill.is_public ? <IconWorld size={13} /> : <IconLock size={13} />}
                          <span>{skill.is_public ? "Pública" : "Privada"}</span>
                        </span>
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-foreground">
                        {skill.version}
                      </td>
                      <td className="py-2 px-3 align-middle text-right">
                        <div className="inline-flex justify-end">
                          <ActionMenu align="right">
                            <ActionMenuItem
                              icon={<IconEye size={14} />}
                              label="Visualizar"
                              onClick={() =>
                                navigate(`/ia/skills/acervo/${encodeURIComponent(skill.slug)}`)
                              }
                            />
                            <ActionMenuItem
                              icon={<IconEdit size={14} />}
                              label="Editar"
                              onClick={() => void openEditSkill(skill.id)}
                            />
                            <ActionMenuItem
                              icon={<IconDownload size={14} />}
                              label="Baixar"
                              onClick={() => handleDownloadSkill(skill)}
                            />
                            <ActionMenuSeparator />
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              label="Excluir"
                              variant="danger"
                              onClick={() => void handleDeleteSkill(skill)}
                            />
                          </ActionMenu>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </DataTableCard>
        </>
      ) : (
        <>
          <ListingHeader
            title="Catálogos"
            subtitle="Endpoints MCP virtuais isolados por tema ou equipe"
            primaryActionLabel="Criar"
            onPrimaryAction={openCreateCatalog}
          />

          <ListingFilters
            searchValue={searchQuery}
            onSearchChange={setSearchQuery}
            searchPlaceholder="Buscar catálogo..."
            showColumnSelector={false}
          />

          <DataTableCard tableKey="skills-catalogos">
            {filteredCatalogs.length === 0 ? (
              <EmptyState
                title="Nenhum catálogo MCP criado"
                description="Crie um catálogo para publicar um endpoint /mcp/<slug> com suas skills."
                actionLabel="Criar"
                onAction={openCreateCatalog}
              />
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                    <th className="py-2.5 px-3">Catálogo</th>
                    <th className="py-2.5 px-3">Endpoint</th>
                    <th className="py-2.5 px-3">Skills</th>
                    <th className="py-2.5 px-3">Acesso</th>
                    <th className="py-2.5 px-3 text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {filteredCatalogs.map((cat) => (
                    <tr key={cat.id} className="hover:bg-muted/25 transition-colors">
                      <td className="py-2 px-3 align-middle">
                        <div className="text-xs font-semibold text-foreground">{cat.name}</div>
                        <div className="text-[11px] text-muted-foreground truncate max-w-sm">
                          {cat.description || "Sem descrição"}
                        </div>
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-primary">
                        {cat.mcp_path}
                      </td>
                      <td className="py-2 px-3 align-middle font-mono text-xs text-foreground">
                        {cat.skills_count}
                      </td>
                      <td className="py-2 px-3 align-middle">
                        <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                          {cat.is_public ? <IconWorld size={13} /> : <IconLock size={13} />}
                          <span>{cat.is_public ? "Público" : "Privado"}</span>
                        </span>
                      </td>
                      <td className="py-2 px-3 align-middle text-right">
                        <div className="inline-flex justify-end">
                          <ActionMenu align="right">
                            <ActionMenuItem
                              icon={<IconPlugConnected size={14} />}
                              label="Conectar"
                              onClick={() => {
                                setCopiedSnippet(false);
                                setConnectCatalog(cat);
                              }}
                            />
                            <ActionMenuItem
                              icon={<IconEdit size={14} />}
                              label="Editar"
                              onClick={() => openEditCatalog(cat)}
                            />
                            <ActionMenuSeparator />
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              label="Excluir"
                              variant="danger"
                              onClick={() => void handleDeleteCatalog(cat)}
                            />
                          </ActionMenu>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </DataTableCard>
        </>
      )}

      {/* Modal Criar / Editar Skill */}
      <Modal
        open={skillModalOpen}
        onClose={() => setSkillModalOpen(false)}
        size="xl"
        title={editingSkillId ? "Editar Skill" : "Nova Skill"}
        subHeader={
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1 rounded-md bg-muted/60 p-0.5 border border-border/60">
              {(
                [
                  { id: "editor", label: "Editor" },
                  { id: "preview", label: "Preview" },
                  { id: "files", label: `Arquivos (${editingFiles.length})` },
                  { id: "catalogs", label: `Catálogos (${formCatalogIds.length})` },
                ] as Array<{ id: SkillModalTab; label: string }>
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setSkillModalTab(tab.id)}
                  className={cn(
                    "rounded px-2.5 py-1 text-xs font-medium transition-colors",
                    skillModalTab === tab.id
                      ? "bg-background text-primary shadow-2xs border border-border"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <span>Pública</span>
              <Switch checked={formIsPublic} onCheckedChange={setFormIsPublic} />
            </div>
          </div>
        }
        footer={
          <>
            <span className="text-xs text-muted-foreground">
              Formato padrão agentskills.io
            </span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setSkillModalOpen(false)}>
                Cancelar
              </Button>
              <Button
                type="submit"
                form="skill-editor-form"
                size="sm"
                disabled={savingSkill || !formName.trim() || !formSkillMd.trim()}
              >
                {savingSkill ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="skill-editor-form" onSubmit={(e) => void handleSaveSkill(e)} className="space-y-4">
          {skillFormError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {skillFormError}
            </div>
          )}

          {skillModalTab === "editor" && (
            <div className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="space-y-1">
                  <label htmlFor="skill-name-input" className="text-xs font-normal text-muted-foreground">
                    Nome *
                  </label>
                  <ClearableInput
                    id="skill-name-input"
                    value={formName}
                    onChange={(e) => setFormName(e.target.value)}
                    onClear={() => setFormName("")}
                    placeholder="Ex: Revisão de Código"
                    required
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="skill-slug-input" className="text-xs font-normal text-muted-foreground">
                    Slug
                  </label>
                  <ClearableInput
                    id="skill-slug-input"
                    value={formSlug}
                    onChange={(e) => setFormSlug(e.target.value)}
                    onClear={() => setFormSlug("")}
                    placeholder="revisao-de-codigo"
                    className="font-mono"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="skill-version-input" className="text-xs font-normal text-muted-foreground">
                    Versão
                  </label>
                  <ClearableInput
                    id="skill-version-input"
                    value={formVersion}
                    onChange={(e) => setFormVersion(e.target.value)}
                    onClear={() => setFormVersion("")}
                    placeholder="1.0.0"
                    className="font-mono"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label htmlFor="skill-desc-input" className="text-xs font-normal text-muted-foreground">
                    Descrição
                  </label>
                  <ClearableInput
                    id="skill-desc-input"
                    value={formDesc}
                    onChange={(e) => setFormDesc(e.target.value)}
                    onClear={() => setFormDesc("")}
                    placeholder="Quando o agente deve ativar esta skill..."
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="skill-tags-input" className="text-xs font-normal text-muted-foreground">
                    Tags (separadas por vírgula)
                  </label>
                  <ClearableInput
                    id="skill-tags-input"
                    value={formTags}
                    onChange={(e) => setFormTags(e.target.value)}
                    onClear={() => setFormTags("")}
                    placeholder="devops, docker, python"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label htmlFor="skill-md-input" className="text-xs font-normal text-muted-foreground">
                  SKILL.md *
                </label>
                <textarea
                  id="skill-md-input"
                  value={formSkillMd}
                  onChange={(e) => setFormSkillMd(e.target.value)}
                  rows={14}
                  required
                  className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                />
              </div>
            </div>
          )}

          {skillModalTab === "preview" && (
            <div className="rounded-lg border border-border bg-card p-4">
              <MarkdownRenderer content={formSkillMd} />
            </div>
          )}

          {skillModalTab === "files" && (
            <div className="space-y-3">
              {!editingSkillId ? (
                <p className="text-xs text-muted-foreground">
                  Salve a skill primeiro para anexar arquivos auxiliares.
                </p>
              ) : (
                <>
                  {editingFiles.length > 0 && (
                    <div className="divide-y divide-border rounded-lg border border-border bg-card">
                      {editingFiles.map((f) => (
                        <div key={f.id} className="flex items-center justify-between gap-3 px-3 py-2">
                          <div className="min-w-0">
                            <div className="font-mono text-xs text-foreground truncate">{f.path}</div>
                            <div className="text-[11px] text-muted-foreground">
                              {f.mime_type} · {f.size_bytes} bytes
                            </div>
                          </div>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => void handleRemoveAuxFile(f.id)}
                          >
                            Excluir
                          </Button>
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2.5">
                    <div className="space-y-1">
                      <label htmlFor="aux-path-input" className="text-xs font-normal text-muted-foreground">
                        Caminho relativo
                      </label>
                      <ClearableInput
                        id="aux-path-input"
                        value={newFilePath}
                        onChange={(e) => setNewFilePath(e.target.value)}
                        onClear={() => setNewFilePath("")}
                        placeholder="references/guia.md"
                        className="font-mono"
                      />
                    </div>
                    <div className="space-y-1">
                      <label htmlFor="aux-content-input" className="text-xs font-normal text-muted-foreground">
                        Conteúdo
                      </label>
                      <textarea
                        id="aux-content-input"
                        value={newFileContent}
                        onChange={(e) => setNewFileContent(e.target.value)}
                        rows={6}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      disabled={!newFilePath.trim()}
                      onClick={() => void handleAddAuxFile()}
                      className="gap-1.5"
                    >
                      <IconFilePlus size={14} />
                      <span>Adicionar</span>
                    </Button>
                  </div>
                </>
              )}
            </div>
          )}

          {skillModalTab === "catalogs" && (
            <div className="space-y-2">
              {catalogs.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  Nenhum catálogo cadastrado neste workspace.
                </p>
              ) : (
                <div className="divide-y divide-border rounded-lg border border-border bg-card">
                  {catalogs.map((cat) => {
                    const checked = formCatalogIds.includes(cat.id);
                    return (
                      <button
                        key={cat.id}
                        type="button"
                        onClick={() =>
                          setFormCatalogIds((prev) =>
                            checked ? prev.filter((id) => id !== cat.id) : [...prev, cat.id]
                          )
                        }
                        className="w-full px-3 py-2 flex items-center justify-between gap-3 text-left hover:bg-muted/30"
                      >
                        <div>
                          <div className="text-xs font-semibold text-foreground">{cat.name}</div>
                          <div className="font-mono text-[11px] text-primary">{cat.mcp_path}</div>
                        </div>
                        <span
                          className={cn(
                            "h-5 w-5 rounded border flex items-center justify-center",
                            checked
                              ? "border-primary bg-primary text-primary-foreground"
                              : "border-border bg-background text-transparent"
                          )}
                        >
                          <IconCheck size={13} />
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </form>
      </Modal>

      {/* Modal Importar .zip */}
      <Modal
        open={importModalOpen}
        onClose={() => setImportModalOpen(false)}
        size="md"
        title="Importar"
        footer={
          <>
            <span className="text-xs text-muted-foreground">Máximo 5 MB (.zip)</span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setImportModalOpen(false)}>
                Cancelar
              </Button>
              <Button
                type="submit"
                form="skill-import-form"
                size="sm"
                disabled={importingZip || !importFile}
              >
                {importingZip ? "Importando..." : "Importar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="skill-import-form" onSubmit={(e) => void handleImportZip(e)} className="space-y-3">
          {importError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {importError}
            </div>
          )}
          <div className="space-y-1">
            <label htmlFor="skill-zip-input" className="text-xs font-normal text-muted-foreground">
              Pacote .zip (contendo SKILL.md) *
            </label>
            <input
              ref={fileInputRef}
              id="skill-zip-input"
              type="file"
              accept=".zip"
              onChange={(e) => setImportFile(e.target.files?.[0] || null)}
              className="block w-full text-xs text-foreground"
            />
          </div>
          {catalogs.length > 0 && (
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Vincular ao catálogo (opcional)
              </label>
              <SearchableSelect
                options={[
                  { value: "", label: "Nenhum" },
                  ...catalogs.map((c) => ({ value: c.id, label: c.name, subtitle: c.mcp_path })),
                ]}
                value={importCatalogId}
                onChange={setImportCatalogId}
                placeholder="Selecionar catálogo..."
              />
            </div>
          )}
          <div className="flex items-center justify-between pt-1">
            <span className="text-xs text-muted-foreground">Publicar na vitrine aberta</span>
            <Switch checked={importIsPublic} onCheckedChange={setImportIsPublic} />
          </div>
        </form>
      </Modal>

      {/* Modal Criar / Editar Catálogo */}
      <Modal
        open={catModalOpen}
        onClose={() => setCatModalOpen(false)}
        size="lg"
        title={editingCatId ? "Editar Catálogo" : "Novo Catálogo"}
        footer={
          <>
            <span className="font-mono text-xs text-primary">
              /mcp/{catSlug.trim().toLowerCase() || "slug"}
            </span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setCatModalOpen(false)}>
                Cancelar
              </Button>
              <Button
                type="submit"
                form="catalog-editor-form"
                size="sm"
                disabled={savingCat || !catName.trim() || !catSlug.trim()}
              >
                {savingCat ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="catalog-editor-form" onSubmit={(e) => void handleSaveCatalog(e)} className="space-y-3">
          {catError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {catError}
            </div>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label htmlFor="cat-name-input" className="text-xs font-normal text-muted-foreground">
                Nome *
              </label>
              <ClearableInput
                id="cat-name-input"
                value={catName}
                onChange={(e) => setCatName(e.target.value)}
                onClear={() => setCatName("")}
                placeholder="Ex: DevOps & Infra"
                required
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="cat-slug-input" className="text-xs font-normal text-muted-foreground">
                Slug do endpoint *
              </label>
              <ClearableInput
                id="cat-slug-input"
                value={catSlug}
                onChange={(e) => setCatSlug(e.target.value)}
                onClear={() => setCatSlug("")}
                placeholder="devops"
                className="font-mono"
                required
              />
            </div>
          </div>
          <div className="space-y-1">
            <label htmlFor="cat-desc-input" className="text-xs font-normal text-muted-foreground">
              Descrição
            </label>
            <ClearableInput
              id="cat-desc-input"
              value={catDesc}
              onChange={(e) => setCatDesc(e.target.value)}
              onClear={() => setCatDesc("")}
              placeholder="Skills especializadas para..."
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="cat-inst-input" className="text-xs font-normal text-muted-foreground">
              Instruções de conexão MCP (initialize)
            </label>
            <textarea
              id="cat-inst-input"
              value={catInstructions}
              onChange={(e) => setCatInstructions(e.target.value)}
              rows={4}
              placeholder="Instruções enviadas ao agente ao conectar neste MCP virtual..."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
              <span className="text-xs text-muted-foreground">Público</span>
              <Switch checked={catIsPublic} onCheckedChange={setCatIsPublic} />
            </div>
            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
              <span className="text-xs text-muted-foreground">Padrão (/mcp)</span>
              <Switch checked={catIsDefault} onCheckedChange={setCatIsDefault} />
            </div>
            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
              <span className="text-xs text-muted-foreground">Ativo</span>
              <Switch checked={catIsActive} onCheckedChange={setCatIsActive} />
            </div>
          </div>
          {skills.length > 0 && (
            <div className="space-y-1.5 pt-2">
              <label className="text-xs font-normal text-muted-foreground">
                Skills vinculadas ({catSkillIds.length})
              </label>
              <div className="divide-y divide-border rounded-lg border border-border bg-card">
                {skills.map((s) => {
                  const checked = catSkillIds.includes(s.id);
                  return (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() =>
                        setCatSkillIds((prev) =>
                          checked ? prev.filter((id) => id !== s.id) : [...prev, s.id]
                        )
                      }
                      className="w-full px-3 py-2 flex items-center justify-between gap-3 text-left hover:bg-muted/30"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-foreground truncate">{s.name}</div>
                        <div className="font-mono text-[11px] text-primary truncate">{s.slug}</div>
                      </div>
                      <span
                        className={cn(
                          "h-5 w-5 rounded border flex items-center justify-center shrink-0",
                          checked
                            ? "border-primary bg-primary text-primary-foreground"
                            : "border-border bg-background text-transparent"
                        )}
                      >
                        <IconCheck size={13} />
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </form>
      </Modal>

      {/* Modal Conectar MCP */}
      <Modal
        open={Boolean(connectCatalog)}
        onClose={() => setConnectCatalog(null)}
        size="lg"
        title="Conectar"
        subtitle={connectCatalog ? `${connectCatalog.name} (${connectCatalog.mcp_path})` : undefined}
        footer={
          <>
            <span className="text-xs text-muted-foreground">
              {connectCatalog?.is_public ? "Acesso aberto (somente leitura)" : "Requer X-API-Key"}
            </span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setConnectCatalog(null)}>
                Fechar
              </Button>
              <Button type="button" size="sm" onClick={() => void handleCopySnippet()} className="gap-1.5">
                {copiedSnippet ? <IconCheck size={14} /> : <IconCopy size={14} />}
                <span>{copiedSnippet ? "Copiado" : "Copiar"}</span>
              </Button>
            </div>
          </>
        }
      >
        {connectCatalog && (
          <div className="space-y-3">
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                URL Streamable HTTP
              </label>
              <div className="rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs text-primary break-all">
                {originUrl}
                {connectCatalog.mcp_path}
              </div>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                mcp_config.json
              </label>
              <pre className="rounded-md border border-border bg-muted/40 p-3 font-mono text-xs text-foreground whitespace-pre-wrap break-words">
                {buildMcpConfigSnippet(connectCatalog, originUrl)}
              </pre>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};

export default SkillsView;
