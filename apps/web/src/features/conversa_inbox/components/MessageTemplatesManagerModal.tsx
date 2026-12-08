import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  IconBlockquote,
  IconBold,
  IconCheck,
  IconCode,
  IconItalic,
  IconList,
  IconLock,
  IconPlus,
  IconRestore,
  IconSearch,
  IconStrikethrough,
  IconTemplate,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Switch } from "@/components/ui/switch";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import {
  type ConversaMessageTemplate,
  DEFAULT_CUSTOM_AVAILABLE_VARIABLES,
  type MessageTemplateRenderVars,
  TEMPLATE_VARIABLE_CATALOG,
  renderMessageTemplate,
  useConversaMessageTemplates,
  useCreateMessageTemplate,
  useDeleteMessageTemplate,
  useResetMessageTemplate,
  useSafeActiveWorkspaceName,
  useSafeCurrentAgentName,
  useUpdateMessageTemplate,
} from "@/features/conversa_inbox/conversaMessageTemplatesApi";
import { cn } from "@/lib/utils";

export interface MessageTemplatesManagerModalProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  workspaceName?: string;
}

type FilterTab = "all" | "system" | "custom";
type WhatsAppFormatKind = "bold" | "italic" | "strike" | "mono" | "quote" | "list";

function applyWhatsAppFormatToText(
  currentValue: string,
  selStart: number,
  selEnd: number,
  kind: WhatsAppFormatKind
): { nextValue: string; nextSelStart: number; nextSelEnd: number } {
  const safeStart = Math.max(0, Math.min(selStart, currentValue.length));
  const safeEnd = Math.max(safeStart, Math.min(selEnd, currentValue.length));
  const selected = currentValue.slice(safeStart, safeEnd);

  if (kind === "quote" || kind === "list") {
    const prefix = kind === "quote" ? "> " : "- ";
    const target = selected || (kind === "quote" ? "citação" : "item da lista");
    const lines = target.split("\n").map((line) => (line.startsWith(prefix) ? line : `${prefix}${line}`));
    const replacement = lines.join("\n");
    const nextValue =
      currentValue.slice(0, safeStart) + replacement + currentValue.slice(safeEnd);
    return {
      nextValue,
      nextSelStart: safeStart + prefix.length,
      nextSelEnd: safeStart + replacement.length,
    };
  }

  const wrapperMap: Record<
    Exclude<WhatsAppFormatKind, "quote" | "list">,
    { open: string; close: string; fallback: string }
  > = {
    bold: { open: "*", close: "*", fallback: "negrito" },
    italic: { open: "_", close: "_", fallback: "itálico" },
    strike: { open: "~", close: "~", fallback: "riscado" },
    mono: { open: "```", close: "```", fallback: "código" },
  };
  const { open, close, fallback } = wrapperMap[kind];
  const inner = selected || fallback;
  const replacement = `${open}${inner}${close}`;
  const nextValue =
    currentValue.slice(0, safeStart) + replacement + currentValue.slice(safeEnd);
  return {
    nextValue,
    nextSelStart: safeStart + open.length,
    nextSelEnd: safeStart + open.length + inner.length,
  };
}

function extractApiError(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null) {
    const resp = (
      err as {
        response?: {
          data?: {
            message?: unknown;
            detail?: unknown;
            error?: { message?: unknown };
          };
        };
      }
    ).response;
    const raw = resp?.data?.message ?? resp?.data?.detail ?? resp?.data?.error?.message;
    if (typeof raw === "string" && raw.trim()) return raw.trim();
  }
  return fallback;
}

