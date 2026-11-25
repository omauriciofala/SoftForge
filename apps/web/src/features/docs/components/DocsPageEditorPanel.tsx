import React, { useEffect, useRef, useState } from "react";
import {
  IconArrowLeft,
  IconBold,
  IconCode,
  IconColumns,
  IconDeviceFloppy,
  IconEdit,
  IconEye,
  IconHeading,
  IconHistory,
  IconItalic,
  IconLink,
  IconList,
  IconLock,
  IconPhoto,
  IconQuote,
  IconRestore,
  IconTable,
  IconWorld,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { cn } from "@/lib/utils";
import {
  docsApi,
  type DocsChapter,
  type DocsPageDetail,
  type DocsPagePayload,
  type DocsPageRevisionDetail,
  type DocsPageRevisionSummary,
  type DocsPageStatus,
  type DocsVisibility,
} from "../docsApi";
import { DocsMarkdownContent } from "./DocsMarkdownContent";
import { DocsStoragePickerModal } from "./DocsStoragePickerModal";

export interface DocsPageEditorPanelProps {
  workspaceId: string;
  bookId: string;
  bookName: string;
  bookVisibility: DocsVisibility;
  chapters: DocsChapter[];
  initialPage: DocsPageDetail | null;
  defaultChapterId?: string | null;
  onCancel: () => void;
  onSaved: (saved: DocsPageDetail) => void;
}

type EditorMode = "split" | "edit" | "preview";

export const DocsPageEditorPanel: React.FC<DocsPageEditorPanelProps> = ({
  workspaceId,
  bookId,
  bookName,
  bookVisibility,
  chapters,
  initialPage,
  defaultChapterId = null,
  onCancel,
  onSaved,
}) => {
  const isEditing = Boolean(initialPage?.id);
  const [title, setTitle] = useState(initialPage?.title || "");
  const [slug, setSlug] = useState(initialPage?.slug || "");
  const [summary, setSummary] = useState(initialPage?.summary || "");
  const [chapterId, setChapterId] = useState<string>(
    initialPage?.chapter_id ?? defaultChapterId ?? ""
  );
  const [visibility, setVisibility] = useState<DocsVisibility>(
    initialPage?.visibility ?? bookVisibility
  );
  const [status, setStatus] = useState<DocsPageStatus>(initialPage?.status ?? "published");
  const [sortOrder, setSortOrder] = useState<number>(initialPage?.sort_order ?? 0);
  const [tagsRaw, setTagsRaw] = useState<string>((initialPage?.tags || []).join(", "));
  const [contentMd, setContentMd] = useState<string>(initialPage?.content_md || "");
  const [changeNote, setChangeNote] = useState<string>("");
  const [mode, setMode] = useState<EditorMode>("split");
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [storageOpen, setStorageOpen] = useState(false);
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [revisions, setRevisions] = useState<DocsPageRevisionSummary[]>([]);
  const [selectedRevision, setSelectedRevision] = useState<DocsPageRevisionDetail | null>(null);
  const [loadingRevisions, setLoadingRevisions] = useState(false);
  const [restoringRev, setRestoringRev] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    setTitle(initialPage?.title || "");
    setSlug(initialPage?.slug || "");
    setSummary(initialPage?.summary || "");
    setChapterId(initialPage?.chapter_id ?? defaultChapterId ?? "");
    setVisibility(initialPage?.visibility ?? bookVisibility);
    setStatus(initialPage?.status ?? "published");
    setSortOrder(initialPage?.sort_order ?? 0);
    setTagsRaw((initialPage?.tags || []).join(", "));
    setContentMd(initialPage?.content_md || "");
    setChangeNote("");
    setSelectedRevision(null);
  }, [initialPage, defaultChapterId, bookVisibility]);

  const insertMarkdownSnippet = (before: string, after = "", placeholder = "") => {
    const el = textareaRef.current;
    if (!el) {
      setContentMd((prev) => `${prev}${prev.endsWith("\n") || !prev ? "" : "\n"}${before}${placeholder}${after}`);
      return;
    }
    const start = el.selectionStart ?? contentMd.length;
    const end = el.selectionEnd ?? contentMd.length;
    const selected = contentMd.slice(start, end) || placeholder;
    const nextVal = contentMd.slice(0, start) + before + selected + after + contentMd.slice(end);
    setContentMd(nextVal);
    window.setTimeout(() => {
      el.focus();
      const cursor = start + before.length + selected.length;
      el.setSelectionRange(cursor, cursor);
    }, 10);
  };

  const openRevisionsModal = async () => {
    if (!initialPage?.id) return;
    setRevisionsOpen(true);
    setLoadingRevisions(true);
    try {
      const list = await docsApi.listPageRevisions(workspaceId, initialPage.id);
      setRevisions(list);
      if (list.length > 0) {
        const firstDet = await docsApi.getPageRevision(workspaceId, initialPage.id, list[0].id);
        setSelectedRevision(firstDet);
      }
    } catch {
      setErrorMsg("Não foi possível carregar o histórico de revisões.");
    } finally {
      setLoadingRevisions(false);
    }
  };

  const handleSelectRevision = async (revId: string) => {
    if (!initialPage?.id) return;
    try {
      const det = await docsApi.getPageRevision(workspaceId, initialPage.id, revId);
      setSelectedRevision(det);
    } catch {
      // ignore
    }
  };

  const handleRestoreRevision = async () => {
    if (!initialPage?.id || !selectedRevision) return;
    setRestoringRev(true);
    try {
      const res = await docsApi.restorePageRevision(
        workspaceId,
        initialPage.id,
        selectedRevision.id
      );
      setRevisionsOpen(false);
      onSaved(res.page);
    } catch {
      setErrorMsg("Falha ao restaurar a revisão selecionada.");
    } finally {
      setRestoringRev(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setErrorMsg("Informe o título da página.");
      return;
    }
    setSaving(true);
    setErrorMsg(null);
    const parsedTags = tagsRaw
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    const payload: DocsPagePayload = {
      slug: slug.trim() || undefined,
      chapter_id: chapterId || null,
      clear_chapter: isEditing && !chapterId,
      title: title.trim(),
      summary: summary.trim(),
      content_md: contentMd,
      visibility,
      status,
      sort_order: Number(sortOrder) || 0,
      tags: parsedTags,
      change_note: changeNote.trim() || (isEditing ? "Atualização no editor" : "Versão inicial"),
    };
    try {
      const saved = initialPage?.id
        ? await docsApi.updatePage(workspaceId, initialPage.id, payload)
        : await docsApi.createPage(workspaceId, bookId, payload);
      onSaved(saved);
    } catch {
      setErrorMsg("Erro ao salvar a página. Verifique o slug e tente novamente.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={(e) => void handleSave(e)} className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div className="flex items-center gap-3">
          <Button type="button" variant="outline" size="sm" onClick={onCancel} className="h-8 gap-1.5 text-xs">
            <IconArrowLeft size={14} />
            <span>Voltar para {bookName}</span>
          </Button>
          <div>
            <h2 className="text-base font-bold text-foreground">
              {isEditing ? `Editando: ${initialPage?.title}` : "Nova Página Markdown"}
            </h2>
            {isEditing && initialPage && (
              <p className="text-[11px] text-muted-foreground">
                Revisão atual: v{initialPage.current_revision_number} · /{initialPage.slug}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isEditing && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void openRevisionsModal()}
              className="h-8 gap-1.5 text-xs"
            >
              <IconHistory size={14} />
              <span>Revisões ({initialPage?.revisions_count ?? 1})</span>
            </Button>
          )}
          <Button type="submit" size="sm" disabled={saving} className="h-8 gap-1.5 text-xs">
            <IconDeviceFloppy size={14} />
            <span>{saving ? "Salvando..." : "Salvar"}</span>
          </Button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      {/* Metadados da Página */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3 rounded-lg border border-border bg-card p-4">
        <div className="md:col-span-5 space-y-1">
          <label className="text-xs font-medium text-foreground">Título</label>
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Ex.: Início Rápido da API"
            className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
          />
        </div>
        <div className="md:col-span-3 space-y-1">
          <label className="text-xs font-medium text-foreground">Slug URL</label>
          <input
            type="text"
            value={slug}
            onChange={(e) => setSlug(e.target.value)}
            placeholder="gerado-automaticamente"
            className="w-full h-9 rounded-md border border-input bg-background px-3 font-mono text-xs"
          />
        </div>
        <div className="md:col-span-4 space-y-1">
          <label className="text-xs font-medium text-foreground">Capítulo</label>
          <select
            value={chapterId}
            onChange={(e) => setChapterId(e.target.value)}
            className="w-full h-9 rounded-md border border-input bg-background px-2.5 text-xs"
          >
            <option value="">Sem capítulo (página direta no livro)</option>
            {chapters.map((ch) => (
              <option key={ch.id} value={ch.id}>
                {ch.name}
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-4 space-y-1">
          <label className="text-xs font-medium text-foreground">Resumo curto</label>
          <input
            type="text"
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
            placeholder="Descrição exibida nos cards e llms.txt"
            className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
          />
        </div>
        <div className="md:col-span-2 space-y-1">
          <label className="text-xs font-medium text-foreground">Visibilidade</label>
          <button
            type="button"
            onClick={() => setVisibility((v) => (v === "public" ? "internal" : "public"))}
            className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs flex items-center justify-between hover:bg-muted"
          >
            <span className="inline-flex items-center gap-1.5 font-medium">
              {visibility === "public" ? <IconWorld size={14} className="text-primary" /> : <IconLock size={14} />}
              <span>{visibility === "public" ? "Pública" : "Interna"}</span>
            </span>
          </button>
        </div>
        <div className="md:col-span-2 space-y-1">
          <label className="text-xs font-medium text-foreground">Status</label>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value as DocsPageStatus)}
            className="w-full h-9 rounded-md border border-input bg-background px-2.5 text-xs"
          >
            <option value="published">Publicado</option>
            <option value="draft">Rascunho</option>
          </select>
        </div>
        <div className="md:col-span-1 space-y-1">
          <label className="text-xs font-medium text-foreground">Ordem</label>
          <input
            type="number"
            value={sortOrder}
            onChange={(e) => setSortOrder(Number(e.target.value))}
            className="w-full h-9 rounded-md border border-input bg-background px-2 text-xs"
          />
        </div>
        <div className="md:col-span-3 space-y-1">
          <label className="text-xs font-medium text-foreground">Tags (separadas por vírgula)</label>
          <input
            type="text"
            value={tagsRaw}
            onChange={(e) => setTagsRaw(e.target.value)}
            placeholder="api, guia, webhooks"
            className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
          />
        </div>
        <div className="md:col-span-12 space-y-1">
          <label className="text-xs font-medium text-foreground">Nota da revisão</label>
          <input
            type="text"
            value={changeNote}
            onChange={(e) => setChangeNote(e.target.value)}
            placeholder="Descreva brevemente esta alteração para o histórico de revisões"
            className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
          />
        </div>
      </div>

      {/* Barra de Formatação Markdown + Alternador Split-View */}
      <div className="rounded-xl border border-border bg-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/30 px-3 py-2">
          <div className="flex flex-wrap items-center gap-1">
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("## ", "", "Título de Seção")} className="h-7 px-2 text-xs" title="Cabeçalho H2">
              <IconHeading size={14} />
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("**", "**", "negrito")} className="h-7 px-2 text-xs" title="Negrito">
              <IconBold size={14} />
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("*", "*", "itálico")} className="h-7 px-2 text-xs" title="Itálico">
              <IconItalic size={14} />
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("`", "`", "codigo")} className="h-7 px-2 text-xs" title="Código inline">
              <IconCode size={14} />
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("\n```bash\n", "\n```\n", "curl -s https://docs.redepronta.com/llms.txt")} className="h-7 px-2 text-xs" title="Bloco de Código">
              <span>{"```"}</span>
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("\n- ", "", "Item da lista")} className="h-7 px-2 text-xs" title="Lista">
              <IconList size={14} />
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("\n> [!NOTE]\n> ", "\n", "Observação importante")} className="h-7 px-2 text-xs" title="Callout / Citação">
              <IconQuote size={14} />
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("\n| Campo | Tipo | Descrição |\n| :--- | :--- | :--- |\n| `id` | string | Identificador |\n", "", "")} className="h-7 px-2 text-xs" title="Tabela GFM">
              <IconTable size={14} />
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => insertMarkdownSnippet("[", "](https://docs.redepronta.com)", "Link")} className="h-7 px-2 text-xs" title="Link">
              <IconLink size={14} />
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setStorageOpen(true)}
              className="h-7 px-2.5 text-xs gap-1.5 ml-1"
            >
              <IconPhoto size={14} className="text-primary" />
              <span>Inserir do Arquivos</span>
            </Button>
          </div>

          <div className="inline-flex rounded-md border border-border bg-background p-0.5">
            <button
              type="button"
              onClick={() => setMode("edit")}
              className={cn(
                "inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium",
                mode === "edit" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <IconEdit size={13} />
              <span>Editor</span>
            </button>
            <button
              type="button"
              onClick={() => setMode("split")}
              className={cn(
                "inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium",
                mode === "split" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <IconColumns size={13} />
              <span>Split-View</span>
            </button>
            <button
              type="button"
              onClick={() => setMode("preview")}
              className={cn(
                "inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium",
                mode === "preview" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <IconEye size={13} />
              <span>Preview</span>
            </button>
          </div>
        </div>

        <div
          className={cn(
            "grid min-h-[520px]",
            mode === "split" ? "grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-border" : "grid-cols-1"
          )}
        >
          {mode !== "preview" && (
            <div className="flex flex-col">
              <textarea
                ref={textareaRef}
                value={contentMd}
                onChange={(e) => setContentMd(e.target.value)}
                placeholder="Escreva a documentação em Markdown (## Seções, tabelas, código, imagens do Hub Arquivos)..."
                aria-label="Conteúdo Markdown da Página"
                className="flex-1 min-h-[520px] w-full resize-y bg-background p-4 font-mono text-xs leading-relaxed text-foreground focus:outline-none"
              />
            </div>
          )}

          {mode !== "edit" && (
            <div className="p-5 sm:p-6 overflow-y-auto max-h-[680px] bg-card" data-testid="docs-live-preview">
              <div className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground mb-3 pb-2 border-b border-border/60">
                Preview ao Vivo
              </div>
              {contentMd.trim() ? (
                <DocsMarkdownContent content={contentMd} />
              ) : (
                <p className="text-xs text-muted-foreground italic">
                  O preview em tempo real aparecerá aqui conforme você digita o Markdown.
                </p>
              )}
            </div>
          )}
        </div>
      </div>

      <DocsStoragePickerModal
        open={storageOpen}
        workspaceId={workspaceId}
        defaultPublic={visibility === "public"}
        title="Inserir Imagem ou Anexo do Hub Arquivos"
        onClose={() => setStorageOpen(false)}
        onSelect={(file) => {
          const snippet = file.isImage
            ? `\n![${file.filename}](${file.downloadUrl})\n`
            : `\n[${file.filename} (${file.code})](${file.downloadUrl})\n`;
          insertMarkdownSnippet(snippet);
        }}
      />

      <Modal
        open={revisionsOpen}
        onClose={() => setRevisionsOpen(false)}
        title="Histórico de Revisões"
        subtitle={initialPage?.title}
        icon={<IconHistory size={18} className="text-primary" />}
        size="xl"
      >
        {loadingRevisions ? (
          <div className="py-10 text-center text-xs text-muted-foreground">Carregando revisões...</div>
        ) : revisions.length === 0 ? (
          <div className="py-8 text-center text-xs text-muted-foreground">Nenhuma revisão registrada ainda.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-12 gap-4 min-h-[420px]">
            <div className="md:col-span-4 border-r border-border pr-3 space-y-1.5 max-h-[60vh] overflow-y-auto">
              {revisions.map((rev) => (
                <button
                  key={rev.id}
                  type="button"
                  onClick={() => void handleSelectRevision(rev.id)}
                  className={cn(
                    "w-full text-left rounded-lg border p-2.5 space-y-0.5 transition-colors",
                    selectedRevision?.id === rev.id
                      ? "border-primary bg-primary/10"
                      : "border-border bg-card hover:bg-muted/40"
                  )}
                >
                  <div className="flex items-center justify-between text-xs font-bold text-foreground">
                    <span>Revisão v{rev.revision_number}</span>
                    <span className="text-[10px] font-mono text-muted-foreground">
                      {new Date(rev.created_at).toLocaleDateString("pt-BR")}
                    </span>
                  </div>
                  <div className="text-[11px] text-muted-foreground truncate">
                    {rev.change_note || rev.title}
                  </div>
                  <div className="text-[10px] text-muted-foreground truncate">
                    Por {rev.created_by_name || "Sistema"}
                  </div>
                </button>
              ))}
            </div>
            <div className="md:col-span-8 flex flex-col justify-between gap-4">
              {selectedRevision ? (
                <>
                  <div className="space-y-3 max-h-[52vh] overflow-y-auto pr-1">
                    <div className="flex items-center justify-between border-b border-border pb-2">
                      <div>
                        <h3 className="text-sm font-bold text-foreground">
                          v{selectedRevision.revision_number} — {selectedRevision.title}
                        </h3>
                        <p className="text-xs text-muted-foreground">{selectedRevision.change_note}</p>
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        disabled={restoringRev}
                        onClick={() => void handleRestoreRevision()}
                        className="h-8 gap-1.5 text-xs"
                      >
                        <IconRestore size={14} />
                        <span>{restoringRev ? "Restaurando..." : `Restaurar v${selectedRevision.revision_number}`}</span>
                      </Button>
                    </div>
                    <DocsMarkdownContent content={selectedRevision.content_md} />
                  </div>
                </>
              ) : (
                <div className="py-12 text-center text-xs text-muted-foreground">
                  Selecione uma revisão ao lado para inspecionar e restaurar.
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>
    </form>
  );
};
