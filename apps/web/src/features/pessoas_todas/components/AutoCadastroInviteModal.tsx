import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBan,
  IconCheck,
  IconCopy,
  IconLink,
  IconLoader2,
  IconRefresh,
  IconSend,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import {
  INVITE_ROLE_DEFINITIONS,
  type PessoasInviteRead,
  createRegistrationInvite,
  isoToBrDate,
  listRegistrationInvites,
  revokeRegistrationInvite,
} from "../pessoasApi";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import {
  extractCleanContactNames,
  formatInviteValidityLabel,
  renderMessageTemplate,
  resolveAutoCadastroTemplateBody,
  useConversaMessageTemplates,
  useSafeActiveWorkspaceName,
  useSafeCurrentAgentName,
} from "@/features/conversa_inbox/conversaMessageTemplatesApi";

export interface AutoCadastroInviteContactContext {
  id: string;
  name: string;
  phone?: string | null;
}

export interface AutoCadastroInviteModalProps {
  open: boolean;
  workspaceId?: string;
  presetRoles?: string[];
  conversaContact?: AutoCadastroInviteContactContext | null;
  onClose: () => void;
  onSendToChat?: (messageText: string) => Promise<void> | void;
}

const EXPIRATION_OPTIONS: { value: 24 | 48 | 168; label: string }[] = [
  { value: 24, label: "24 horas" },
  { value: 48, label: "48 horas" },
  { value: 168, label: "7 dias" },
];

const STATUS_LABELS: Record<PessoasInviteRead["status"], { label: string; className: string }> = {
  pending: { label: "Pendente", className: "text-amber-600 dark:text-amber-400" },
  used: { label: "Usado", className: "text-emerald-600 dark:text-emerald-400" },
  expired: { label: "Expirado", className: "text-muted-foreground" },
  revoked: { label: "Revogado", className: "text-destructive" },
};

const ROLE_LABEL_MAP = new Map(INVITE_ROLE_DEFINITIONS.map((r) => [r.value, r.label]));

