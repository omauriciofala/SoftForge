import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  IconAddressBook,
  IconAlertCircle,
  IconCheck,
  IconFileText,
  IconLoader2,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSend,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { normalizeSearchText } from "@/lib/text";
import {
  ActionMenuContext,
  ActionMenuItem,
  useActionMenuPortal,
} from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import {
  type PersonCredentialsDetailLevel,
  type PessoasPerson,
  formatCollaboratorsContactBlocks,
  formatCpfCnpj,
  formatPhoneBr,
  onlyDigits,
} from "@/features/pessoas_todas/pessoasApi";

export interface GroupQuickSendActionItem {
  id: string;
  label: string;
  icon: React.ReactNode;
  onSelect: () => void;
}

export interface GroupQuickActionsPlusMenuProps {
  actions: GroupQuickSendActionItem[];
}

export const GroupQuickActionsPlusMenu: React.FC<GroupQuickActionsPlusMenuProps> = ({
  actions,
}) => {
  const { open, updateOpen, coords, triggerRef, menuRef } = useActionMenuPortal({
    align: "right",
    side: "bottom",
    highlightTableRow: false,
  });

  if (actions.length === 0) return null;

  return (
    <ActionMenuContext.Provider value={{ closeMenu: () => updateOpen(false) }}>
      <div className="relative inline-flex shrink-0">
        <Button
          ref={triggerRef}
          type="button"
          variant={open ? "default" : "outline"}
          size="sm"
          data-testid="group-quick-actions-plus-btn"
          title="Enviar mensagem programada"
          aria-label="Ações de envio rápido"
          aria-expanded={open}
          onClick={(e) => {
            e.stopPropagation();
            updateOpen(!open);
          }}
          className="h-8 w-8 p-0"
        >
          <IconPlus className="h-4 w-4" />
        </Button>

        {open &&
          typeof document !== "undefined" &&
          createPortal(
            <div
              ref={menuRef}
              data-testid="group-quick-actions-menu"
              style={coords}
              onClick={(e) => e.stopPropagation()}
              className="fixed z-[100] w-max min-w-48 max-w-[calc(100vw-16px)] max-h-[calc(100vh-16px)] overflow-y-auto rounded-md border border-border bg-card p-1 text-card-foreground shadow-xl animate-in fade-in-0 zoom-in-95 duration-100"
            >
              {actions.map((item) => (
                <ActionMenuItem
                  key={item.id}
                  icon={item.icon}
                  onClick={() => item.onSelect()}
                >
                  {item.label}
                </ActionMenuItem>
              ))}
            </div>,
            document.body
          )}
      </div>
    </ActionMenuContext.Provider>
  );
};

export interface MergeGeneratedContactBlockResult {
  text: string;
  conflict: boolean;
}

/**
 * Atualiza o bloco gerado de colaboradores preservando textos livres adicionados antes/depois.
 * Se o operador editou manualmente dentro do miolo gerado, não sobrescreve e sinaliza `conflict: true`.
 */
export function mergeGeneratedContactBlock(
  currentText: string,
  previousGenerated: string,
  nextGenerated: string
): MergeGeneratedContactBlockResult {
  if (!currentText.trim()) {
    return { text: nextGenerated, conflict: false };
  }

  if (!previousGenerated) {
    if (!nextGenerated) {
      return { text: currentText, conflict: false };
    }
    const base = currentText.replace(/\s+$/, "");
    return { text: `${base}\n\n${nextGenerated}`, conflict: false };
  }

  const idx = currentText.indexOf(previousGenerated);
  const end = idx + previousGenerated.length;
  const validStart = idx === 0 || currentText[idx - 1] === "\n";
  const validEnd = end === currentText.length || currentText[end] === "\n";
  if (idx === -1 || !validStart || !validEnd) {
    return { text: currentText, conflict: true };
  }

  const before = currentText.slice(0, idx);
  const after = currentText.slice(end);

  if (!nextGenerated) {
    const cleanBefore = before.replace(/\s+$/, "");
    const cleanAfter = after.replace(/^\s+/, "");
    if (cleanBefore && cleanAfter) {
      return { text: `${cleanBefore}\n\n${cleanAfter}`, conflict: false };
    }
    return { text: cleanBefore || cleanAfter, conflict: false };
  }

  const merged = `${before}${nextGenerated}${after}`;
  return { text: merged, conflict: false };
}

