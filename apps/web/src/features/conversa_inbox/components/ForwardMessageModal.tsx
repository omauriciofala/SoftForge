import React, { useEffect, useMemo, useState } from "react";
import {
  IconArrowForwardUp,
  IconCheck,
  IconFileText,
  IconHeadphones,
  IconMessage,
  IconPhoto,
  IconSearch,
  IconUsersGroup,
  IconVideo,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { resolveChatDocumentMeta } from "@/components/ui/chat-gallery-modal";
import { resolveChatMediaCaption } from "@/components/ui/chat-media-mosaic";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import {
  ContactPersonLinkIcon,
  getContactPersonAvatarRingClass,
} from "@/features/conversa_inbox/components/ContactPersonLinkIndicator";
import { Modal } from "@/components/ui/modal";
import { type ConversaContactItem } from "@/features/conversa_contacts/components/ConversaContactEditModal";
import { type PessoasPerson } from "@/features/pessoas_todas/pessoasApi";
import { withAuthMediaUrl } from "@/features/storage/types";
import { cn } from "@/lib/utils";

export type ForwardTargetKind = "thread" | "contact" | "person" | "group";

export interface ForwardItemDraft {
  message_type: string;
  body: string;
  stored_file_id?: string | null;
  media_url?: string | null;
  media_filename?: string | null;
  media_mime_type?: string | null;
}

export interface ForwardablePayload {
  items: ForwardItemDraft[];
  initialCaption: string;
  isTextOnly: boolean;
  summaryLabel: string;
  previewThumbUrl?: string | null;
}

export interface ForwardTargetOption {
  key: string;
  kind: ForwardTargetKind;
  targetId: string;
  name: string;
  subtitle: string;
  phone?: string;
  seed?: string;
  isGroup?: boolean;
  personId?: string | null;
  personName?: string | null;
  organizationPersonId?: string | null;
  organizationPersonName?: string | null;
}

export interface ForwardableSourceMessage {
  id: string;
  message_type: string;
  body: string;
  caption?: string | null;
  stored_file_id?: string | null;
  media_url?: string | null;
  media_filename?: string | null;
  media_mime_type?: string | null;
}

interface ForwardThreadDto {
  id: string;
  contact_id: string;
  contact_name: string;
  contact_wa_identity: string;
  contact_phone?: string | null;
  contact_person_id?: string | null;
  contact_person_name?: string | null;
  contact_organization_person_id?: string | null;
  contact_organization_person_name?: string | null;
  channel: string;
  status: string;
  closed_at?: string | null;
}

interface ForwardGroupDto {
  id: string;
  group_jid: string;
  instance_name: string;
  subject: string;
  participant_count: number;
  is_monitored: boolean;
  is_announce?: boolean;
  me_is_admin?: boolean;
  is_participant?: boolean;
  can_send_messages?: boolean;
}

interface ForwardMessageModalProps {
  open: boolean;
  workspaceId: string;
  payload: ForwardablePayload | null;
  onClose: () => void;
  onForwarded?: (succeededCount: number) => void;
}

type DestinationFilterTab = "all" | "threads" | "contacts" | "groups";

function normalizePhoneKey(raw: string | null | undefined): string {
  const digits = (raw || "").replace(/\D+/g, "");
  if (digits.length < 8) return "";
  if ((digits.length === 10 || digits.length === 11) && !digits.startsWith("55")) {
    return `55${digits}`;
  }
  return digits;
}

function extractUsablePhone(rawIdentity: string | null | undefined): string {
  const clean = (rawIdentity || "").trim();
  if (!clean) return "";
  const lower = clean.toLowerCase();
  if (lower.endsWith("@lid") || lower.endsWith("@g.us")) return "";
  const local = clean.split("@")[0]?.split(":")[0] || "";
  const digits = local.replace(/\D+/g, "");
  return digits.length >= 8 && digits.length <= 15 ? digits : "";
}

/**
 * Monta o pacote de encaminhamento a partir de 1 mensagem ou de um álbum inteiro de imagens.
 */
export function buildForwardPayloadFromMessages(
  sourceMessages: readonly ForwardableSourceMessage[]
): ForwardablePayload | null {
  if (!sourceMessages.length) return null;
  const first = sourceMessages[0];
  const isAlbum = sourceMessages.length > 1;
  const firstType = (first.message_type || "text").toLowerCase();

  let initialCaption = "";
  let isTextOnly = false;
  let summaryLabel = "";
  let previewThumbUrl: string | null = null;

  if (isAlbum) {
    const captions: string[] = [];
    for (const item of sourceMessages) {
      const cap = resolveChatMediaCaption({
        body: item.body,
        caption: item.caption,
      });
      if (cap && !captions.includes(cap)) {
        captions.push(cap);
      }
    }
    initialCaption = captions.join("\n");
    summaryLabel = `Álbum com ${sourceMessages.length} imagens`;
    previewThumbUrl = withAuthMediaUrl(first.media_url);
  } else if (firstType === "text" || firstType === "template") {
    isTextOnly = true;
    initialCaption = (first.body || "").trim();
    summaryLabel = initialCaption.slice(0, 90) || "Mensagem de texto";
  } else if (firstType === "document") {
    const docMeta = resolveChatDocumentMeta(
      first.body,
      first.media_url,
      first.media_mime_type,
      first.media_filename,
      first.caption
    );
    initialCaption = docMeta.caption || "";
    summaryLabel = docMeta.displayTitle;
  } else {
    initialCaption =
      resolveChatMediaCaption({
        body: first.body,
        caption: first.caption,
      }) || "";
    const fname = (first.media_filename || "").trim();
    if (firstType === "image") {
      summaryLabel = fname || "Imagem";
      previewThumbUrl = withAuthMediaUrl(first.media_url);
    } else if (firstType === "video") {
      summaryLabel = fname || "Vídeo";
    } else if (firstType === "audio") {
      summaryLabel = fname || "Áudio";
    } else {
      summaryLabel = fname || "Mídia";
    }
  }

  return {
    items: sourceMessages.map((msg) => ({
      message_type: msg.message_type || "text",
      body: msg.body || "",
      stored_file_id: msg.stored_file_id ?? null,
      media_url: msg.media_url ?? null,
      media_filename: msg.media_filename ?? null,
      media_mime_type: msg.media_mime_type ?? null,
    })),
    initialCaption,
    isTextOnly,
    summaryLabel,
    previewThumbUrl,
  };
}

export const ForwardMessageModal: React.FC<ForwardMessageModalProps> = ({
  open,
  workspaceId,
  payload,
  onClose,
  onForwarded,
}) => {
  const [caption, setCaption] = useState("");
  const [search, setSearch] = useState("");
  const [filterTab, setFilterTab] = useState<DestinationFilterTab>("all");
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [threads, setThreads] = useState<ForwardThreadDto[]>([]);
  const [contacts, setContacts] = useState<ConversaContactItem[]>([]);
  const [pessoas, setPessoas] = useState<PessoasPerson[]>([]);
  const [groups, setGroups] = useState<ForwardGroupDto[]>([]);
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);

  useEffect(() => {
    if (!open || !payload) {
      setSearch("");
      setFilterTab("all");
      setSelectedKeys([]);
      setErrorMsg(null);
      return;
    }
    setCaption(payload.initialCaption || "");
    setErrorMsg(null);
    if (!workspaceId) return;

    const controller = new AbortController();
    setLoading(true);
    Promise.all([
      AXIOS_INSTANCE.get<ForwardThreadDto[]>(
        `/api/v1/workspaces/${workspaceId}/conversa/threads?status=open`,
        { signal: controller.signal }
      )
        .then((r) => (Array.isArray(r.data) ? r.data : []))
        .catch(() => [] as ForwardThreadDto[]),
      AXIOS_INSTANCE.get<ConversaContactItem[]>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts`,
        { signal: controller.signal }
      )
        .then((r) => (Array.isArray(r.data) ? r.data : []))
        .catch(() => [] as ConversaContactItem[]),
      AXIOS_INSTANCE.get<PessoasPerson[]>(
        `/api/v1/workspaces/${workspaceId}/pessoas/list`,
        { signal: controller.signal }
      )
        .then((r) => (Array.isArray(r.data) ? r.data : []))
        .catch(() => [] as PessoasPerson[]),
      AXIOS_INSTANCE.get<ForwardGroupDto[]>(
        `/api/v1/workspaces/${workspaceId}/conversa/groups?monitored_only=true`,
        { signal: controller.signal }
      )
        .then((r) => (Array.isArray(r.data) ? r.data : []))
        .catch(() => [] as ForwardGroupDto[]),
    ])
      .then(([threadsData, contactsData, pessoasData, groupsData]) => {
        if (controller.signal.aborted) return;
        setThreads(threadsData);
        setContacts(contactsData);
        setPessoas(pessoasData);
        setGroups(groupsData);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [open, payload, workspaceId]);

  const destinationOptions = useMemo(() => {
    const result: ForwardTargetOption[] = [];
    const seenContactIds = new Set<string>();
    const seenPersonIds = new Set<string>();
    const seenPhoneKeys = new Set<string>();

    // 1. Conversas 1:1 abertas
    for (const t of threads) {
      if (!t || (t.status !== "open" || t.closed_at)) continue;
      const phone = t.contact_phone || extractUsablePhone(t.contact_wa_identity);
      const phoneKey = normalizePhoneKey(phone);
      const displayName = (t.contact_person_name || t.contact_name || phone || t.contact_wa_identity).trim();
      seenContactIds.add(t.contact_id);
      if (t.contact_person_id) seenPersonIds.add(t.contact_person_id);
      if (phoneKey) seenPhoneKeys.add(phoneKey);

      result.push({
        key: `thread:${t.id}`,
        kind: "thread",
        targetId: t.id,
        name: displayName,
        subtitle: phone ? `Conversa · ${phone}` : "Conversa",
        phone: phone || undefined,
        seed: t.contact_wa_identity || t.id,
        personId: t.contact_person_id ?? null,
        personName: t.contact_person_name ?? null,
        organizationPersonId: t.contact_organization_person_id ?? null,
        organizationPersonName: t.contact_organization_person_name ?? null,
      });
    }

    // 2. Contatos omnichannel (que não estão já com conversa aberta)
    for (const c of contacts) {
      if (!c || seenContactIds.has(c.id)) continue;
      if (c.person_id && seenPersonIds.has(c.person_id)) continue;
      const phone = c.phone || extractUsablePhone(c.wa_identity);
      const phoneKey = normalizePhoneKey(phone);
      if (phoneKey && seenPhoneKeys.has(phoneKey)) continue;

      seenContactIds.add(c.id);
      if (c.person_id) seenPersonIds.add(c.person_id);
      if (phoneKey) seenPhoneKeys.add(phoneKey);

      const displayName = (c.person_name || c.name || phone || c.wa_identity).trim();
      result.push({
        key: `contact:${c.id}`,
        kind: "contact",
        targetId: c.id,
        name: displayName,
        subtitle: phone ? `Contato · ${phone}` : "Contato",
        phone: phone || undefined,
        seed: c.wa_identity || c.id,
        personId: c.person_id ?? null,
        personName: c.person_name ?? null,
        organizationPersonId: c.organization_person_id ?? null,
        organizationPersonName: c.organization_person_name ?? null,
      });
    }

    // 3. Pessoas com telefone válido (que ainda não entraram como conversa ou contato)
    for (const p of pessoas) {
      if (!p || p.is_trashed || p.status !== "active") continue;
      if (seenPersonIds.has(p.id)) continue;
      if (p.whatsapp_contact_id && seenContactIds.has(p.whatsapp_contact_id)) continue;
      const phone = p.ct_whatsapp_phone || p.ct_mobile_phone || p.ct_landline_phone || "";
      const phoneKey = normalizePhoneKey(phone);
      if (!phoneKey || seenPhoneKeys.has(phoneKey)) continue;

      seenPersonIds.add(p.id);
      seenPhoneKeys.add(phoneKey);

      const displayName = (p.name || p.profile_name || phone).trim();
      result.push({
        key: `person:${p.id}`,
        kind: "person",
        targetId: p.id,
        name: displayName,
        subtitle: `Pessoa · ${phone}`,
        phone,
        seed: p.id,
        personId: p.id,
        personName: displayName,
      });
    }

    // 4. Grupos monitorados de WhatsApp (apenas onde a instância pode enviar mensagens)
    for (const g of groups) {
      if (!g) continue;
      if (
        g.can_send_messages === false ||
        g.is_participant === false ||
        (g.is_announce === true && g.me_is_admin !== true)
      ) {
        continue;
      }
      result.push({
        key: `group:${g.id}`,
        kind: "group",
        targetId: g.id,
        name: g.subject,
        subtitle: `Grupo · ${g.participant_count} membros`,
        seed: g.group_jid || g.id,
        isGroup: true,
      });
    }

    return result;
  }, [threads, contacts, pessoas, groups]);

  const filteredDestinations = useMemo(() => {
    const q = search.trim().toLowerCase();
    const digitsQ = search.replace(/\D+/g, "");
    return destinationOptions.filter((opt) => {
      if (filterTab === "threads" && opt.kind !== "thread") return false;
      if (filterTab === "contacts" && opt.kind !== "contact" && opt.kind !== "person") {
        return false;
      }
      if (filterTab === "groups" && opt.kind !== "group") return false;
      if (!q && !digitsQ) return true;
      const matchText =
        opt.name.toLowerCase().includes(q) || opt.subtitle.toLowerCase().includes(q);
      const optDigits = (opt.phone || "").replace(/\D+/g, "");
      const matchDigits = digitsQ.length > 0 && optDigits.includes(digitsQ);
      return matchText || matchDigits;
    });
  }, [destinationOptions, filterTab, search]);

  const selectedSet = useMemo(() => new Set(selectedKeys), [selectedKeys]);

  const toggleTarget = (key: string) => {
    setSelectedKeys((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key]
    );
  };

  const canSubmit =
    !submitting &&
    Boolean(payload) &&
    selectedKeys.length > 0 &&
    (!payload?.isTextOnly || caption.trim().length > 0);

  const handleSubmit = async () => {
    if (!payload || !canSubmit) return;
    const optionMap = new Map(destinationOptions.map((o) => [o.key, o]));
    const targets = selectedKeys
      .map((k) => optionMap.get(k))
      .filter((o): o is ForwardTargetOption => Boolean(o))
      .map((o) => ({
        kind: o.kind,
        target_id: o.targetId,
        phone: o.phone ?? null,
        name: o.name,
      }));

    if (targets.length === 0) return;

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        total_targets: number;
        succeeded_count: number;
        failed_count: number;
        results: Array<{ success: boolean; error?: string | null }>;
      }>(`/api/v1/workspaces/${workspaceId}/conversa/messages/forward`, {
        items: payload.items,
        targets,
        caption_override: caption.trim(),
      });
      const data = res.data;
      if (data.succeeded_count === 0) {
        const firstErr = data.results.find((r) => !r.success)?.error;
        setErrorMsg(firstErr || "Não foi possível encaminhar para os destinos escolhidos.");
        return;
      }
      onForwarded?.(data.succeeded_count);
      onClose();
    } catch (err: any) {
      const apiMsg =
        err?.response?.data?.message ||
        err?.response?.data?.detail ||
        "Falha ao encaminhar mensagem.";
      setErrorMsg(String(apiMsg));
    } finally {
      setSubmitting(false);
    }
  };

  const firstType = (payload?.items[0]?.message_type || "text").toLowerCase();

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      title="Encaminhar"
      icon={<IconArrowForwardUp size={18} />}
      subHeader={
        payload ? (
          <div className="space-y-3">
            {/* Resumo compacto do item/álbum encaminhado */}
            <div className="flex items-center gap-3 rounded-lg border border-border bg-card px-3 py-2">
              {payload.previewThumbUrl ? (
                <img
                  src={payload.previewThumbUrl}
                  alt={payload.summaryLabel}
                  className="h-10 w-10 rounded-md object-cover border border-border shrink-0"
                />
              ) : (
                <div className="h-9 w-9 rounded-md bg-muted flex items-center justify-center text-muted-foreground shrink-0">
                  {firstType === "image" ? (
                    <IconPhoto size={16} />
                  ) : firstType === "video" ? (
                    <IconVideo size={16} />
                  ) : firstType === "audio" ? (
                    <IconHeadphones size={16} />
                  ) : firstType === "document" ? (
                    <IconFileText size={16} />
                  ) : (
                    <IconMessage size={16} />
                  )}
                </div>
              )}
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold text-foreground truncate">
                  {payload.summaryLabel}
                </p>
                <p className="text-[11px] text-muted-foreground truncate">
                  Envio limpo sem marcação de encaminhamento
                </p>
              </div>
            </div>

            {/* Campo para manter, editar ou limpar a legenda / mensagem */}
            <div className="space-y-1">
              <label
                htmlFor="forward-caption-input"
                className="text-xs font-normal text-muted-foreground"
              >
                {payload.isTextOnly ? "Mensagem" : "Legenda"}
              </label>
              <ClearableInput
                id="forward-caption-input"
                value={caption}
                onChange={(e) => setCaption(e.target.value)}
                onClear={() => setCaption("")}
                placeholder={
                  payload.isTextOnly
                    ? "Digite a mensagem a encaminhar..."
                    : "Opcional: edite ou limpe a legenda antes de enviar"
                }
                className="h-8 text-xs"
              />
            </div>

            {/* Busca e filtro rápido de destinos */}
            <div className="flex flex-col sm:flex-row sm:items-center gap-2">
              <ClearableInput
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onClear={() => setSearch("")}
                placeholder="Filtrar conversa, contato, pessoa ou grupo..."
                leftIcon={<IconSearch size={14} />}
                containerClassName="flex-1"
                className="h-8 text-xs"
              />
              <div className="flex items-center gap-1 rounded-md bg-muted/60 p-0.5 border border-border/60 shrink-0">
                {(
                  [
                    { id: "all", label: "Todos" },
                    { id: "threads", label: "Conversas" },
                    { id: "contacts", label: "Contatos" },
                    { id: "groups", label: "Grupos" },
                  ] as Array<{ id: DestinationFilterTab; label: string }>
                ).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setFilterTab(tab.id)}
                    className={cn(
                      "rounded px-2 py-1 text-[11px] font-medium transition-colors",
                      filterTab === tab.id
                        ? "bg-background text-primary shadow-2xs border border-border"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            {errorMsg && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                {errorMsg}
              </div>
            )}
          </div>
        ) : null
      }
      footer={
        <>
          <span className="text-xs text-muted-foreground">
            {selectedKeys.length === 0
              ? "Nenhum destino selecionado"
              : `${selectedKeys.length} selecionado(s)`}
          </span>
          <div className="flex items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={!canSubmit}
              onClick={() => void handleSubmit()}
              data-testid="forward-submit-btn"
              className="gap-1.5"
            >
              <IconArrowForwardUp size={15} />
              <span>{submitting ? "Encaminhando..." : "Encaminhar"}</span>
            </Button>
          </div>
        </>
      }
    >
      {loading ? (
        <div className="py-10 text-center text-xs text-muted-foreground">
          Carregando conversas, contatos e grupos...
        </div>
      ) : filteredDestinations.length === 0 ? (
        <div className="py-10 text-center text-xs text-muted-foreground">
          Nenhum destino encontrado para o filtro informado.
        </div>
      ) : (
        <div className="divide-y divide-border/60 rounded-lg border border-border bg-card">
          {filteredDestinations.map((opt) => {
            const isSelected = selectedSet.has(opt.key);
            return (
              <button
                key={opt.key}
                type="button"
                onClick={() => toggleTarget(opt.key)}
                data-testid={`forward-target-${opt.kind}-${opt.targetId}`}
                className={cn(
                  "w-full px-3 py-2 flex items-center justify-between gap-3 text-left transition-colors",
                  isSelected ? "bg-primary/10" : "hover:bg-muted/40"
                )}
              >
                <div className="flex items-center gap-2.5 min-w-0 flex-1">
                  {opt.isGroup ? (
                    <div className="h-8 w-8 rounded-full bg-muted border border-border flex items-center justify-center text-muted-foreground shrink-0">
                      <IconUsersGroup size={15} />
                    </div>
                  ) : (
                    <ContactAvatar
                      workspaceId={workspaceId}
                      name={opt.name}
                      seed={opt.seed || opt.targetId}
                      size="sm"
                      className={getContactPersonAvatarRingClass({
                        personId: opt.personId,
                        personName: opt.personName,
                        organizationPersonId: opt.organizationPersonId,
                        organizationPersonName: opt.organizationPersonName,
                      })}
                    />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1 min-w-0">
                      <span className="text-xs font-semibold text-foreground truncate">
                        {opt.name}
                      </span>
                      {!opt.isGroup && (
                        <ContactPersonLinkIcon
                          size={13}
                          personId={opt.personId}
                          personName={opt.personName}
                          organizationPersonId={opt.organizationPersonId}
                          organizationPersonName={opt.organizationPersonName}
                        />
                      )}
                    </div>
                    <div className="text-[11px] text-muted-foreground truncate">
                      {opt.subtitle}
                    </div>
                  </div>
                </div>

                <span
                  className={cn(
                    "h-5 w-5 rounded-md border flex items-center justify-center shrink-0 transition-colors",
                    isSelected
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border bg-background text-transparent"
                  )}
                >
                  <IconCheck size={13} stroke={2.4} />
                </span>
              </button>
            );
          })}
        </div>
      )}
    </Modal>
  );
};
