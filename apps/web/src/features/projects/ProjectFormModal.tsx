import React, { useEffect, useState } from "react";
import { IconFolders } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import {
  createProject,
  extractApiErrorMessage,
  type ProjectItem,
  type ProjectKind,
  type ProjectStatus,
  updateProject,
} from "./projectsApi";

export function suggestSlugFromName(raw: string): string {
  return raw
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 90);
}

export function suggestObsidianPath(domain: string, kind: ProjectKind): string {
  const cleanDomain = domain.trim().toLowerCase().replace(/^\/+|\/+$/g, "");
  if (!cleanDomain) return "";
  const folder = kind === "product" ? "Produtos" : "Projetos";
  return `5. Agêntico/${folder}/${cleanDomain}`;
}

export const PROJECT_KIND_OPTIONS: SearchableOption[] = [
  { value: "product", label: "Produto" },
  { value: "project", label: "Projeto" },
  { value: "infra", label: "Infraestrutura" },
  { value: "library", label: "Biblioteca / Framework" },
];

export const PROJECT_STATUS_OPTIONS: SearchableOption[] = [
  { value: "active", label: "Ativo" },
  { value: "paused", label: "Pausado" },
  { value: "maintenance", label: "Manutenção" },
  { value: "archived", label: "Arquivado" },
];

interface ProjectFormModalProps {
  open: boolean;
  workspaceId: string;
  project?: ProjectItem | null;
  onClose: () => void;
  onSaved: (saved: ProjectItem) => void;
}