export interface GroupContactDataModalProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  groupId: string;
  groupName?: string;
  operatorName?: string | null;
  onInsertDraft: (text: string) => void;
  onSentMessage: () => void | Promise<void>;
}

export const GroupContactDataModal: React.FC<GroupContactDataModalProps> = ({
  open,
  onClose,
  workspaceId,
  groupId,
  groupName,
  operatorName,
  onInsertDraft,
  onSentMessage,
}) => {
  const [allPersons, setAllPersons] = useState<PessoasPerson[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [includeOutsourced, setIncludeOutsourced] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [detailLevel, setDetailLevel] = useState<PersonCredentialsDetailLevel>("simple");
  const [messageText, setMessageText] = useState("");
  const [hasPendingSync, setHasPendingSync] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  const lastGeneratedRef = useRef("");

  useEffect(() => {
    if (!open) return;

    setSearch("");
    setIncludeOutsourced(false);
    setSelectedIds([]);
    setDetailLevel("simple");
    setMessageText("");
    lastGeneratedRef.current = "";
    setHasPendingSync(false);
    setSending(false);
    setSendError(null);
    setLoadError(null);

    if (!workspaceId) return;
    let cancelled = false;
    setLoading(true);

    AXIOS_INSTANCE.get<PessoasPerson[]>(
      `/api/v1/workspaces/${workspaceId}/pessoas/list`,
      { params: { status: "active", trashed: false } }
    )
      .then((res) => {
        if (cancelled) return;
        const rows = Array.isArray(res.data) ? res.data : [];
        setAllPersons(rows.filter((p) => !p.is_trashed && p.status === "active"));
      })
      .catch(() => {
        if (!cancelled) {
          setAllPersons([]);
          setLoadError("Não foi possível carregar a lista de colaboradores.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [open, workspaceId, groupId]);

  const personById = useMemo(() => {
    const map = new Map<string, PessoasPerson>();
    for (const p of allPersons) {
      map.set(p.id, p);
    }
    return map;
  }, [allPersons]);

  const eligiblePersons = useMemo(() => {
    return allPersons.filter((p) => p.is_employee || (includeOutsourced && p.is_outsourced));
  }, [allPersons, includeOutsourced]);

  const filteredPersons = useMemo(() => {
    const qNorm = normalizeSearchText(search);
    const qTokens = qNorm ? qNorm.split(" ").filter(Boolean) : [];
    const qDigits = onlyDigits(search);
    if (qTokens.length === 0 && !qDigits) return eligiblePersons;

    return eligiblePersons.filter((p) => {
      const hay = [
        p.name,
        p.profile_name,
        p.doc_num,
        p.ct_whatsapp_phone,
        p.ct_mobile_phone,
        p.ct_landline_phone,
      ]
        .filter(Boolean)
        .join(" ");

      const hayNorm = normalizeSearchText(hay);
      const matchesText =
        qTokens.length > 0 && qTokens.every((token) => hayNorm.includes(token));
      const matchesDigits = qDigits.length >= 2 && onlyDigits(hay).includes(qDigits);
      return matchesText || matchesDigits;
    });
  }, [eligiblePersons, search]);

  const buildGeneratedFor = useCallback(
    (ids: string[], level: PersonCredentialsDetailLevel) => {
      const ordered = ids
        .map((id) => personById.get(id))
        .filter((p): p is PessoasPerson => Boolean(p));
      return formatCollaboratorsContactBlocks(ordered, level);
    },
    [personById]
  );

  const applySelectionUpdate = useCallback(
    (nextIds: string[], nextLevel: PersonCredentialsDetailLevel) => {
      const nextGenerated = buildGeneratedFor(nextIds, nextLevel);
      setMessageText((current) => {
        const res = mergeGeneratedContactBlock(current, lastGeneratedRef.current, nextGenerated);
        if (res.conflict) {
          setHasPendingSync(true);
          return current;
        }
        lastGeneratedRef.current = nextGenerated;
        setHasPendingSync(false);
        return res.text;
      });
    },
    [buildGeneratedFor]
  );

  const handleTogglePerson = (personId: string) => {
    const nextIds = selectedIds.includes(personId)
      ? selectedIds.filter((id) => id !== personId)
      : [...selectedIds, personId];
    setSelectedIds(nextIds);
    applySelectionUpdate(nextIds, detailLevel);
  };

  const handleClearSelection = () => {
    setSelectedIds([]);
    applySelectionUpdate([], detailLevel);
  };

  const handleChangeDetailLevel = (nextLevel: PersonCredentialsDetailLevel) => {
    if (nextLevel === detailLevel) return;
    setDetailLevel(nextLevel);
    applySelectionUpdate(selectedIds, nextLevel);
  };

  const handleToggleIncludeOutsourced = (checked: boolean) => {
    setIncludeOutsourced(checked);
    if (!checked) {
      const remaining = selectedIds.filter((id) => Boolean(personById.get(id)?.is_employee));
      if (remaining.length !== selectedIds.length) {
        setSelectedIds(remaining);
        applySelectionUpdate(remaining, detailLevel);
      }
    }
  };

  const handleForceRefreshGenerated = () => {
    const nextGenerated = buildGeneratedFor(selectedIds, detailLevel);
    lastGeneratedRef.current = nextGenerated;
    setMessageText(nextGenerated);
    setHasPendingSync(false);
  };

  const handleInsertDraft = () => {
    const trimmed = messageText.trim();
    if (!trimmed) return;
    onInsertDraft(trimmed);
    onClose();
  };

  const handleSendInGroup = async () => {
    const trimmed = messageText.trim();
    if (!trimmed || !workspaceId || !groupId) return;
    setSending(true);
    setSendError(null);
    try {
      const payload: Record<string, unknown> = {
        body: trimmed,
        message_type: "text",
      };
      if (operatorName?.trim()) {
        payload.sender_name = operatorName.trim();
      }
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/conversa/groups/${groupId}/messages`,
        payload
      );
      await onSentMessage();
      onClose();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { detail?: string; message?: string } } };
      setSendError(
        apiErr?.response?.data?.detail ||
          apiErr?.response?.data?.message ||
          "Não foi possível enviar os dados no grupo."
      );
    } finally {
      setSending(false);
    }
  };

  const canSubmit = Boolean(messageText.trim()) && !sending;

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconAddressBook size={18} />}
      title="Dados de Contato"
      subtitle={
        groupName
          ? `Compartilhar colaboradores em ${groupName}`
          : "Compartilhar dados de colaboradores no grupo"
      }
      footer={
        <div className="flex w-full flex-wrap items-center justify-between gap-2">
          <div className="text-xs text-muted-foreground">
            {selectedIds.length === 0
              ? "Selecione um ou mais colaboradores"
              : `${selectedIds.length} selecionado(s) · Modo ${
                  detailLevel === "simple" ? "Simples" : "Expandido"
                }`}
          </div>
          <div className="flex items-center gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose} disabled={sending}>
              Cancelar
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!canSubmit}
              onClick={handleInsertDraft}
              data-testid="contact-data-insert-draft-btn"
              className="gap-1.5"
            >
              <IconFileText size={14} />
              <span>Inserir no rascunho</span>
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={!canSubmit}
              onClick={() => void handleSendInGroup()}
              data-testid="contact-data-send-group-btn"
              className="gap-1.5"
            >
              {sending ? (
                <IconLoader2 size={14} className="animate-spin" />
              ) : (
                <IconSend size={14} />
              )}
              <span>{sending ? "Enviando..." : "Enviar no grupo"}</span>
            </Button>
          </div>
        </div>
      }
    >
      <div className="space-y-4">
        {(loadError || sendError) && (
          <div
            role="alert"
            className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            <IconAlertCircle size={15} className="shrink-0" />
            <span>{sendError || loadError}</span>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Coluna Esquerda: Busca e seleção múltipla ordenada */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-normal text-muted-foreground">
                Colaboradores ativos
              </label>
              <label className="inline-flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={includeOutsourced}
                  onChange={(e) => handleToggleIncludeOutsourced(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-input accent-primary"
                />
                <span>Incluir terceirizados</span>
              </label>
            </div>

            <ClearableInput
              aria-label="Buscar colaborador por nome, CPF ou telefone"
              leftIcon={<IconSearch size={14} />}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onClear={() => setSearch("")}
              placeholder="Buscar por nome, CPF ou telefone..."
            />

            <div className="flex items-center justify-between text-[11px] text-muted-foreground">
              <span>
                {selectedIds.length > 0
                  ? `${selectedIds.length} selecionado(s) na ordem de clique`
                  : `${filteredPersons.length} colaborador(es) disponível(is)`}
              </span>
              {selectedIds.length > 0 && (
                <button
                  type="button"
                  onClick={handleClearSelection}
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  <IconX size={12} />
                  <span>Limpar seleção</span>
                </button>
              )}
            </div>

            <div
              data-testid="contact-data-collaborators-list"
              className="max-h-72 overflow-y-auto divide-y divide-border rounded-lg border border-border bg-background"
            >
              {loading ? (
                <div className="flex items-center justify-center gap-2 py-8 text-xs text-muted-foreground">
                  <IconLoader2 size={15} className="animate-spin" />
                  <span>Carregando colaboradores...</span>
                </div>
              ) : filteredPersons.length === 0 ? (
                <div className="py-8 px-4 text-center text-xs text-muted-foreground">
                  Nenhum colaborador encontrado para os filtros atuais.
                </div>
              ) : (
                filteredPersons.map((person) => {
                  const orderIndex = selectedIds.indexOf(person.id);
                  const isSelected = orderIndex >= 0;
                  const rawPhone =
                    person.ct_whatsapp_phone ||
                    person.ct_mobile_phone ||
                    person.ct_landline_phone ||
                    "";
                  const formattedPhone = rawPhone ? formatPhoneBr(rawPhone) : "";
                  const formattedCpf = person.doc_num ? formatCpfCnpj(person.doc_num) : "";
                  const isOutsourcedOnly = !person.is_employee && person.is_outsourced;

                  return (
                    <label
                      key={person.id}
                      className={`flex items-start gap-2.5 px-3 py-2.5 cursor-pointer transition-colors ${
                        isSelected ? "bg-primary/5" : "hover:bg-muted/40"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onChange={() => handleTogglePerson(person.id)}
                        className="mt-0.5 h-3.5 w-3.5 shrink-0 rounded border-input accent-primary"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-medium text-foreground truncate">
                            {person.name}
                          </span>
                          {isSelected && (
                            <span className="inline-flex items-center gap-0.5 text-[10px] font-mono font-semibold text-primary shrink-0">
                              <IconCheck size={11} />
                              #{orderIndex + 1}
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          {[
                            formattedPhone || "Sem telefone",
                            formattedCpf && formattedCpf !== "—" ? formattedCpf : null,
                            isOutsourcedOnly ? "Terceirizado" : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </div>
                      </div>
                    </label>
                  );
                })
              )}
            </div>
          </div>

          {/* Coluna Direita: Alternador Simples/Expandido + Caixa única editável (blob) */}
          <div className="space-y-2.5 flex flex-col">
            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor="group-contact-data-blob"
                className="text-xs font-normal text-muted-foreground"
              >
                Mensagem (editável antes do envio)
              </label>

              <div
                role="group"
                aria-label="Formato dos dados"
                className="inline-flex items-center rounded-md border border-border bg-muted/40 p-0.5"
              >
                <button
                  type="button"
                  aria-pressed={detailLevel === "simple"}
                  onClick={() => handleChangeDetailLevel("simple")}
                  className={`rounded px-2.5 py-1 text-[11px] font-medium transition-colors ${
                    detailLevel === "simple"
                      ? "bg-background text-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Simples
                </button>
                <button
                  type="button"
                  aria-pressed={detailLevel === "expanded"}
                  onClick={() => handleChangeDetailLevel("expanded")}
                  className={`rounded px-2.5 py-1 text-[11px] font-medium transition-colors ${
                    detailLevel === "expanded"
                      ? "bg-background text-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Expandido
                </button>
              </div>
            </div>

            {hasPendingSync && (
              <div
                data-testid="contact-data-sync-conflict"
                className="flex items-center justify-between gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-200"
              >
                <span>
                  Edição manual detectada no bloco gerado. Clique para aplicar a seleção atual.
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={handleForceRefreshGenerated}
                  className="h-7 px-2 text-[11px] gap-1 shrink-0"
                >
                  <IconRefresh size={12} />
                  <span>Atualizar dados</span>
                </Button>
              </div>
            )}

            <textarea
              id="group-contact-data-blob"
              data-testid="contact-data-blob-textarea"
              rows={13}
              value={messageText}
              onChange={(e) => setMessageText(e.target.value)}
              placeholder="Selecione colaboradores à esquerda. Você pode acrescentar textos antes ou depois dos dados antes de enviar..."
              className="w-full flex-1 min-h-[260px] rounded-lg border border-input bg-background px-3 py-2.5 font-mono text-xs leading-relaxed text-foreground placeholder:font-sans placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
            />
          </div>
        </div>
      </div>
    </Modal>
  );
};