export const MessageTemplatesManagerModal: React.FC<MessageTemplatesManagerModalProps> = ({
  open,
  onClose,
  workspaceId,
  workspaceName,
}) => {
  const safeAgentName = useSafeCurrentAgentName();
  const safeWorkspaceName = useSafeActiveWorkspaceName();

  const { data: templates = [], isLoading, isError, refetch } = useConversaMessageTemplates(
    workspaceId,
    open && Boolean(workspaceId)
  );
  const createMutation = useCreateMessageTemplate(workspaceId);
  const updateMutation = useUpdateMessageTemplate(workspaceId);
  const resetMutation = useResetMessageTemplate(workspaceId);
  const deleteMutation = useDeleteMessageTemplate(workspaceId);

  const [searchQuery, setSearchQuery] = useState("");
  const [filterTab, setFilterTab] = useState<FilterTab>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);

  const [draftTitle, setDraftTitle] = useState("");
  const [draftShortcut, setDraftShortcut] = useState("");
  const [draftBody, setDraftBody] = useState("");
  const [draftIsActive, setDraftIsActive] = useState(true);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const selectedTemplate: ConversaMessageTemplate | null = useMemo(() => {
    if (isCreating || !selectedId) return null;
    return templates.find((t) => t.id === selectedId) ?? null;
  }, [templates, selectedId, isCreating]);

  useEffect(() => {
    if (!open) {
      setFeedback(null);
      setConfirmDelete(false);
      setIsCreating(false);
      setSelectedId(null);
      setSearchQuery("");
      setFilterTab("all");
      return;
    }
  }, [open]);

  useEffect(() => {
    if (!open || isCreating || templates.length === 0) return;
    if (!selectedId || !templates.some((t) => t.id === selectedId)) {
      const first = templates[0];
      setSelectedId(first.id);
      setDraftTitle(first.title);
      setDraftShortcut(first.shortcut || "");
      setDraftBody(first.body);
      setDraftIsActive(first.is_active);
      setConfirmDelete(false);
    }
  }, [open, templates, selectedId, isCreating]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        ev.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [open, onClose]);

  const filteredTemplates = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return templates.filter((tpl) => {
      if (filterTab === "system" && !tpl.is_system) return false;
      if (filterTab === "custom" && tpl.is_system) return false;
      if (!q) return true;
      return (
        tpl.title.toLowerCase().includes(q) ||
        tpl.key.toLowerCase().includes(q) ||
        (tpl.shortcut || "").toLowerCase().includes(q) ||
        tpl.body.toLowerCase().includes(q)
      );
    });
  }, [templates, filterTab, searchQuery]);

  const activeAvailableVariables = useMemo((): (keyof MessageTemplateRenderVars)[] => {
    const raw =
      !isCreating && selectedTemplate?.available_variables?.length
        ? selectedTemplate.available_variables
        : DEFAULT_CUSTOM_AVAILABLE_VARIABLES;
    return raw.filter(
      (v): v is keyof MessageTemplateRenderVars => v in TEMPLATE_VARIABLE_CATALOG
    );
  }, [isCreating, selectedTemplate]);

  const requiredVariables = useMemo(() => {
    if (isCreating || !selectedTemplate) return [];
    return selectedTemplate.required_variables || [];
  }, [isCreating, selectedTemplate]);

  const missingRequiredVars = useMemo(() => {
    return requiredVariables.filter((v) => !draftBody.includes(`{{${v}}}`));
  }, [requiredVariables, draftBody]);

  const previewExampleVars = useMemo<MessageTemplateRenderVars>(() => {
    const wsName =
      workspaceName || safeWorkspaceName || TEMPLATE_VARIABLE_CATALOG.empresa.example;
    const agentName = safeAgentName || TEMPLATE_VARIABLE_CATALOG.atendente.example;
    return {
      link: TEMPLATE_VARIABLE_CATALOG.link.example,
      nome_contato: TEMPLATE_VARIABLE_CATALOG.nome_contato.example,
      primeiro_nome: TEMPLATE_VARIABLE_CATALOG.primeiro_nome.example,
      validade: TEMPLATE_VARIABLE_CATALOG.validade.example,
      empresa: wsName,
      atendente: agentName,
    };
  }, [workspaceName, safeWorkspaceName, safeAgentName]);

  const previewRenderedText = useMemo(() => {
    if (!draftBody.trim()) return "";
    return renderMessageTemplate(draftBody, previewExampleVars);
  }, [draftBody, previewExampleVars]);

  if (!open) return null;

  const selectTemplate = (tpl: ConversaMessageTemplate) => {
    setIsCreating(false);
    setSelectedId(tpl.id);
    setDraftTitle(tpl.title);
    setDraftShortcut(tpl.shortcut || "");
    setDraftBody(tpl.body);
    setDraftIsActive(tpl.is_active);
    setConfirmDelete(false);
    setFeedback(null);
  };

  const startCreate = () => {
    setIsCreating(true);
    setSelectedId(null);
    setDraftTitle("");
    setDraftShortcut("");
    setDraftBody("");
    setDraftIsActive(true);
    setConfirmDelete(false);
    setFeedback(null);
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const handleApplyFormat = (kind: WhatsAppFormatKind) => {
    const el = textareaRef.current;
    const selStart = el?.selectionStart ?? draftBody.length;
    const selEnd = el?.selectionEnd ?? draftBody.length;
    const result = applyWhatsAppFormatToText(draftBody, selStart, selEnd, kind);
    setDraftBody(result.nextValue);
    requestAnimationFrame(() => {
      const target = textareaRef.current;
      if (target) {
        target.focus();
        target.setSelectionRange(result.nextSelStart, result.nextSelEnd);
      }
    });
  };

  const handleInsertVariable = (varKey: keyof MessageTemplateRenderVars) => {
    const token = `{{${varKey}}}`;
    const el = textareaRef.current;
    const selStart = el?.selectionStart ?? draftBody.length;
    const selEnd = el?.selectionEnd ?? draftBody.length;
    const nextValue = draftBody.slice(0, selStart) + token + draftBody.slice(selEnd);
    const nextPos = selStart + token.length;
    setDraftBody(nextValue);
    requestAnimationFrame(() => {
      const target = textareaRef.current;
      if (target) {
        target.focus();
        target.setSelectionRange(nextPos, nextPos);
      }
    });
  };

  const isBusy =
    createMutation.isPending ||
    updateMutation.isPending ||
    resetMutation.isPending ||
    deleteMutation.isPending;

  const canSave =
    !isBusy &&
    Boolean(draftTitle.trim()) &&
    Boolean(draftBody.trim()) &&
    missingRequiredVars.length === 0;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSave) return;
    setFeedback(null);

    try {
      if (isCreating) {
        const created = await createMutation.mutateAsync({
          title: draftTitle.trim(),
          shortcut: draftShortcut.trim() || null,
          body: draftBody.trim(),
          is_active: draftIsActive,
        });
        await refetch();
        setIsCreating(false);
        setSelectedId(created.id);
        setDraftTitle(created.title);
        setDraftShortcut(created.shortcut || "");
        setDraftBody(created.body);
        setDraftIsActive(created.is_active);
        setFeedback({ type: "success", text: "Template criado com sucesso." });
      } else if (selectedTemplate) {
        const payload = selectedTemplate.is_system
          ? {
              title: draftTitle.trim(),
              body: draftBody.trim(),
            }
          : {
              title: draftTitle.trim(),
              shortcut: draftShortcut.trim() || null,
              body: draftBody.trim(),
              is_active: draftIsActive,
            };
        const updated = await updateMutation.mutateAsync({
          templateId: selectedTemplate.id,
          payload,
        });
        await refetch();
        setDraftTitle(updated.title);
        setDraftShortcut(updated.shortcut || "");
        setDraftBody(updated.body);
        setDraftIsActive(updated.is_active);
        setFeedback({ type: "success", text: "Alterações salvas com sucesso." });
      }
    } catch (err) {
      setFeedback({
        type: "error",
        text: extractApiError(err, "Não foi possível salvar o template."),
      });
    }
  };

  const handleResetDefault = async () => {
    if (!selectedTemplate?.is_system || isBusy) return;
    setFeedback(null);
    try {
      const restored = await resetMutation.mutateAsync(selectedTemplate.id);
      await refetch();
      setDraftTitle(restored.title);
      setDraftBody(restored.body);
      setFeedback({ type: "success", text: "Texto padrão restaurado com sucesso." });
    } catch (err) {
      setFeedback({
        type: "error",
        text: extractApiError(err, "Não foi possível restaurar o texto padrão."),
      });
    }
  };

  const handleDeleteTemplate = async () => {
    if (!selectedTemplate || selectedTemplate.is_system || isBusy) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    setFeedback(null);
    try {
      await deleteMutation.mutateAsync(selectedTemplate.id);
      await refetch();
      setConfirmDelete(false);
      setSelectedId(null);
      setFeedback({ type: "success", text: "Template excluído." });
    } catch (err) {
      setFeedback({
        type: "error",
        text: extractApiError(err, "Não foi possível excluir o template."),
      });
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Templates de Mensagens"
      data-testid="message-templates-manager-modal"
      className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
    >
      <div
        className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
        onClick={onClose}
      />

      <div className="relative z-10 w-full max-w-4xl h-[85vh] max-h-[760px] rounded-xl border border-border bg-card text-card-foreground shadow-2xl flex flex-col overflow-hidden animate-in zoom-in-95 duration-150">
        <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3 shrink-0">
          <div>
            <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
              <IconTemplate size={14} />
              <span>Cadastro Auxiliar · CRM Conversa</span>
            </div>
            <h3 className="text-base font-bold text-foreground mt-0.5">
              Templates de Mensagens
            </h3>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onClose}
            aria-label="Fechar Templates de Mensagens"
            className="h-8 w-8 p-0"
          >
            <IconX size={16} />
          </Button>
        </div>

        <div className="flex-1 min-h-0 grid grid-cols-1 md:grid-cols-12">
          {/* Coluna Esquerda: Lista e Filtros */}
          <div className="md:col-span-4 border-b md:border-b-0 md:border-r border-border flex flex-col min-h-0 bg-muted/10">
            <div className="p-3 border-b border-border space-y-2.5 shrink-0">
              <div className="flex items-center gap-2">
                <div className="flex-1">
                  <ClearableInput
                    placeholder="Buscar template ou /atalho..."
                    leftIcon={<IconSearch size={14} />}
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    onClear={() => setSearchQuery("")}
                    className="h-8 text-xs"
                    aria-label="Buscar templates"
                  />
                </div>
                <Button
                  type="button"
                  size="sm"
                  onClick={startCreate}
                  data-testid="tpl-new-btn"
                  className="h-8 px-2.5 text-xs gap-1 shrink-0"
                >
                  <IconPlus size={14} />
                  <span>Novo</span>
                </Button>
              </div>

              <div className="grid grid-cols-3 rounded-md border border-border bg-background p-0.5 text-[11px]">
                {(
                  [
                    { id: "all", label: "Todos" },
                    { id: "system", label: "Sistema" },
                    { id: "custom", label: "Equipe" },
                  ] as const
                ).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setFilterTab(tab.id)}
                    className={cn(
                      "rounded py-1 font-medium transition-colors",
                      filterTab === tab.id
                        ? "bg-primary text-primary-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-2 space-y-1">
              {isLoading ? (
                <div className="p-4 text-center text-xs text-muted-foreground">
                  Carregando templates...
                </div>
              ) : isError ? (
                <div className="p-4 text-center space-y-2 text-xs text-destructive">
                  <p>Não foi possível carregar os templates.</p>
                  <Button type="button" variant="outline" size="sm" onClick={() => void refetch()}>
                    Tentar novamente
                  </Button>
                </div>
              ) : filteredTemplates.length === 0 ? (
                <div className="p-4 text-center text-xs text-muted-foreground">
                  Nenhum template encontrado.
                </div>
              ) : (
                filteredTemplates.map((tpl) => {
                  const isSelected = !isCreating && selectedTemplate?.id === tpl.id;
                  return (
                    <button
                      key={tpl.id}
                      type="button"
                      onClick={() => selectTemplate(tpl)}
                      data-testid={`tpl-list-item-${tpl.key}`}
                      className={cn(
                        "w-full text-left rounded-lg border px-2.5 py-2 transition-colors space-y-1",
                        isSelected
                          ? "border-primary bg-primary/10"
                          : "border-border/70 bg-background hover:bg-muted/50 hover:border-primary/40"
                      )}
                    >
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="font-semibold text-xs text-foreground truncate flex items-center gap-1">
                          {tpl.is_system ? (
                            <IconLock size={12} className="text-primary shrink-0" />
                          ) : null}
                          <span className="truncate">{tpl.title}</span>
                        </span>
                        <span className="font-mono text-[10px] text-muted-foreground shrink-0">
                          {tpl.is_system
                            ? "sistema"
                            : tpl.shortcut
                              ? `/${tpl.shortcut}`
                              : !tpl.is_active
                                ? "inativo"
                                : "equipe"}
                        </span>
                      </div>
                      <p className="text-[11px] text-muted-foreground truncate">
                        {tpl.body}
                      </p>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          {/* Coluna Direita: Editor + Toolbar + Variáveis + Preview */}
          <form
            onSubmit={handleSave}
            className="md:col-span-8 flex flex-col min-h-0 bg-card"
          >
            {!isCreating && !selectedTemplate ? (
              <div className="flex-1 flex items-center justify-center p-6 text-xs text-muted-foreground">
                Selecione um template à esquerda ou clique em &quot;Novo&quot; para criar.
              </div>
            ) : (
              <>
                <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
                  {feedback && (
                    <div
                      role="status"
                      className={cn(
                        "rounded-md border px-3 py-2 text-xs flex items-center justify-between gap-2",
                        feedback.type === "success"
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                          : "border-destructive/40 bg-destructive/10 text-destructive"
                      )}
                    >
                      <span>{feedback.text}</span>
                      <button
                        type="button"
                        onClick={() => setFeedback(null)}
                        className="opacity-70 hover:opacity-100"
                      >
                        <IconX size={13} />
                      </button>
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-start">
                    <div className={selectedTemplate?.is_system ? "sm:col-span-7" : "sm:col-span-6"}>
                      <label className="text-xs font-normal text-muted-foreground block mb-1">
                        Título *
                      </label>
                      <ClearableInput
                        required
                        value={draftTitle}
                        onChange={(e) => setDraftTitle(e.target.value)}
                        onClear={() => setDraftTitle("")}
                        placeholder="Ex: Link de Auto-Cadastro"
                        aria-label="Título do template"
                        className="h-8 text-xs"
                      />
                    </div>

                    {selectedTemplate?.is_system ? (
                      <div className="sm:col-span-5">
                        <label className="text-xs font-normal text-muted-foreground block mb-1">
                          Chave do Sistema
                        </label>
                        <div className="h-8 rounded-md border border-border bg-muted/40 px-2.5 flex items-center justify-between font-mono text-[11px] text-foreground">
                          <span className="truncate">{selectedTemplate.key}</span>
                          <IconLock size={13} className="text-muted-foreground shrink-0" />
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="sm:col-span-4">
                          <label className="text-xs font-normal text-muted-foreground block mb-1">
                            Atalho no Chat
                          </label>
                          <div className="flex items-center">
                            <span className="h-8 px-2 rounded-l-md border border-r-0 border-input bg-muted/40 text-muted-foreground font-mono flex items-center text-xs">
                              /
                            </span>
                            <ClearableInput
                              value={draftShortcut}
                              onChange={(e) => setDraftShortcut(e.target.value)}
                              onClear={() => setDraftShortcut("")}
                              placeholder="saudacao"
                              aria-label="Atalho no chat"
                              className="h-8 rounded-l-none text-xs font-mono"
                            />
                          </div>
                        </div>

                        <div className="sm:col-span-2 flex flex-col items-start sm:items-end justify-end">
                          <span className="text-xs font-normal text-muted-foreground block mb-2">
                            Ativo
                          </span>
                          <Switch
                            checked={draftIsActive}
                            onCheckedChange={setDraftIsActive}
                            aria-label="Template ativo"
                          />
                        </div>
                      </>
                    )}
                  </div>

                  {selectedTemplate?.is_system && selectedTemplate.description ? (
                    <p className="text-[11px] text-muted-foreground bg-muted/30 border border-border/70 rounded-md px-3 py-2">
                      {selectedTemplate.description}
                    </p>
                  ) : null}

                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="text-xs font-normal text-muted-foreground">
                        Mensagem *
                      </label>
                      <div
                        role="toolbar"
                        aria-label="Formatação WhatsApp"
                        className="flex flex-wrap items-center gap-1 rounded-md border border-border bg-muted/20 p-0.5"
                      >
                        <button
                          type="button"
                          onClick={() => handleApplyFormat("bold")}
                          title="Negrito (*texto*)"
                          aria-label="Negrito"
                          className="h-6 w-6 rounded flex items-center justify-center text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          <IconBold size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleApplyFormat("italic")}
                          title="Itálico (_texto_)"
                          aria-label="Itálico"
                          className="h-6 w-6 rounded flex items-center justify-center text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          <IconItalic size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleApplyFormat("strike")}
                          title="Tachado (~texto~)"
                          aria-label="Tachado"
                          className="h-6 w-6 rounded flex items-center justify-center text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          <IconStrikethrough size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleApplyFormat("mono")}
                          title="Monoespaçado (```texto```)"
                          aria-label="Monoespaçado"
                          className="h-6 w-6 rounded flex items-center justify-center text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          <IconCode size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleApplyFormat("quote")}
                          title="Citação (> texto)"
                          aria-label="Citação"
                          className="h-6 w-6 rounded flex items-center justify-center text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          <IconBlockquote size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleApplyFormat("list")}
                          title="Lista (- item)"
                          aria-label="Lista"
                          className="h-6 w-6 rounded flex items-center justify-center text-muted-foreground hover:bg-background hover:text-foreground"
                        >
                          <IconList size={13} />
                        </button>
                      </div>
                    </div>

                    <textarea
                      ref={textareaRef}
                      rows={5}
                      required
                      value={draftBody}
                      onChange={(e) => setDraftBody(e.target.value)}
                      placeholder="Digite a mensagem usando formatação WhatsApp (*negrito*, _itálico_) e variáveis {{...}}"
                      aria-label="Conteúdo da mensagem"
                      data-testid="tpl-body-textarea"
                      className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs leading-relaxed focus:outline-none focus:ring-1 focus:ring-ring"
                    />

                    <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                      <span className="text-[11px] text-muted-foreground mr-1">
                        Inserir variável:
                      </span>
                      {activeAvailableVariables.map((varKey) => {
                        const meta = TEMPLATE_VARIABLE_CATALOG[varKey];
                        const isReq = requiredVariables.includes(varKey);
                        return (
                          <button
                            key={varKey}
                            type="button"
                            onClick={() => handleInsertVariable(varKey)}
                            title={`${meta.label} (ex.: ${meta.example})`}
                            data-testid={`tpl-var-chip-${varKey}`}
                            className={cn(
                              "rounded-md border px-2 py-0.5 font-mono text-[11px] transition-colors",
                              isReq
                                ? "border-primary/50 bg-primary/10 text-primary hover:bg-primary/15"
                                : "border-border bg-muted/30 text-foreground hover:bg-muted"
                            )}
                          >
                            {`{{${varKey}}}`}
                            {isReq ? " *" : ""}
                          </button>
                        );
                      })}
                    </div>

                    {missingRequiredVars.length > 0 ? (
                      <p
                        role="alert"
                        data-testid="tpl-missing-required-alert"
                        className="text-[11px] text-destructive font-medium"
                      >
                        Variável obrigatória ausente:{" "}
                        {missingRequiredVars.map((v) => `{{${v}}}`).join(", ")}. Inclua-a para poder
                        salvar.
                      </p>
                    ) : null}
                  </div>

                  {/* Pré-visualização ao vivo na bolha do chat */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                      <span>Pré-visualização no chat (dados de exemplo)</span>
                    </div>
                    <div
                      data-testid="tpl-live-preview-bubble"
                      className="rounded-lg border border-border bg-muted/20 p-3 flex justify-end"
                    >
                      <div className="max-w-[85%] rounded-2xl rounded-tr-sm border border-primary/25 bg-primary/10 px-3.5 py-2.5 text-foreground shadow-2xs">
                        {previewRenderedText ? (
                          <ChatFormattedBody text={previewRenderedText} isOutbound={true} />
                        ) : (
                          <span className="text-xs text-muted-foreground italic">
                            Digite uma mensagem para pré-visualizar...
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="p-3.5 border-t border-border bg-muted/20 flex flex-wrap items-center justify-between gap-2 shrink-0">
                  <div className="flex items-center gap-2">
                    {!isCreating && selectedTemplate?.is_system ? (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={isBusy}
                        onClick={() => void handleResetDefault()}
                        data-testid="tpl-reset-default-btn"
                        className="h-8 text-xs gap-1.5"
                      >
                        <IconRestore size={14} />
                        <span>Restaurar padrão</span>
                      </Button>
                    ) : null}

                    {!isCreating && selectedTemplate && !selectedTemplate.is_system ? (
                      confirmDelete ? (
                        <div className="flex items-center gap-1.5">
                          <Button
                            type="button"
                            variant="destructive"
                            size="sm"
                            disabled={isBusy}
                            onClick={() => void handleDeleteTemplate()}
                            data-testid="tpl-confirm-delete-btn"
                            className="h-8 text-xs gap-1"
                          >
                            <IconTrash size={14} />
                            <span>Confirmar exclusão</span>
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            disabled={isBusy}
                            onClick={() => setConfirmDelete(false)}
                            className="h-8 text-xs"
                          >
                            Cancelar
                          </Button>
                        </div>
                      ) : (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={isBusy}
                          onClick={() => void handleDeleteTemplate()}
                          data-testid="tpl-delete-btn"
                          className="h-8 text-xs gap-1.5 text-destructive hover:text-destructive"
                        >
                          <IconTrash size={14} />
                          <span>Excluir</span>
                        </Button>
                      )
                    ) : null}
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={onClose}
                      className="h-8 text-xs"
                    >
                      Fechar
                    </Button>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={!canSave}
                      data-testid="tpl-save-btn"
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconCheck size={14} />
                      <span>
                        {createMutation.isPending || updateMutation.isPending
                          ? "Salvando..."
                          : "Salvar"}
                      </span>
                    </Button>
                  </div>
                </div>
              </>
            )}
          </form>
        </div>
      </div>
    </div>
  );
};