export const ProjectFormModal: React.FC<ProjectFormModalProps> = ({
  open,
  workspaceId,
  project = null,
  onClose,
  onSaved,
}) => {
  const isEditing = Boolean(project);

  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [kind, setKind] = useState<ProjectKind>("project");
  const [status, setStatus] = useState<ProjectStatus>("active");
  const [domain, setDomain] = useState("");
  const [stack, setStack] = useState("");
  const [devPath, setDevPath] = useState("");
  const [executionHost, setExecutionHost] = useState("");
  const [prodPath, setProdPath] = useState("");
  const [gitRepoUrl, setGitRepoUrl] = useState("");
  const [obsidianPath, setObsidianPath] = useState("");
  const [description, setDescription] = useState("");

  const [slugEdited, setSlugEdited] = useState(false);
  const [prodPathEdited, setProdPathEdited] = useState(false);
  const [obsidianEdited, setObsidianEdited] = useState(false);

  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    if (project) {
      setName(project.name || "");
      setSlug(project.slug || "");
      setKind(project.kind || "project");
      setStatus(project.status || "active");
      setDomain(project.domain || "");
      setStack(project.stack || "");
      setDevPath(project.dev_path || "");
      setExecutionHost(project.execution_host || "");
      setProdPath(project.prod_path || "");
      setGitRepoUrl(project.git_repo_url || "");
      setObsidianPath(project.obsidian_path || "");
      setDescription(project.description || "");
      setSlugEdited(Boolean(project.slug));
      setProdPathEdited(Boolean(project.prod_path));
      setObsidianEdited(Boolean(project.obsidian_path));
    } else {
      setName("");
      setSlug("");
      setKind("project");
      setStatus("active");
      setDomain("");
      setStack("");
      setDevPath("");
      setExecutionHost("");
      setProdPath("");
      setGitRepoUrl("");
      setObsidianPath("");
      setDescription("");
      setSlugEdited(false);
      setProdPathEdited(false);
      setObsidianEdited(false);
    }
  }, [open, project]);

  const handleNameChange = (nextName: string) => {
    setName(nextName);
    if (!isEditing && !slugEdited) {
      setSlug(suggestSlugFromName(nextName));
    }
  };

  const applyDomainSuggestions = (nextDomain: string, nextKind: ProjectKind) => {
    const clean = nextDomain.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/\/+$/, "");
    if (!clean) {
      if (!prodPathEdited) setProdPath("");
      if (!obsidianEdited) setObsidianPath("");
      return;
    }
    const bare = clean.replace(/^dev-/, "");
    if (!prodPathEdited) setProdPath(`/var/www/${bare}`);
    if (!obsidianEdited) setObsidianPath(suggestObsidianPath(bare, nextKind));
  };

  const handleDomainChange = (nextDomain: string) => {
    setDomain(nextDomain);
    if (!isEditing) {
      applyDomainSuggestions(nextDomain, kind);
    }
  };

  const handleKindChange = (nextKindRaw: string) => {
    const nextKind = (nextKindRaw || "project") as ProjectKind;
    setKind(nextKind);
    if (!isEditing && !obsidianEdited && domain.trim()) {
      const bare = domain.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/\/+$/, "").replace(/^dev-/, "");
      setObsidianPath(suggestObsidianPath(bare, nextKind));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !name.trim()) return;
    setSaving(true);
    setErrorMsg(null);
    const payload = {
      name: name.trim(),
      slug: slug.trim() || null,
      kind,
      status,
      domain: domain.trim() || null,
      stack: stack.trim() || null,
      dev_path: devPath.trim() || null,
      execution_host: executionHost.trim().toLowerCase() || null,
      prod_path: prodPath.trim() || null,
      git_repo_url: gitRepoUrl.trim() || null,
      obsidian_path: obsidianPath.trim() || null,
      description: description.trim() || null,
    };
    try {
      const saved = project
        ? await updateProject(workspaceId, project.id, payload)
        : await createProject(workspaceId, payload);
      onSaved(saved);
    } catch (err: unknown) {
      setErrorMsg(extractApiErrorMessage(err, "Não foi possível salvar o projeto."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconFolders size={18} className="text-primary" />}
      title={isEditing ? `Editar Projeto — ${project?.name}` : "Novo Projeto"}
      subtitle="Cadastre o contexto de código, diretórios DEV/PROD e referências do produto."
      footer={
        <div className="flex w-full items-center justify-end gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onClose} disabled={saving}>
            Cancelar
          </Button>
          <Button
            type="submit"
            form="project-hub-form"
            size="sm"
            disabled={saving || name.trim().length < 2}
          >
            {saving ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <form id="project-hub-form" onSubmit={handleSubmit} className="space-y-4 text-xs">
        {errorMsg ? (
          <div
            role="alert"
            className="rounded-md border border-destructive/20 bg-destructive/10 p-2.5 text-destructive"
          >
            {errorMsg}
          </div>
        ) : null}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1">
            <label htmlFor="proj-name" className="text-xs font-medium text-foreground">
              Nome do Projeto *
            </label>
            <ClearableInput
              id="proj-name"
              placeholder="Ex: SoftForge Platform"
              value={name}
              onChange={(e) => handleNameChange(e.target.value)}
              onClear={() => handleNameChange("")}
              required
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-slug" className="text-xs font-medium text-foreground">
              Slug
            </label>
            <ClearableInput
              id="proj-slug"
              placeholder="ex: softforge-platform"
              value={slug}
              onChange={(e) => {
                setSlugEdited(true);
                setSlug(e.target.value);
              }}
              onClear={() => {
                setSlugEdited(false);
                setSlug("");
              }}
              className="font-mono"
            />
          </div>

          <div className="space-y-1">
            <span className="block text-xs font-medium text-foreground">Tipo</span>
            <SearchableSelect
              options={PROJECT_KIND_OPTIONS}
              value={kind}
              onChange={handleKindChange}
              clearable={false}
              placeholder="Tipo do projeto..."
            />
          </div>

          <div className="space-y-1">
            <span className="block text-xs font-medium text-foreground">Status</span>
            <SearchableSelect
              options={PROJECT_STATUS_OPTIONS}
              value={status}
              onChange={(val) => setStatus((val || "active") as ProjectStatus)}
              clearable={false}
              placeholder="Status..."
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-domain" className="text-xs font-medium text-foreground">
              Domínio
            </label>
            <ClearableInput
              id="proj-domain"
              placeholder="Ex: app.exemplo.com"
              value={domain}
              onChange={(e) => handleDomainChange(e.target.value)}
              onClear={() => handleDomainChange("")}
              className="font-mono"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-stack" className="text-xs font-medium text-foreground">
              Stack Tecnológica
            </label>
            <ClearableInput
              id="proj-stack"
              placeholder="Ex: FastAPI + React + PostgreSQL"
              value={stack}
              onChange={(e) => setStack(e.target.value)}
              onClear={() => setStack("")}
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-dev-path" className="text-xs font-medium text-foreground">
              Diretório DEV (opcional)
            </label>
            <ClearableInput
              id="proj-dev-path"
              placeholder="/var/www/dev-app.exemplo.com"
              value={devPath}
              onChange={(e) => setDevPath(e.target.value)}
              onClear={() => setDevPath("")}
              className="font-mono"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-execution-host" className="text-xs font-medium text-foreground">
              Servidor de execução (opcional)
            </label>
            <ClearableInput
              id="proj-execution-host"
              placeholder="Vazio usa o terminal deste servidor"
              value={executionHost}
              maxLength={64}
              onChange={(e) => setExecutionHost(e.target.value)}
              onClear={() => setExecutionHost("")}
              className="font-mono"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-prod-path" className="text-xs font-medium text-foreground">
              Diretório PROD (Somente referência)
            </label>
            <ClearableInput
              id="proj-prod-path"
              placeholder="/var/www/app.exemplo.com"
              value={prodPath}
              onChange={(e) => {
                setProdPathEdited(true);
                setProdPath(e.target.value);
              }}
              onClear={() => {
                setProdPathEdited(false);
                setProdPath("");
              }}
              className="font-mono"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-git" className="text-xs font-medium text-foreground">
              Repositório Git
            </label>
            <ClearableInput
              id="proj-git"
              placeholder="https://github.com/org/repo"
              value={gitRepoUrl}
              onChange={(e) => setGitRepoUrl(e.target.value)}
              onClear={() => setGitRepoUrl("")}
              className="font-mono"
            />
          </div>

          <div className="space-y-1">
            <label htmlFor="proj-obsidian" className="text-xs font-medium text-foreground">
              Caminho no Obsidian
            </label>
            <ClearableInput
              id="proj-obsidian"
              placeholder="5. Agêntico/Projetos/app.exemplo.com"
              value={obsidianPath}
              onChange={(e) => {
                setObsidianEdited(true);
                setObsidianPath(e.target.value);
              }}
              onClear={() => {
                setObsidianEdited(false);
                setObsidianPath("");
              }}
            />
          </div>
        </div>

        <div className="space-y-1">
          <label htmlFor="proj-desc" className="text-xs font-medium text-foreground">
            Descrição & Escopo
          </label>
          <textarea
            id="proj-desc"
            rows={3}
            placeholder="Resumo da arquitetura, objetivos e regras do projeto..."
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden"
          />
        </div>
      </form>
    </Modal>
  );
};