export const AutoCadastroInviteModal: React.FC<AutoCadastroInviteModalProps> = ({
  open,
  workspaceId,
  presetRoles,
  conversaContact,
  onClose,
  onSendToChat,
}) => {
  const safeAgentName = useSafeCurrentAgentName();
  const safeWorkspaceName = useSafeActiveWorkspaceName();

  const [activeTab, setActiveTab] = useState<"generate" | "history">("generate");
  const [selectedRoles, setSelectedRoles] = useState<string[]>(
    presetRoles && presetRoles.length > 0 ? presetRoles : ["customer"]
  );
  const [expiresInHours, setExpiresInHours] = useState<24 | 48 | 168>(24);
  const [note, setNote] = useState("");
  const [generating, setGenerating] = useState(false);
  const [generatedInvite, setGeneratedInvite] = useState<PessoasInviteRead | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [copiedMessage, setCopiedMessage] = useState(false);
  const [sendingToChat, setSendingToChat] = useState(false);
  const [sentToChat, setSentToChat] = useState(false);

  const { data: messageTemplates } = useConversaMessageTemplates(
    workspaceId,
    open && Boolean(workspaceId) && activeTab === "generate"
  );

  const [invites, setInvites] = useState<PessoasInviteRead[]>([]);
  const [loadingList, setLoadingList] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [modalError, setModalError] = useState<string | null>(null);

  const initialRolesKey = useMemo(
    () => (presetRoles && presetRoles.length > 0 ? presetRoles.join(",") : "customer"),
    [presetRoles]
  );

  const loadInvites = useCallback(async () => {
    if (!workspaceId) return;
    setLoadingList(true);
    try {
      const data = await listRegistrationInvites(workspaceId);
      setInvites(data);
    } catch {
      setModalError("Não foi possível carregar os links de auto-cadastro gerados.");
    } finally {
      setLoadingList(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    if (!open) return;
    setActiveTab("generate");
    setSelectedRoles(initialRolesKey.split(",").filter(Boolean));
    setExpiresInHours(24);
    setNote("");
    setGeneratedInvite(null);
    setCopiedId(null);
    setCopiedMessage(false);
    setSendingToChat(false);
    setSentToChat(false);
    setModalError(null);
    void loadInvites();
  }, [open, initialRolesKey, conversaContact?.id, loadInvites]);

  const toggleRole = (roleValue: string) => {
    setSelectedRoles((prev) => {
      if (prev.includes(roleValue)) {
        if (prev.length === 1) return prev;
        return prev.filter((r) => r !== roleValue);
      }
      return [...prev, roleValue];
    });
  };

  const buildFullUrl = (registrationPath: string): string => {
    const origin = typeof window !== "undefined" ? window.location.origin : "";
    return `${origin}${registrationPath}`;
  };

  const handleCopyUrl = async (registrationPath: string, key: string) => {
    const url = buildFullUrl(registrationPath);
    try {
      await navigator.clipboard.writeText(url);
      setCopiedId(key);
    } catch {
      setCopiedId(key);
    }
  };

  const handleGenerate = async () => {
    if (!workspaceId || selectedRoles.length === 0) return;
    setGenerating(true);
    setModalError(null);
    setSentToChat(false);
    try {
      const created = await createRegistrationInvite(workspaceId, {
        roles: selectedRoles,
        default_role: selectedRoles[0],
        expires_in_hours: expiresInHours,
        conversa_contact_id: conversaContact?.id ?? null,
        invite_mode: "basic_person",
        note: note.trim() || null,
      });
      setGeneratedInvite(created);
      await loadInvites();
    } catch (err: any) {
      setModalError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao gerar link de auto-cadastro."
      );
    } finally {
      setGenerating(false);
    }
  };

  const generatedInviteUrl = useMemo(
    () => (generatedInvite ? buildFullUrl(generatedInvite.registration_path) : ""),
    [generatedInvite]
  );

  const renderedInviteMessage = useMemo(() => {
    if (!generatedInviteUrl) return "";
    const templateBody = resolveAutoCadastroTemplateBody(messageTemplates);
    const { fullName, firstName } = extractCleanContactNames(conversaContact?.name);
    return renderMessageTemplate(templateBody, {
      link: generatedInviteUrl,
      nome_contato: fullName,
      primeiro_nome: firstName,
      validade: formatInviteValidityLabel(expiresInHours),
      empresa: safeWorkspaceName,
      atendente: safeAgentName,
    });
  }, [
    generatedInviteUrl,
    messageTemplates,
    conversaContact?.name,
    expiresInHours,
    safeWorkspaceName,
    safeAgentName,
  ]);

  const handleCopyMessage = async () => {
    if (!renderedInviteMessage) return;
    try {
      await navigator.clipboard.writeText(renderedInviteMessage);
      setCopiedMessage(true);
      setTimeout(() => setCopiedMessage(false), 2000);
    } catch {
      setCopiedMessage(true);
    }
  };

  const handleSendInviteToChat = async () => {
    if (!generatedInvite || !renderedInviteMessage || !onSendToChat) return;
    setSendingToChat(true);
    setModalError(null);
    try {
      await onSendToChat(renderedInviteMessage);
      setSentToChat(true);
    } catch {
      setModalError("Não foi possível enviar o link diretamente no chat.");
    } finally {
      setSendingToChat(false);
    }
  };

  const handleRevoke = async (inviteId: string) => {
    if (!workspaceId) return;
    setRevokingId(inviteId);
    setModalError(null);
    try {
      const updated = await revokeRegistrationInvite(workspaceId, inviteId);
      setInvites((prev) => prev.map((row) => (row.id === inviteId ? updated : row)));
      if (generatedInvite?.id === inviteId) {
        setGeneratedInvite(updated);
      }
    } catch (err: any) {
      setModalError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Não foi possível revogar o link."
      );
    } finally {
      setRevokingId(null);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconLink size={18} />}
      title="Link de Auto-Cadastro"
      subtitle="Link de uso único configurável por papel, validade e vínculo no Conversa."
      footer={
        <div className="flex w-full items-center justify-between gap-2">
          <div
            role="tablist"
            aria-label="Seções de Auto-Cadastro"
            className="inline-flex items-center gap-1 rounded-md border border-border bg-background p-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "generate"}
              onClick={() => setActiveTab("generate")}
              className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                activeTab === "generate"
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Gerar Link
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "history"}
              onClick={() => {
                setActiveTab("history");
                void loadInvites();
              }}
              className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                activeTab === "history"
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Links Gerados ({invites.length})
            </button>
          </div>

          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Fechar
          </Button>
        </div>
      }
    >
      <div className="space-y-4 text-xs">
        {modalError ? (
          <div
            role="alert"
            className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            {modalError}
          </div>
        ) : null}

        {activeTab === "generate" ? (
          <div className="space-y-4">
            {conversaContact ? (
              <div className="rounded-md border border-primary/30 bg-primary/5 px-3 py-2.5">
                <div className="font-semibold text-foreground">
                  Vínculo automático ao concluir: {conversaContact.name}
                </div>
                <div className="text-[11px] text-muted-foreground">
                  {conversaContact.phone
                    ? `WhatsApp pré-preenchido (${conversaContact.phone}) e vínculo 1:1 ativado ao enviar.`
                    : "O cadastro criado será vinculado automaticamente a este contato do Conversa."}
                </div>
              </div>
            ) : null}

            <div className="space-y-2">
              <div className="font-semibold text-foreground">Papéis da Pessoa *</div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                {INVITE_ROLE_DEFINITIONS.map((role) => {
                  const checked = selectedRoles.includes(role.value);
                  return (
                    <label
                      key={role.value}
                      className={`flex items-center gap-2 rounded-md border px-2.5 py-2 cursor-pointer transition-colors ${
                        checked
                          ? "border-primary bg-primary/5 text-foreground font-medium"
                          : "border-border bg-background text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleRole(role.value)}
                        className="h-3.5 w-3.5 accent-primary"
                      />
                      <span>{role.label}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <div className="font-semibold text-foreground">Validade do Link</div>
                <div className="flex items-center gap-1.5">
                  {EXPIRATION_OPTIONS.map((opt) => (
                    <Button
                      key={opt.value}
                      type="button"
                      size="sm"
                      variant={expiresInHours === opt.value ? "default" : "outline"}
                      onClick={() => setExpiresInHours(opt.value)}
                      className="h-8 text-xs flex-1"
                    >
                      {opt.label}
                    </Button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="font-semibold text-foreground block">
                  Observação interna (opcional)
                </label>
                <ClearableInput
                  placeholder="Ex: Envio financeiro / obra central"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  onClear={() => setNote("")}
                />
              </div>
            </div>

            <div className="flex justify-end">
              <Button
                type="button"
                size="sm"
                disabled={generating || selectedRoles.length === 0}
                onClick={handleGenerate}
                className="gap-1.5"
              >
                {generating ? (
                  <IconLoader2 size={14} className="animate-spin" />
                ) : (
                  <IconLink size={14} />
                )}
                <span>{generating ? "Gerando..." : "Gerar Link"}</span>
              </Button>
            </div>

            {generatedInvite ? (
              <div
                data-testid="generated-invite-box"
                className="space-y-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3"
              >
                <div className="text-xs font-semibold text-foreground">
                  Link gerado (uso único · válido até {isoToBrDate(generatedInvite.expires_at)})
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="flex-1 min-w-[220px]">
                    <ClearableInput
                      readOnly
                      value={buildFullUrl(generatedInvite.registration_path)}
                    />
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      void handleCopyUrl(generatedInvite.registration_path, generatedInvite.id)
                    }
                    className="gap-1.5"
                  >
                    {copiedId === generatedInvite.id ? (
                      <IconCheck size={14} />
                    ) : (
                      <IconCopy size={14} />
                    )}
                    <span>{copiedId === generatedInvite.id ? "Copiado!" : "Copiar"}</span>
                  </Button>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => void handleCopyMessage()}
                    data-testid="auto-cadastro-copy-message-btn"
                    className="gap-1.5"
                  >
                    {copiedMessage ? <IconCheck size={14} /> : <IconCopy size={14} />}
                    <span>{copiedMessage ? "Mensagem copiada!" : "Copiar mensagem"}</span>
                  </Button>

                  {onSendToChat ? (
                    <Button
                      type="button"
                      size="sm"
                      disabled={sendingToChat || sentToChat}
                      onClick={handleSendInviteToChat}
                      className="gap-1.5"
                    >
                      <IconSend size={14} />
                      <span>
                        {sentToChat
                          ? "Enviado no chat"
                          : sendingToChat
                            ? "Enviando..."
                            : "Enviar no chat"}
                      </span>
                    </Button>
                  ) : null}
                </div>
                {renderedInviteMessage ? (
                  <div
                    data-testid="auto-cadastro-message-preview"
                    className="rounded-md border border-primary/20 bg-background/80 px-3 py-2 space-y-1"
                  >
                    <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                      Prévia da mensagem
                    </div>
                    <ChatFormattedBody text={renderedInviteMessage} isOutbound={true} />
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">
                Acompanhamento dos convites de auto-cadastro deste workspace
              </span>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => void loadInvites()}
                className="h-7 px-2 text-xs gap-1"
              >
                <IconRefresh size={13} className={loadingList ? "animate-spin" : ""} />
                <span>Atualizar</span>
              </Button>
            </div>

            {invites.length === 0 ? (
              <div className="rounded-md border border-border bg-muted/20 px-4 py-8 text-center text-muted-foreground">
                Nenhum link de auto-cadastro gerado ainda.
              </div>
            ) : (
              <div className="max-h-80 overflow-y-auto divide-y divide-border rounded-md border border-border">
                {invites.map((inv) => {
                  const st = STATUS_LABELS[inv.status] || STATUS_LABELS.pending;
                  const roleNames = (inv.roles || [inv.default_role])
                    .map((r) => ROLE_LABEL_MAP.get(r) || r)
                    .join(" · ");
                  return (
                    <div
                      key={inv.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 bg-background"
                    >
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`font-semibold ${st.className}`}>{st.label}</span>
                          <span className="text-foreground font-medium">{roleNames}</span>
                          <span className="text-muted-foreground">
                            · Expira {isoToBrDate(inv.expires_at)}
                          </span>
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          {inv.person_name
                            ? `Pessoa criada: ${inv.person_name}`
                            : inv.conversa_contact_name
                              ? `Contato: ${inv.conversa_contact_name}`
                              : "Link avulso"}
                          {inv.note ? ` · ${inv.note}` : ""}
                        </div>
                      </div>

                      {inv.status === "pending" ? (
                        <div className="flex items-center gap-1.5 shrink-0">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              void handleCopyUrl(inv.registration_path, inv.id)
                            }
                            className="h-7 px-2 text-[11px] gap-1"
                          >
                            <IconCopy size={12} />
                            <span>{copiedId === inv.id ? "Copiado!" : "Copiar"}</span>
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            disabled={revokingId === inv.id}
                            onClick={() => void handleRevoke(inv.id)}
                            className="h-7 px-2 text-[11px] gap-1 text-destructive hover:text-destructive"
                          >
                            <IconBan size={12} />
                            <span>{revokingId === inv.id ? "Revogando..." : "Revogar"}</span>
                          </Button>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
};
