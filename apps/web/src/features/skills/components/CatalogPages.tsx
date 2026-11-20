import React, { useEffect, useRef, useState } from "react";
import {
  IconArrowLeft,
  IconCheck,
  IconCopy,
  IconEdit,
  IconLock,
  IconPlugConnected,
  IconWorld,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import {
  extractApiError,
  type SkillCatalogItem,
  type SkillSummaryItem,
} from "./skillsTypes";

export type CatalogAgentClient = "claude" | "antigravity" | "codex";

export function buildCatalogAgentSnippet(
  client: CatalogAgentClient,
  catalog: Pick<SkillCatalogItem, "slug" | "mcp_path" | "is_public" | "is_default">,
  originUrl: string
): string {
  const cleanOrigin = (originUrl || "").replace(/\/+$/, "");
  const endpoint = `${cleanOrigin}${catalog.mcp_path}`;
  const serverKey =
    catalog.is_default && catalog.slug === "public" ? "skills-hub" : `skills-${catalog.slug}`;

  if (client === "claude") {
    if (catalog.is_public) {
      return `claude mcp add --transport http ${serverKey} ${endpoint}`;
    }
    return `claude mcp add --transport http --header "X-API-Key: SUA_CHAVE_API_SOFTFORGE" ${serverKey} ${endpoint}`;
  }

  if (client === "codex") {
    if (catalog.is_public) {
      return `[mcp_servers.${serverKey}]\nurl = "${endpoint}"`;
    }
    return `[mcp_servers.${serverKey}]\nurl = "${endpoint}"\nhttp_headers = { "X-API-Key" = "SUA_CHAVE_API_SOFTFORGE" }`;
  }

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
        [serverKey]: serverEntry,
      },
    },
    null,
    2
  );
}

export interface CatalogPostPageProps {
  catalog: SkillCatalogItem | null;
  skills: SkillSummaryItem[];
  loading: boolean;
  notFound: boolean;
  mcpOriginUrl: string;
  onBack: () => void;
  onEdit: () => void;
  onSelectSkill: (slug: string) => void;
}

