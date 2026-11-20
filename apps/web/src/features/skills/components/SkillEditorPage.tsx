import React, { useEffect, useRef, useState } from "react";
import {
  IconArrowLeft,
  IconBook2,
  IconCheck,
  IconEye,
  IconFilePlus,
  IconTrash,
  IconUpload,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { stripSkillFrontmatter } from "./SkillPostArticle";
import {
  DEFAULT_SKILL_TEMPLATE,
  extractApiError,
  type SkillCatalogItem,
  type SkillDetailItem,
  type SkillFileItem,
} from "./skillsTypes";

export type SkillEditorTab = "editor" | "preview" | "files" | "catalogs";

export interface SkillEditorPageProps {
  workspaceId: string;
  mode: "create" | "edit";
  initialSkill: SkillDetailItem | null;
  loading: boolean;
  notFound: boolean;
  catalogs: SkillCatalogItem[];
  onSaved: (savedSkill: SkillDetailItem) => Promise<void>;
  onCancel: () => void;
  onViewPost?: (slug: string) => void;
  onGoImport: () => void;
  onFilesChanged?: () => Promise<void>;
}

export const SkillEditorPage: React.FC<SkillEditorPageProps> = ({
  workspaceId,
  mode,
  initialSkill,
  loading,
  notFound,
  catalogs,
  onSaved,
  onCancel,
  onViewPost,
  onGoImport,
  onFilesChanged,
}) => {
  const [activeTab, setActiveTab] = useState<SkillEditorTab>("editor");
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
  const [saving, setSaving] = useState(false);
  const [addingFile, setAddingFile] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const syncedKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (mode === "create") {
      if (syncedKeyRef.current !== "__create__") {
        syncedKeyRef.current = "__create__";
        setActiveTab("editor");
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
        setErrorMsg(null);
      }
      return;
    }

    if (initialSkill && syncedKeyRef.current !== initialSkill.id) {
      syncedKeyRef.current = initialSkill.id;
      setActiveTab("editor");
      setFormSlug(initialSkill.slug);
      setFormName(initialSkill.name);
      setFormDesc(initialSkill.description);
      setFormTags((initialSkill.tags || []).join(", "));
      setFormVersion(initialSkill.version || "1.0.0");
      setFormSkillMd(initialSkill.skill_md);
      setFormIsPublic(initialSkill.is_public);
      setFormCatalogIds((initialSkill.catalogs || []).map((c) => c.id));
      setEditingFiles(initialSkill.files || []);
      setNewFilePath("");
      setNewFileContent("");
      setErrorMsg(null);
    }
  }, [mode, initialSkill]);

  if (mode === "edit" && loading && !initialSkill) {
    return (
      <div className="space-y-4" data-testid="skill-editor-loading">
        <div className="h-5 w-24 animate-pulse rounded bg-muted/50" />
        <div className="h-96 animate-pulse rounded-lg border border-border bg-card" />
      </div>
    );
  }

  if (mode === "edit" && (notFound || !initialSkill)) {
    return (
      <div className="mx-auto max-w-lg py-8" data-testid="skill-editor-not-found">
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              title="Skill não encontrada"
              description="Ela pode ter sido excluída ou pertencer a outro workspace."
              icon={<IconBook2 size={24} />}
              actionLabel="Voltar"
              onAction={onCancel}
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  const skillId = mode === "edit" ? initialSkill?.id ?? null : null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErrorMsg(null);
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
      const res = skillId
        ? await AXIOS_INSTANCE.put<SkillDetailItem>(
            `/api/v1/workspaces/${workspaceId}/skills/${skillId}`,
            payload
          )
        : await AXIOS_INSTANCE.post<SkillDetailItem>(
            `/api/v1/workspaces/${workspaceId}/skills`,
            payload
          );
      syncedKeyRef.current = res.data.id;
      await onSaved(res.data);
    } catch (err: unknown) {
      setErrorMsg(extractApiError(err, "Não foi possível salvar a skill."));
    } finally {
      setSaving(false);
    }
  };

  const handleAddAuxFile = async () => {
    if (!skillId || !newFilePath.trim()) return;
    setAddingFile(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<SkillFileItem>(
        `/api/v1/workspaces/${workspaceId}/skills/${skillId}/files`,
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
      if (onFilesChanged) {
        await onFilesChanged();
      }
    } catch (err: unknown) {
      setErrorMsg(extractApiError(err, "Falha ao adicionar arquivo."));
    } finally {
      setAddingFile(false);
    }
  };

  const handleRemoveAuxFile = async (fileId: string) => {
    if (!skillId) return;
    setErrorMsg(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/skills/${skillId}/files/${fileId}`
      );
      setEditingFiles((prev) => prev.filter((f) => f.id !== fileId));
      if (onFilesChanged) {
        await onFilesChanged();
      }
    } catch (err: unknown) {
      setErrorMsg(extractApiError(err, "Falha ao excluir arquivo auxiliar."));
    }
  };

  return (
    <section className="space-y-4" data-testid="skill-editor-page">
      <div>
        <button
          type="button"
          onClick={onCancel}
          data-testid="skill-editor-back-btn"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
        >
          <IconArrowLeft size={14} />
          <span>{mode === "edit" && initialSkill ? initialSkill.name : "Skills"}</span>
        </button>
      </div>

      <form id="skill-editor-form" onSubmit={(e) => void handleSubmit(e)}>
        <Card>
          <CardHeader className="border-b border-border pb-4">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div className="min-w-0">
                <CardTitle className="text-lg sm:text-xl font-bold tracking-tight truncate">
                  {mode === "edit" && initialSkill ? `Editar: ${initialSkill.name}` : "Nova Skill"}
                </CardTitle>
                <CardDescription className="text-xs">
                  Configure os metadados, conteúdo SKILL.md, arquivos auxiliares e catálogos.
                </CardDescription>
              </div>
              <div className="flex items-center gap-3 shrink-0">
                {mode === "edit" && initialSkill && onViewPost && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => onViewPost(initialSkill.slug)}
                    className="h-8 text-xs gap-1.5"
                  >
                    <IconEye size={14} />
                    <span>Visualizar</span>
                  </Button>
                )}
                <div className="flex items-center gap-2 rounded-md border border-border bg-muted/30 px-3 py-1.5 text-xs text-muted-foreground">
                  <span>Pública</span>
                  <Switch checked={formIsPublic} onCheckedChange={setFormIsPublic} />
                </div>
              </div>
            </div>

            <div className="pt-3">
              <div
                role="tablist"
                className="inline-flex flex-wrap items-center gap-1 rounded-md bg-muted/60 p-0.5 border border-border/60"
              >
                {(
                  [
                    { id: "editor", label: "Editor" },
                    { id: "preview", label: "Preview" },
                    { id: "files", label: `Arquivos (${editingFiles.length})` },
                    { id: "catalogs", label: `Catálogos (${formCatalogIds.length})` },
                  ] as Array<{ id: SkillEditorTab; label: string }>
                ).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={activeTab === tab.id}
                    onClick={() => setActiveTab(tab.id)}
                    className={cn(
                      "rounded px-3 py-1 text-xs font-medium transition-colors",
                      activeTab === tab.id
                        ? "bg-background text-primary shadow-2xs border border-border"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>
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

            {activeTab === "editor" && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="space-y-1">
                    <label
                      htmlFor="skill-name-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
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
                    <label
                      htmlFor="skill-slug-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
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
                    <label
                      htmlFor="skill-version-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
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
                    <label
                      htmlFor="skill-desc-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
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
                    <label
                      htmlFor="skill-tags-input"
                      className="text-xs font-normal text-muted-foreground"
                    >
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
                  <label
                    htmlFor="skill-md-input"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    SKILL.md *
                  </label>
                  <textarea
                    id="skill-md-input"
                    value={formSkillMd}
                    onChange={(e) => setFormSkillMd(e.target.value)}
                    rows={18}
                    required
                    className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                  />
                </div>
              </div>
            )}

            {activeTab === "preview" && (
              <div className="rounded-lg border border-border bg-background p-5">
                <MarkdownRenderer content={stripSkillFrontmatter(formSkillMd) || formSkillMd} size="base" />
              </div>
            )}

            {activeTab === "files" && (
              <div className="space-y-4">
                {!skillId ? (
                  <div className="rounded-lg border border-border bg-muted/20 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                    <p className="text-xs text-muted-foreground">
                      Salve a skill primeiro para anexar arquivos auxiliares ou importe diretamente um pacote .zip completo.
                    </p>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={onGoImport}
                      className="gap-1.5 shrink-0"
                    >
                      <IconUpload size={14} />
                      <span>Importar</span>
                    </Button>
                  </div>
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
                              className="gap-1.5"
                            >
                              <IconTrash size={13} />
                              <span>Excluir</span>
                            </Button>
                          </div>
                        ))}
                      </div>
                    )}

                    <div className="rounded-lg border border-border bg-muted/20 p-4 space-y-3">
                      <div className="space-y-1">
                        <label
                          htmlFor="aux-path-input"
                          className="text-xs font-normal text-muted-foreground"
                        >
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
                        <label
                          htmlFor="aux-content-input"
                          className="text-xs font-normal text-muted-foreground"
                        >
                          Conteúdo
                        </label>
                        <textarea
                          id="aux-content-input"
                          value={newFileContent}
                          onChange={(e) => setNewFileContent(e.target.value)}
                          rows={8}
                          className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                        />
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        disabled={addingFile || !newFilePath.trim()}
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

            {activeTab === "catalogs" && (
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
                          className="w-full px-3 py-2.5 flex items-center justify-between gap-3 text-left hover:bg-muted/30"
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
          </CardContent>

          <div className="border-t border-border bg-muted/20 px-5 py-3 flex flex-wrap items-center justify-between gap-3 rounded-b-lg">
            <span className="text-xs text-muted-foreground">Formato padrão agentskills.io</span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={onCancel}>
                Cancelar
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={saving || !formName.trim() || !formSkillMd.trim()}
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
