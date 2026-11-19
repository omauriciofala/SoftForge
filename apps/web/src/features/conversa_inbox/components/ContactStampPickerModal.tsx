import React, { useEffect, useMemo, useState } from "react";
import {
  IconAddressBook,
  IconCheck,
  IconPlus,
  IconSend,
  IconUserPlus,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { Modal } from "@/components/ui/modal";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import { type GroupMentionParticipant } from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { type ConversaContactItem } from "@/features/conversa_contacts/components/ConversaContactEditModal";
import { type PessoasPerson } from "@/features/pessoas_todas/pessoasApi";
import { cn } from "@/lib/utils";

export interface ContactStampEntry {
  key: string;
  name: string;
  phone: string;
  formattedPhone: string;
  sourceLabel: string;
  seed?: string;
}

export interface ContactStampPickerModalProps {
  open: boolean;
  workspaceId: string;
  extraParticipants?: GroupMentionParticipant[];
  sending?: boolean;
  onClose: () => void;
  onInsert: (stampText: string) => void;
  onSendNow: (stampText: string) => Promise<void> | void;
}

/**
 * Formata um telefone para o padrão do Carimbo:
 * - Celular BR (11 dígitos com ou sem DDI 55): `XX X XXXX-XXXX` (ex.: `31 9 9988-7766`)
 * - Fixo BR (10 dígitos com ou sem DDI 55): `XX XXXX-XXXX` (ex.: `31 3344-5566`)
 * - Outros formatos internacionais: `+<dígitos>`
 */
export function formatContactStampPhone(raw: string | null | undefined): string {
  const digits = (raw || "").replace(/\D+/g, "");
  if (!digits) return "";
  const local =
    digits.startsWith("55") && (digits.length === 12 || digits.length === 13)
      ? digits.slice(2)
      : digits;

  if (local.length === 11) {
    return `${local.slice(0, 2)} ${local.slice(2, 3)} ${local.slice(3, 7)}-${local.slice(7, 11)}`;
  }
  if (local.length === 10) {
    return `${local.slice(0, 2)} ${local.slice(2, 6)}-${local.slice(6, 10)}`;
  }
  if (digits.length > 11 && !digits.startsWith("55")) {
    return `+${digits}`;
  }
  return (raw || "").trim() || digits;
}

/**
 * Monta um bloco de Carimbo compatível com WhatsApp + Markdown:
 * ```
 * *Nome:* XXXXX
 * *Tel.:* XX X XXXX-XXXX
 * ```
 */
export function buildContactStampBlock(name: string, phone: string): string {
  const cleanName = name.trim();
  const formattedPhone = formatContactStampPhone(phone);
  if (!cleanName && !formattedPhone) return "";
  if (!formattedPhone) {
    return `*Nome:* ${cleanName}`;
  }
  return `*Nome:* ${cleanName || formattedPhone}\n*Tel.:* ${formattedPhone}`;
}

/** Une 1 ou mais contatos selecionados no Carimbo, separados por linha em branco. */
export function buildContactsStampPayload(
  entries: Array<{ name: string; phone: string }>
): string {
  const blocks: string[] = [];
  for (const entry of entries) {
    const cleanName = (entry.name || "").trim();
    const cleanPhone = (entry.phone || "").trim();
    const phoneDigits = cleanPhone.replace(/\D+/g, "");
    if (!cleanName || phoneDigits.length < 8) continue;
    const block = buildContactStampBlock(cleanName, cleanPhone);
    if (block) blocks.push(block);
  }
  return blocks.join("\n\n");
}

function normalizePhoneDedupKey(raw: string | null | undefined): string {
  const digits = (raw || "").replace(/\D+/g, "");
  if (digits.length < 8) return "";
  if (digits.startsWith("55") && (digits.length === 12 || digits.length === 13)) {
    return digits;
  }
  if (digits.length === 10 || digits.length === 11) {
    return `55${digits}`;
  }
  return digits;
}

function extractUsablePhoneFromIdentity(rawIdentity: string | null | undefined): string {
  const clean = (rawIdentity || "").trim();
  if (!clean) return "";
  const lower = clean.toLowerCase();
  if (lower.endsWith("@lid") || lower.endsWith("@g.us")) return "";
  const local = clean.split("@")[0]?.split(":")[0] || "";
  const digits = local.replace(/\D+/g, "");
  if (digits.length >= 10 && digits.length <= 15) {
    return digits;
  }
  return "";
}

function resolvePessoaRoleLabel(p: PessoasPerson): string {
  if (p.is_employee) return "Colaborador";
  if (p.is_customer) return "Cliente";
  if (p.is_supplier) return "Fornecedor";
  if (p.is_contact) return "Contato";
  return "Pessoa";
}

export const ContactStampPickerModal: React.FC<ContactStampPickerModalProps> = ({
  open,
  workspaceId,
  extraParticipants,
  sending = false,
  onClose,
  onInsert,
  onSendNow,
}) => {
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [conversaContacts, setConversaContacts] = useState<ConversaContactItem[]>([]);
  const [pessoasList, setPessoasList] = useState<PessoasPerson[]>([]);
  const [selectedEntries, setSelectedEntries] = useState<
    Array<{ key: string; name: string; phone: string }>
  >([]);
  const [customName, setCustomName] = useState("");
  const [customPhone, setCustomPhone] = useState("");

  useEffect(() => {
    if (!open) {
      setSearch("");
      setSelectedEntries([]);
      setCustomName("");
      setCustomPhone("");
      return;
    }
    if (!workspaceId) return;

    const controller = new AbortController();
    setLoading(true);
    Promise.all([
      AXIOS_INSTANCE.get<ConversaContactItem[]>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts`,
        { signal: controller.signal }
      )
        .then((res) => (Array.isArray(res.data) ? res.data : []))
        .catch(() => [] as ConversaContactItem[]),
      AXIOS_INSTANCE.get<PessoasPerson[]>(
        `/api/v1/workspaces/${workspaceId}/pessoas/list`,
        { signal: controller.signal }
      )
        .then((res) => (Array.isArray(res.data) ? res.data : []))
        .catch(() => [] as PessoasPerson[]),
    ])
      .then(([contactsData, pessoasData]) => {
        if (controller.signal.aborted) return;
        setConversaContacts(contactsData);
        setPessoasList(pessoasData);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [open, workspaceId]);

  const catalogEntries = useMemo(() => {
    const byPhoneKey = new Map<string, ContactStampEntry>();

    const upsertEntry = (
      rawName: string | null | undefined,
      rawPhone: string | null | undefined,
      sourceLabel: string,
      seed?: string
    ) => {
      const cleanName = (rawName || "").trim();
      const dedupKey = normalizePhoneDedupKey(rawPhone);
      if (!dedupKey || !cleanName) return;
      const formatted = formatContactStampPhone(rawPhone);
      if (!formatted) return;
      if (!byPhoneKey.has(dedupKey)) {
        byPhoneKey.set(dedupKey, {
          key: dedupKey,
          name: cleanName,
          phone: (rawPhone || "").trim() || dedupKey,
          formattedPhone: formatted,
          sourceLabel,
          seed,
        });
      }
    };

    // 1. Pessoas ativas do Cadastro Único (prioridade de nome civil/profissional)
    for (const p of pessoasList) {
      if (!p || p.is_trashed || p.status !== "active") continue;
      const phone =
        p.ct_whatsapp_phone || p.ct_mobile_phone || p.ct_landline_phone || "";
      const displayName = (p.name || p.profile_name || "").trim();
      if (phone && displayName) {
        upsertEntry(displayName, phone, resolvePessoaRoleLabel(p), p.id);
      }
    }

    // 2. Contatos Omnichannel do Conversa
    for (const c of conversaContacts) {
      if (!c) continue;
      const phone = c.phone || extractUsablePhoneFromIdentity(c.wa_identity);
      const displayName = (c.person_name || c.name || "").trim();
      if (phone && displayName) {
        upsertEntry(displayName, phone, "Contato Conversa", c.wa_identity || c.id);
      }
    }

    // 3. Participantes do grupo atual (/crm/grupos)
    if (extraParticipants?.length) {
      for (const part of extraParticipants) {
        if (!part || part.is_me) continue;
        const phone = part.phone || extractUsablePhoneFromIdentity(part.jid);
        const displayName = (part.person_name || part.display_name || "").trim();
        if (phone && displayName) {
          upsertEntry(displayName, phone, "Grupo", part.jid);
        }
      }
    }

    return Array.from(byPhoneKey.values()).sort((a, b) =>
      a.name.localeCompare(b.name, "pt-BR", { sensitivity: "base" })
    );
  }, [pessoasList, conversaContacts, extraParticipants]);

  const filteredEntries = useMemo(() => {
    const q = search.trim().toLowerCase();
    const digitsQ = search.replace(/\D+/g, "");
    if (!q && !digitsQ) return catalogEntries;
    return catalogEntries.filter((item) => {
      const matchName = item.name.toLowerCase().includes(q);
      const matchSource = item.sourceLabel.toLowerCase().includes(q);
      const itemDigits = item.phone.replace(/\D+/g, "");
      const matchPhone =
        (digitsQ.length > 0 && itemDigits.includes(digitsQ)) ||
        item.formattedPhone.toLowerCase().includes(q);
      return matchName || matchSource || matchPhone;
    });
  }, [catalogEntries, search]);

  const selectedKeysSet = useMemo(
    () => new Set(selectedEntries.map((item) => item.key)),
    [selectedEntries]
  );

  const toggleSelectCatalogEntry = (entry: ContactStampEntry) => {
    setSelectedEntries((prev) => {
      if (prev.some((item) => item.key === entry.key)) {
        return prev.filter((item) => item.key !== entry.key);
      }
      return [...prev, { key: entry.key, name: entry.name, phone: entry.phone }];
    });
  };

  const canAddCustomEntry =
    customName.trim().length > 0 && customPhone.replace(/\D+/g, "").length >= 8;

  const handleAddCustomEntry = () => {
    if (!canAddCustomEntry) return;
    const key =
      normalizePhoneDedupKey(customPhone) || `custom_${Date.now()}_${Math.random()}`;
    const nextName = customName.trim();
    const nextPhone = customPhone.trim();
    setSelectedEntries((prev) => {
      const filtered = prev.filter((item) => item.key !== key);
      return [...filtered, { key, name: nextName, phone: nextPhone }];
    });
    setCustomName("");
    setCustomPhone("");
  };

  const effectiveEntries = useMemo(() => {
    const list = [...selectedEntries];
    if (canAddCustomEntry) {
      list.push({
        key: normalizePhoneDedupKey(customPhone) || "pending_custom",
        name: customName.trim(),
        phone: customPhone.trim(),
      });
    }
    return list;
  }, [selectedEntries, canAddCustomEntry, customName, customPhone]);

  const previewPayload = useMemo(
    () => buildContactsStampPayload(effectiveEntries),
    [effectiveEntries]
  );

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      closeOnBackdrop
      icon={<IconAddressBook size={18} />}
      title="Compartilhar Contato (Carimbo)"
      subtitle="Selecione um ou mais contatos ou informe manualmente para inserir ou enviar"
      subHeader={
        <ClearableInput
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onClear={() => setSearch("")}
          placeholder="Buscar por nome, telefone ou origem..."
          aria-label="Buscar contato para compartilhar"
        />
      }
      bodyClassName="p-4 space-y-4"
      footer={
        <>
          <div className="text-xs text-muted-foreground">
            {effectiveEntries.length === 0
              ? "Nenhum contato selecionado"
              : `${effectiveEntries.length} ${effectiveEntries.length === 1 ? "contato pronto" : "contatos prontos"}`}
          </div>
          <div className="flex items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Cancelar
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="contact-stamp-send-now-btn"
              disabled={!previewPayload || sending}
              onClick={() => void onSendNow(previewPayload)}
              className="gap-1.5"
            >
              <IconSend size={14} />
              <span>Enviar agora</span>
            </Button>
            <Button
              type="button"
              size="sm"
              data-testid="contact-stamp-insert-btn"
              disabled={!previewPayload || sending}
              onClick={() => onInsert(previewPayload)}
              className="gap-1.5"
            >
              <IconCheck size={14} />
              <span>Inserir na mensagem</span>
            </Button>
          </div>
        </>
      }
    >
      {/* 1. Lista unificada de Contatos e Pessoas */}
      <div className="space-y-1.5">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          Contatos do Workspace ({filteredEntries.length})
        </div>
        {loading ? (
          <div className="py-8 text-center text-xs text-muted-foreground">
            Carregando contatos e pessoas...
          </div>
        ) : filteredEntries.length === 0 ? (
          <div className="py-6 text-center text-xs text-muted-foreground border border-dashed border-border rounded-lg">
            Nenhum contato com telefone encontrado para a busca atual.
          </div>
        ) : (
          <div className="max-h-56 overflow-y-auto rounded-lg border border-border divide-y divide-border/60">
            {filteredEntries.map((item) => {
              const isSelected = selectedKeysSet.has(item.key);
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => toggleSelectCatalogEntry(item)}
                  data-testid={`contact-stamp-option-${item.key}`}
                  className={cn(
                    "w-full text-left px-3 py-2 flex items-center justify-between gap-3 transition-colors",
                    isSelected ? "bg-primary/10" : "hover:bg-muted/50"
                  )}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <ContactAvatar
                      workspaceId={workspaceId}
                      name={item.name}
                      seed={item.seed || item.key}
                      avatarTarget={item.phone}
                      size="sm"
                    />
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-foreground truncate">
                        {item.name}
                      </div>
                      <div className="text-[11px] text-muted-foreground flex items-center gap-1.5">
                        <span className="font-mono">{item.formattedPhone}</span>
                        <span>·</span>
                        <span>{item.sourceLabel}</span>
                      </div>
                    </div>
                  </div>
                  <div
                    className={cn(
                      "h-5 w-5 rounded border flex items-center justify-center shrink-0 transition-colors",
                      isSelected
                        ? "bg-primary border-primary text-primary-foreground"
                        : "border-border bg-background text-transparent"
                    )}
                  >
                    <IconCheck size={12} />
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* 2. Bloco Contato avulso */}
      <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2.5">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
          <IconUserPlus size={14} className="text-primary" />
          <span>Contato avulso</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-2 items-end">
          <div>
            <label className="block text-[11px] text-muted-foreground mb-1">
              Nome
            </label>
            <ClearableInput
              value={customName}
              onChange={(e) => setCustomName(e.target.value)}
              onClear={() => setCustomName("")}
              placeholder="Ex.: Maria Oliveira"
              aria-label="Nome do contato avulso"
            />
          </div>
          <div>
            <label className="block text-[11px] text-muted-foreground mb-1">
              Telefone
            </label>
            <ClearableInput
              value={customPhone}
              onChange={(e) => setCustomPhone(e.target.value)}
              onClear={() => setCustomPhone("")}
              placeholder="Ex.: 31 9 9988-7766"
              aria-label="Telefone do contato avulso"
            />
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={handleAddCustomEntry}
            disabled={!canAddCustomEntry}
            className="h-9 gap-1 shrink-0"
          >
            <IconPlus size={14} />
            <span>Adicionar</span>
          </Button>
        </div>
      </div>

      {/* 3. Selecionados e Pré-visualização ao vivo do Carimbo */}
      {selectedEntries.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {selectedEntries.map((entry) => (
            <div
              key={entry.key}
              className="inline-flex items-center gap-1.5 rounded-md border border-primary/30 bg-primary/10 px-2 py-1 text-[11px] font-medium text-foreground"
            >
              <span>{entry.name}</span>
              <span className="font-mono text-muted-foreground">
                {formatContactStampPhone(entry.phone)}
              </span>
              <button
                type="button"
                onClick={() =>
                  setSelectedEntries((prev) =>
                    prev.filter((item) => item.key !== entry.key)
                  )
                }
                aria-label={`Remover ${entry.name}`}
                className="text-muted-foreground hover:text-destructive"
              >
                <IconX size={12} />
              </button>
            </div>
          ))}
        </div>
      )}

      {previewPayload ? (
        <div className="rounded-lg border border-border bg-card p-3 space-y-1.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Pré-visualização do Carimbo
          </div>
          <div
            data-testid="contact-stamp-preview"
            className="rounded-lg bg-muted/40 border border-border/70 px-3 py-2"
          >
            <ChatFormattedBody text={previewPayload} />
          </div>
        </div>
      ) : null}
    </Modal>
  );
};