export const CatalogPostPage: React.FC<CatalogPostPageProps> = ({
  catalog,
  skills,
  loading,
  notFound,
  mcpOriginUrl,
  onBack,
  onEdit,
  onSelectSkill,
}) => {
  const [agentTab, setAgentTab] = useState<CatalogAgentClient>("claude");
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [copiedSnippet, setCopiedSnippet] = useState(false);

  useEffect(() => {
    setCopiedUrl(false);
    setCopiedSnippet(false);
  }, [catalog?.slug]);

  if (loading && !catalog) {
    return (
      <div className="space-y-4" data-testid="catalog-post-loading">
        <div className="h-5 w-24 animate-pulse rounded bg-muted/50" />
        <div className="h-44 animate-pulse rounded-lg border border-border bg-card" />
        <div className="h-56 animate-pulse rounded-lg border border-border bg-card" />
      </div>
    );
  }

  if (notFound || !catalog) {
    return (
      <div className="mx-auto max-w-lg py-8" data-testid="catalog-post-not-found">
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              title="Catálogo não encontrado"
              description="Ele pode ter sido excluído ou não pertencer a este workspace."
              icon={<IconPlugConnected size={24} />}
              actionLabel="Voltar"
              onAction={onBack}
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  const cleanOrigin = mcpOriginUrl.replace(/\/+$/, "");
  const endpointUrl = `${cleanOrigin}${catalog.mcp_path}`;
  const snippet = buildCatalogAgentSnippet(agentTab, catalog, cleanOrigin);
  const linkedSkills = skills.filter((s) => (catalog.skill_ids || []).includes(s.id));

  const copyValue = async (value: string, onDone: () => void) => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(value);
        onDone();
      }
    } catch {
      // ignora restrições de área de transferência em ambientes headless
    }
  };

  return (
    <article className="space-y-5" data-testid="catalog-post-page">
      <div>
        <button
          type="button"
          onClick={onBack}
          data-testid="catalog-post-back-btn"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
        >
          <IconArrowLeft size={14} />
          <span>Catálogos</span>
        </button>
      </div>

      <header className="rounded-lg border border-border bg-card p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 font-medium text-foreground">
            {catalog.is_public ? <IconWorld size={13} /> : <IconLock size={13} />}
            <span>{catalog.is_public ? "Catálogo público" : "Catálogo privado"}</span>
          </span>
          <span className="font-mono text-primary">@{catalog.slug}</span>
          {catalog.is_default && (
            <>
              <span>·</span>
              <span className="font-mono">Padrão (/mcp)</span>
            </>
          )}
          <span>·</span>
          <span>{catalog.is_active ? "Ativo" : "Inativo"}</span>
        </div>

        <div className="space-y-1.5">
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground">
            {catalog.name}
          </h1>
          {catalog.description && (
            <p className="text-sm text-muted-foreground leading-relaxed">{catalog.description}</p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 border-t border-border/70 pt-3 text-xs text-muted-foreground">
          <span className="font-mono text-primary break-all">{endpointUrl}</span>
          <span>·</span>
          <span>{linkedSkills.length} skill(s) vinculada(s)</span>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <Button
            type="button"
            size="sm"
            onClick={() =>
              void copyValue(endpointUrl, () => {
                setCopiedUrl(true);
                window.setTimeout(() => setCopiedUrl(false), 1800);
              })
            }
            className="gap-1.5"
          >
            {copiedUrl ? <IconCheck size={14} /> : <IconCopy size={14} />}
            <span>{copiedUrl ? "Copiado" : "Copiar"}</span>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onEdit}
            data-testid="catalog-post-edit-btn"
            className="gap-1.5"
          >
            <IconEdit size={14} />
            <span>Editar</span>
          </Button>
        </div>
      </header>

      <Card data-testid="catalog-connect-section">
        <CardHeader className="pb-3">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <CardTitle className="text-sm font-bold">Conectar via MCP (Streamable HTTP)</CardTitle>
              <CardDescription className="text-xs">
                {catalog.is_public
                  ? "Acesso aberto (somente leitura) para descobrir com search_skills e ler SKILL.md."
                  : "Catálogo privado — requer cabeçalho X-API-Key válida do Workspace (/api-keys)."}
              </CardDescription>
            </div>
            <span className="rounded-md border border-border bg-muted/40 px-2.5 py-1 font-mono text-xs text-primary break-all">
              {endpointUrl}
            </span>
          </div>
        </CardHeader>

        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
            <div className="flex items-center gap-1" role="tablist">
              {(
                [
                  ["claude", "Claude Code"],
                  ["antigravity", "Antigravity"],
                  ["codex", "OpenAI Codex"],
                ] as const
              ).map(([id, title]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={agentTab === id}
                  onClick={() => {
                    setAgentTab(id);
                    setCopiedSnippet(false);
                  }}
                  className={cn(
                    "rounded-md px-3 py-1 text-xs font-medium transition-colors",
                    agentTab === id
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted/40 text-muted-foreground hover:text-foreground"
                  )}
                >
                  {title}
                </button>
              ))}
            </div>

            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                void copyValue(snippet, () => {
                  setCopiedSnippet(true);
                  window.setTimeout(() => setCopiedSnippet(false), 1800);
                })
              }
              className="h-7 px-2.5 text-xs gap-1.5"
            >
              {copiedSnippet ? <IconCheck size={13} /> : <IconCopy size={13} />}
              <span>{copiedSnippet ? "Copiado" : "Copiar"}</span>
            </Button>
          </div>

          <pre className="rounded-md border border-border bg-muted/30 p-3 font-mono text-xs text-foreground whitespace-pre-wrap break-words">
            {snippet}
          </pre>

          <p className="text-[11px] text-muted-foreground">
            Superfícies expostas: tools (search_skills, get_skill, get_skill_file, download_skill),
            resources (skill://&lt;slug&gt;/SKILL.md) e prompts (/&lt;slug&gt;).
          </p>
        </CardContent>
      </Card>

      {catalog.instructions.trim() && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-bold">Instruções de inicialização MCP</CardTitle>
          </CardHeader>
          <CardContent>
            <pre className="rounded-md border border-border bg-muted/30 p-3 font-mono text-xs text-foreground whitespace-pre-wrap break-words">
              {catalog.instructions}
            </pre>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-bold">
            Skills vinculadas ({linkedSkills.length})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {linkedSkills.length === 0 ? (
            <div className="flex items-center justify-between gap-3 py-2">
              <p className="text-xs text-muted-foreground">
                Nenhuma skill vinculada a este catálogo.
              </p>
              <Button type="button" variant="outline" size="sm" onClick={onEdit}>
                Editar
              </Button>
            </div>
          ) : (
            <div className="divide-y divide-border rounded-lg border border-border bg-card">
              {linkedSkills.map((skill) => (
                <button
                  key={skill.id}
                  type="button"
                  onClick={() => onSelectSkill(skill.slug)}
                  className="w-full px-3 py-2.5 flex items-center justify-between gap-3 text-left hover:bg-muted/30 transition-colors"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-foreground truncate">
                      {skill.name}
                    </div>
                    <div className="font-mono text-[11px] text-primary truncate">{skill.slug}</div>
                  </div>
                  <span className="font-mono text-xs text-muted-foreground shrink-0">
                    v{skill.version}
                  </span>
                </button>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </article>
  );
};

export interface CatalogEditorPageProps {
  workspaceId: string;
  mode: "create" | "edit";
  initialCatalog: SkillCatalogItem | null;
  skills: SkillSummaryItem[];
  loading: boolean;
  notFound: boolean;
  onSaved: (savedCatalog: SkillCatalogItem) => Promise<void>;
  onCancel: () => void;
}

export const CatalogEditorPage: React.FC<CatalogEditorPageProps> = ({
  workspaceId,
  mode,
  initialCatalog,
  skills,
  loading,
  notFound,
  onSaved,
  onCancel,
}) => {
  const [catSlug, setCatSlug] = useState("");
  const [catName, setCatName] = useState("");
  const [catDesc, setCatDesc] = useState("");
  const [catInstructions, setCatInstructions] = useState("");
  const [catIsPublic, setCatIsPublic] = useState(false);
  const [catIsDefault, setCatIsDefault] = useState(false);
  const [catIsActive, setCatIsActive] = useState(true);
  const [catSkillIds, setCatSkillIds] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const syncedKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (mode === "create") {
      if (syncedKeyRef.current !== "__create__") {
        syncedKeyRef.current = "__create__";
        setCatSlug("");
        setCatName("");
        setCatDesc("");
        setCatInstructions("");
        setCatIsPublic(false);
        setCatIsDefault(false);
        setCatIsActive(true);
        setCatSkillIds([]);
        setErrorMsg(null);
      }
      return;
    }

    if (initialCatalog && syncedKeyRef.current !== initialCatalog.id) {
      syncedKeyRef.current = initialCatalog.id;
      setCatSlug(initialCatalog.slug);
      setCatName(initialCatalog.name);
      setCatDesc(initialCatalog.description);
      setCatInstructions(initialCatalog.instructions);
      setCatIsPublic(initialCatalog.is_public);
      setCatIsDefault(initialCatalog.is_default);
      setCatIsActive(initialCatalog.is_active);
      setCatSkillIds(initialCatalog.skill_ids || []);
      setErrorMsg(null);
    }
  }, [mode, initialCatalog]);

  if (mode === "edit" && loading && !initialCatalog) {
    return (
      <div className="space-y-4" data-testid="catalog-editor-loading">
        <div className="h-5 w-24 animate-pulse rounded bg-muted/50" />
        <div className="h-96 animate-pulse rounded-lg border border-border bg-card" />
      </div>
    );
  }

  if (mode === "edit" && (notFound || !initialCatalog)) {
    return (
      <div className="mx-auto max-w-lg py-8" data-testid="catalog-editor-not-found">
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              title="Catálogo não encontrado"
              description="Ele pode ter sido excluído ou não pertencer a este workspace."
              icon={<IconPlugConnected size={24} />}
              actionLabel="Voltar"
              onAction={onCancel}
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  const catalogId = mode === "edit" ? initialCatalog?.id ?? null : null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErrorMsg(null);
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
      const res = catalogId
        ? await AXIOS_INSTANCE.put<SkillCatalogItem>(
            `/api/v1/workspaces/${workspaceId}/skills/catalogs/${catalogId}`,
            payload
          )
        : await AXIOS_INSTANCE.post<SkillCatalogItem>(
            `/api/v1/workspaces/${workspaceId}/skills/catalogs`,
            payload
          );
      syncedKeyRef.current = res.data.id;
      await onSaved(res.data);
    } catch (err: unknown) {
      setErrorMsg(extractApiError(err, "Não foi possível salvar o catálogo."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="space-y-4" data-testid="catalog-editor-page">
      <div>
        <button
          type="button"
          onClick={onCancel}
          data-testid="catalog-editor-back-btn"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
        >
          <IconArrowLeft size={14} />
          <span>{mode === "edit" && initialCatalog ? initialCatalog.name : "Catálogos"}</span>
        </button>
      </div>

      <form id="catalog-editor-form" onSubmit={(e) => void handleSubmit(e)}>
        <Card>
          <CardHeader className="border-b border-border pb-4">
            <CardTitle className="text-lg sm:text-xl font-bold tracking-tight">
              {mode === "edit" && initialCatalog ? `Editar: ${initialCatalog.name}` : "Novo Catálogo"}
            </CardTitle>
            <CardDescription className="text-xs">
              Defina o endpoint MCP virtual, instruções de inicialização e as skills vinculadas.
            </CardDescription>
          </CardHeader>

          <CardContent className="pt-5 space-y-4">
            {errorMsg && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                {errorMsg}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <label
                  htmlFor="cat-name-input"
                  className="text-xs font-normal text-muted-foreground"
                >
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
                <label
                  htmlFor="cat-slug-input"
                  className="text-xs font-normal text-muted-foreground"
                >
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
              <label
                htmlFor="cat-desc-input"
                className="text-xs font-normal text-muted-foreground"
              >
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
              <label
                htmlFor="cat-inst-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Instruções de conexão MCP (initialize)
              </label>
              <textarea
                id="cat-inst-input"
                value={catInstructions}
                onChange={(e) => setCatInstructions(e.target.value)}
                rows={5}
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
                          <div className="text-xs font-semibold text-foreground truncate">
                            {s.name}
                          </div>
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
          </CardContent>

          <div className="border-t border-border bg-muted/20 px-5 py-3 flex items-center justify-between gap-3 rounded-b-lg">
            <span className="font-mono text-xs text-primary">
              /mcp/{catSlug.trim().toLowerCase() || "slug"}
            </span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={onCancel}>
                Cancelar
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={saving || !catName.trim() || !catSlug.trim()}
              >
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </div>
        </Card>
      </form>
    </section>
  );
};
