import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAddressBook,
  IconMessageCircle,
  IconUser,
  IconUserPlus,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ContactAvatar, isDemoPhoneDigits } from "@/components/ui/contact-avatar";
import { type ConversaContactItem } from "@/features/conversa_contacts/components/ConversaContactEditModal";
import { formatContactStampPhone } from "@/features/conversa_inbox/components/ContactStampPickerModal";
import { type PessoasPerson } from "@/features/pessoas_todas/pessoasApi";
import { cn } from "@/lib/utils";

export interface DetectedMessageContact {
  phoneKey: string;
  rawPhone: string;
  formattedPhone: string;
  extractedName: string;
  sourceKind: "stamp" | "loose";
}

export type MessageContactSegment =
  | { kind: "text"; content: string }
  | { kind: "stamp_card"; contact: DetectedMessageContact };

export interface SegmentedMessageContacts {
  segments: MessageContactSegment[];
  appendedLooseContacts: DetectedMessageContact[];
  allContacts: DetectedMessageContact[];
}

export interface ChatContactDirectory {
  conversaContacts: ConversaContactItem[];
  persons: PessoasPerson[];
  contactByAlias: Map<string, ConversaContactItem>;
  personByAlias: Map<string, PessoasPerson>;
}

export interface ResolvedMessageContact {
  detected: DetectedMessageContact;
  existsInBase: boolean;
  conversaContact: ConversaContactItem | null;
  person: PessoasPerson | null;
  displayName: string;
  secondaryPersonName: string | null;
  avatarUrl: string | null;
  avatarTarget: string;
  seed: string;
}

const VALID_BR_DDDS = new Set([
  "11", "12", "13", "14", "15", "16", "17", "18", "19",
  "21", "22", "24", "27", "28",
  "31", "32", "33", "34", "35", "37", "38",
  "41", "42", "43", "44", "45", "46", "47", "48", "49",
  "51", "53", "54", "55",
  "61", "62", "63", "64", "65", "66", "67", "68", "69",
  "71", "73", "74", "75", "77", "79",
  "81", "82", "83", "84", "85", "86", "87", "88", "89",
  "91", "92", "93", "94", "95", "96", "97", "98", "99",
]);

function isValidBrazilDdd(ddd: string): boolean {
  return VALID_BR_DDDS.has(ddd);
}

/**
 * Converte telefone ou JID em chave canônica numérica (ex.: `5531999887766`).
 * Ignora JIDs `@lid` e `@g.us`.
 */
export function normalizeChatContactPhoneKey(
  raw: string | null | undefined,
  allowShortLocal = false
): string {
  let clean = (raw || "").trim();
  if (!clean) return "";
  const lower = clean.toLowerCase();
  if (lower.endsWith("@lid") || lower.endsWith("@g.us")) return "";
  if (clean.includes("@")) {
    clean = clean.split("@")[0]?.split(":")[0] || "";
  }
  const digits = clean.replace(/\D+/g, "");
  if (!digits) return "";

  if ((digits.length === 10 || digits.length === 11) && isValidBrazilDdd(digits.slice(0, 2))) {
    return `55${digits}`;
  }
  if (
    (digits.length === 12 || digits.length === 13) &&
    digits.startsWith("55") &&
    isValidBrazilDdd(digits.slice(2, 4))
  ) {
    return digits;
  }
  if (digits.length >= 10 && digits.length <= 15) {
    return digits;
  }
  if (allowShortLocal && digits.length >= 8 && digits.length <= 9) {
    return digits;
  }
  return "";
}

/** Retorna chave canônica e alias com/sem o 9º dígito móvel brasileiro para lookup flexível. */
export function buildPhoneLookupAliases(
  raw: string | null | undefined,
  allowShortLocal = false
): string[] {
  const key = normalizeChatContactPhoneKey(raw, allowShortLocal);
  if (!key) return [];
  const aliases = [key];
  if (key.startsWith("55") && key.length === 13 && isValidBrazilDdd(key.slice(2, 4))) {
    const ddd = key.slice(2, 4);
    const sub = key.slice(4);
    if (sub.startsWith("9") && /^[5-9]/.test(sub.slice(1))) {
      aliases.push(`55${ddd}${sub.slice(1)}`);
    }
  } else if (key.startsWith("55") && key.length === 12 && isValidBrazilDdd(key.slice(2, 4))) {
    const ddd = key.slice(2, 4);
    const sub = key.slice(4);
    if (/^[5-9]/.test(sub)) {
      aliases.push(`55${ddd}9${sub}`);
    }
  }
  return aliases;
}

export function toCanonicalWaDigits(raw: string | null | undefined): string {
  return normalizeChatContactPhoneKey(raw, true) || (raw || "").replace(/\D+/g, "");
}

const STAMP_NAME_LINE_RE =
  /^\s*(?:\*{1,2})?Nome(?:\s*:\s*\*{1,2}|\*{1,2}\s*:|\s*:)\s*(.+?)\s*$/i;
const STAMP_TEL_LINE_RE =
  /^\s*(?:\*{1,2})?(?:Tel\.?|Telefone|Cel\.?|Celular|WhatsApp)(?:\s*:\s*\*{1,2}|\*{1,2}\s*:|\s*:)\s*(.+?)\s*$/i;

function cleanCapturedStampValue(raw: string): string {
  return raw.replace(/^\*+|\*+$/g, "").trim();
}

function maskNonPhoneTokens(input: string): string {
  let masked = input;
  const maskMatch = (m: string) => " ".repeat(m.length);

  masked = masked.replace(/```[\s\S]*?```/g, maskMatch);
  masked = masked.replace(/`[^`\n]+`/g, maskMatch);
  masked = masked.replace(/\[[^\]\n]+\]\([^)\s]+\)/g, maskMatch);
  masked = masked.replace(/https?:\/\/[^\s<>]+/gi, maskMatch);
  masked = masked.replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, maskMatch);
  masked = masked.replace(/(^|[\s([{"'])@[0-9A-Za-z._-]+/g, maskMatch);
  masked = masked.replace(/\b\d{3}\.\d{3}\.\d{3}-\d{2}\b/g, maskMatch);
  masked = masked.replace(/\b\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2}\b/g, maskMatch);
  masked = masked.replace(/\b\d{5}-\d{3}\b/g, maskMatch);
  masked = masked.replace(/\b\d{1,2}\/\d{1,2}\/\d{2,4}\b/g, maskMatch);
  masked = masked.replace(/\b\d{4}-\d{2}-\d{2}\b/g, maskMatch);
  masked = masked.replace(/R\$\s*[\d.,]+/gi, maskMatch);
  masked = masked.replace(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, maskMatch);
  masked = masked.replace(/\b\d{1,3}(?:\.\d{1,3}){3}\b/g, maskMatch);
  return masked;
}

function extractLoosePhoneMatches(text: string): Array<{ index: number; raw: string; key: string }> {
  if (!text) return [];
  const masked = maskNonPhoneTokens(text);
  const found: Array<{ index: number; start: number; end: number; raw: string; key: string }> = [];

  const overlapsExisting = (start: number, end: number) =>
    found.some((f) => start < f.end && end > f.start);

  // 1. Telefones brasileiros formatados com DDD
  const brFormattedRe =
    /(?<![\w@./#-])(?:\+?55[\s.-]?)?(?:\([1-9][1-9]\)\s*|[1-9][1-9][\s.-]+)(?:9[\s.-]?)?[2-9]\d{3}[\s.-]?\d{4}(?![\w@.-])/g;
  let match: RegExpExecArray | null = null;
  while ((match = brFormattedRe.exec(masked)) !== null) {
    const raw = match[0].trim();
    const key = normalizeChatContactPhoneKey(raw, false);
    if (!key) continue;
    const start = match.index;
    const end = match.index + match[0].length;
    if (!overlapsExisting(start, end)) {
      found.push({ index: start, start, end, raw, key });
    }
  }

  // 2. Telefones internacionais explícitos (+DDI ...)
  const intlRe =
    /(?<![\w@./#-])\+(?!55\b)[1-9]\d{0,2}(?:[\s.-]?\(?\d{1,4}\)?){2,4}(?![\w@.-])/g;
  while ((match = intlRe.exec(masked)) !== null) {
    const raw = match[0].trim();
    const key = normalizeChatContactPhoneKey(raw, false);
    if (!key) continue;
    const start = match.index;
    const end = match.index + match[0].length;
    if (!overlapsExisting(start, end)) {
      found.push({ index: start, start, end, raw, key });
    }
  }

  // 3. Números brasileiros somente dígitos com DDD válido
  const brDigitsRe =
    /(?<![\w@./#-])(?:\+?55)?[1-9][1-9](?:9[5-9]\d{7}|[2-5]\d{7})(?![\w@.-])/g;
  while ((match = brDigitsRe.exec(masked)) !== null) {
    const raw = match[0].trim();
    const key = normalizeChatContactPhoneKey(raw, false);
    if (!key) continue;
    const start = match.index;
    const end = match.index + match[0].length;
    if (!overlapsExisting(start, end)) {
      found.push({ index: start, start, end, raw, key });
    }
  }

  found.sort((a, b) => a.index - b.index);
  return found.map(({ index, raw, key }) => ({ index, raw, key }));
}

/**
 * Segmenta uma mensagem de chat entre:
 * - blocos de texto comum (`{ kind: "text" }`);
 * - cartões de Carimbo (`{ kind: "stamp_card" }`) que substituem `*Nome:* ... / *Tel.:* ...`;
 * - telefones avulsos encontrados nos segmentos de texto (`appendedLooseContacts`), exibidos abaixo da frase.
 */
export function segmentMessageForContactCards(text: string): SegmentedMessageContacts {
  if (!text || !text.trim()) {
    return { segments: [], appendedLooseContacts: [], allContacts: [] };
  }

  const normalized = text.replace(/\r\n/g, "\n");
  const lines = normalized.split("\n");
  const segments: MessageContactSegment[] = [];
  const textBuffer: string[] = [];
  const stampKeys = new Set<string>();
  const allContacts: DetectedMessageContact[] = [];

  const flushText = () => {
    const joined = textBuffer.join("\n").trim();
    textBuffer.length = 0;
    if (joined) {
      segments.push({ kind: "text", content: joined });
    }
  };

  let i = 0;
  let insideFence = false;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      insideFence = !insideFence;
      textBuffer.push(line);
      i += 1;
      continue;
    }

    if (!insideFence && i + 1 < lines.length) {
      const nameMatch = STAMP_NAME_LINE_RE.exec(line);
      const telMatch = STAMP_TEL_LINE_RE.exec(lines[i + 1]);
      if (nameMatch && telMatch) {
        const extractedName = cleanCapturedStampValue(nameMatch[1]);
        const rawPhone = cleanCapturedStampValue(telMatch[1]);
        const phoneKey = normalizeChatContactPhoneKey(rawPhone, true);
        if (extractedName && phoneKey) {
          flushText();
          const formattedPhone = formatContactStampPhone(rawPhone) || rawPhone;
          const contact: DetectedMessageContact = {
            phoneKey,
            rawPhone,
            formattedPhone,
            extractedName,
            sourceKind: "stamp",
          };
          segments.push({ kind: "stamp_card", contact });
          for (const alias of buildPhoneLookupAliases(phoneKey, true)) {
            stampKeys.add(alias);
          }
          allContacts.push(contact);
          i += 2;
          continue;
        }
      }
    }

    textBuffer.push(line);
    i += 1;
  }
  flushText();

  const appendedLooseContacts: DetectedMessageContact[] = [];
  const seenLooseKeys = new Set<string>(stampKeys);

  for (const seg of segments) {
    if (seg.kind !== "text") continue;
    const looseMatches = extractLoosePhoneMatches(seg.content);
    for (const m of looseMatches) {
      const aliases = buildPhoneLookupAliases(m.key, false);
      if (aliases.some((alias) => seenLooseKeys.has(alias))) continue;
      for (const alias of aliases) {
        seenLooseKeys.add(alias);
      }
      const formattedPhone = formatContactStampPhone(m.raw) || m.raw;
      const contact: DetectedMessageContact = {
        phoneKey: m.key,
        rawPhone: m.raw,
        formattedPhone,
        extractedName: "",
        sourceKind: "loose",
      };
      appendedLooseContacts.push(contact);
      allContacts.push(contact);
    }
  }

  return { segments, appendedLooseContacts, allContacts };
}

/** Extrai lista deduplicada de contatos (Carimbos + telefones avulsos) de uma mensagem. */
export function extractMessageContacts(text: string | null | undefined): DetectedMessageContact[] {
  if (!text) return [];
  const { allContacts } = segmentMessageForContactCards(text);
  const deduped: DetectedMessageContact[] = [];
  const seenAliases = new Set<string>();
  for (const item of allContacts) {
    const aliases = buildPhoneLookupAliases(item.phoneKey, true);
    if (aliases.some((alias) => seenAliases.has(alias))) continue;
    for (const alias of aliases) {
      seenAliases.add(alias);
    }
    deduped.push(item);
  }
  return deduped;
}

export function buildChatContactDirectory(
  conversaContacts: ConversaContactItem[],
  persons: PessoasPerson[]
): ChatContactDirectory {
  const contactByAlias = new Map<string, ConversaContactItem>();
  const personByAlias = new Map<string, PessoasPerson>();

  for (const c of conversaContacts) {
    if (!c) continue;
    const candidates = [c.phone, c.wa_identity];
    for (const raw of candidates) {
      for (const alias of buildPhoneLookupAliases(raw, true)) {
        if (!contactByAlias.has(alias)) {
          contactByAlias.set(alias, c);
        }
      }
    }
  }

  for (const p of persons) {
    if (!p || p.is_trashed) continue;
    if (p.status && p.status !== "active") continue;
    const candidates = [p.ct_whatsapp_phone, p.ct_mobile_phone, p.ct_landline_phone];
    for (const raw of candidates) {
      for (const alias of buildPhoneLookupAliases(raw, true)) {
        if (!personByAlias.has(alias)) {
          personByAlias.set(alias, p);
        }
      }
    }
  }

  return {
    conversaContacts,
    persons,
    contactByAlias,
    personByAlias,
  };
}

export const EMPTY_CHAT_CONTACT_DIRECTORY: ChatContactDirectory = {
  conversaContacts: [],
  persons: [],
  contactByAlias: new Map(),
  personByAlias: new Map(),
};

function hasReadableContactName(raw: string | null | undefined): boolean {
  const clean = (raw || "").trim();
  if (!clean || clean === "~" || clean === "-" || clean === "Contato") {
    return false;
  }
  const stripped = clean.replace(/@(s\.whatsapp\.net|lid|c\.us)$/i, "");
  return /[a-zA-ZÀ-ÿ]/.test(stripped);
}

export function resolveContactInDirectory(
  detected: DetectedMessageContact,
  directory: ChatContactDirectory
): ResolvedMessageContact {
  const aliases = buildPhoneLookupAliases(detected.phoneKey, true);
  let matchedContact: ConversaContactItem | null = null;
  let matchedPerson: PessoasPerson | null = null;

  for (const alias of aliases) {
    if (!matchedContact) {
      matchedContact = directory.contactByAlias.get(alias) || null;
    }
    if (!matchedPerson) {
      matchedPerson = directory.personByAlias.get(alias) || null;
    }
  }

  if (!matchedPerson && matchedContact?.person_id) {
    matchedPerson =
      directory.persons.find(
        (p) => p.id === matchedContact?.person_id && !p.is_trashed
      ) || null;
  }

  const existsInBase = Boolean(matchedContact || matchedPerson);
  const contactName = (matchedContact?.name || "").trim();
  const readableContactName = hasReadableContactName(contactName) ? contactName : "";
  const personProfile = (matchedPerson?.profile_name || "").trim();
  const personCivil = (matchedPerson?.name || matchedContact?.person_name || "").trim();

  let displayName = detected.extractedName;
  if (existsInBase) {
    displayName =
      readableContactName ||
      personProfile ||
      personCivil ||
      detected.extractedName ||
      contactName ||
      detected.formattedPhone;
  } else {
    displayName = detected.extractedName || "Contato não cadastrado";
  }

  const secondaryPersonName =
    existsInBase &&
    personCivil &&
    personCivil.toLowerCase() !== displayName.trim().toLowerCase()
      ? personCivil
      : null;

  const avatarTarget =
    matchedContact?.phone ||
    matchedContact?.wa_identity ||
    matchedPerson?.ct_whatsapp_phone ||
    matchedPerson?.ct_mobile_phone ||
    detected.phoneKey;

  return {
    detected,
    existsInBase,
    conversaContact: matchedContact,
    person: matchedPerson,
    displayName,
    secondaryPersonName,
    avatarUrl: matchedContact?.avatar_url || null,
    avatarTarget,
    seed: matchedContact?.wa_identity || matchedContact?.id || matchedPerson?.id || detected.phoneKey,
  };
}

/**
 * Carrega Contatos do Conversa + Pessoas sob demanda apenas quando alguma mensagem
 * visível contém Carimbo ou número de telefone, mantendo o polling de 5s leve.
 */
export function useChatContactDirectory(
  workspaceId: string | undefined,
  enabled: boolean
) {
  const [conversaContacts, setConversaContacts] = useState<ConversaContactItem[]>([]);
  const [persons, setPersons] = useState<PessoasPerson[]>([]);
  const [loading, setLoading] = useState(false);
  const loadedWorkspaceRef = useRef<string | null>(null);

  const loadDirectory = useCallback(
    async (signal?: AbortSignal) => {
      if (!workspaceId) return;
      setLoading(true);
      try {
        const [contactsRes, personsRes] = await Promise.all([
          AXIOS_INSTANCE.get<ConversaContactItem[]>(
            `/api/v1/workspaces/${workspaceId}/conversa/contacts`,
            { signal }
          )
            .then((r) => (Array.isArray(r.data) ? r.data : []))
            .catch(() => [] as ConversaContactItem[]),
          AXIOS_INSTANCE.get<PessoasPerson[]>(
            `/api/v1/workspaces/${workspaceId}/pessoas/list`,
            { signal }
          )
            .then((r) => (Array.isArray(r.data) ? r.data : []))
            .catch(() => [] as PessoasPerson[]),
        ]);
        if (signal?.aborted) return;
        setConversaContacts(contactsRes);
        setPersons(personsRes);
        loadedWorkspaceRef.current = workspaceId;
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [workspaceId]
  );

  useEffect(() => {
    if (loadedWorkspaceRef.current !== (workspaceId || null)) {
      loadedWorkspaceRef.current = null;
      setConversaContacts([]);
      setPersons([]);
    }
  }, [workspaceId]);

  useEffect(() => {
    if (!workspaceId || !enabled) return;
    if (loadedWorkspaceRef.current === workspaceId) return;
    const controller = new AbortController();
    void loadDirectory(controller.signal);
    return () => controller.abort();
  }, [workspaceId, enabled, loadDirectory]);

  const upsertSavedContact = useCallback((saved: ConversaContactItem) => {
    setConversaContacts((prev) => {
      const idx = prev.findIndex((item) => item.id === saved.id);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = saved;
        return next;
      }
      return [saved, ...prev];
    });
  }, []);

  const refreshDirectory = useCallback(async () => {
    await loadDirectory();
  }, [loadDirectory]);

  const directory = useMemo(
    () => buildChatContactDirectory(conversaContacts, persons),
    [conversaContacts, persons]
  );

  return {
    directory,
    loading,
    upsertSavedContact,
    refreshDirectory,
  };
}

interface UnregisteredContactGrayAvatarProps {
  workspaceId?: string;
  name?: string;
  avatarTarget?: string;
}

const UnregisteredContactGrayAvatar: React.FC<UnregisteredContactGrayAvatarProps> = ({
  workspaceId,
  name,
  avatarTarget,
}) => {
  const [imgLoaded, setImgLoaded] = useState(false);
  const [imgFailed, setImgFailed] = useState(false);

  const digits = (avatarTarget || "").replace(/\D+/g, "");
  const cleanTarget =
    workspaceId && avatarTarget && !(digits && isDemoPhoneDigits(digits))
      ? avatarTarget
      : null;
  const imgSrc = cleanTarget
    ? `/api/v1/whatsapp/avatars/${workspaceId}?target=${encodeURIComponent(cleanTarget)}`
    : null;

  useEffect(() => {
    setImgLoaded(false);
    setImgFailed(false);
  }, [imgSrc]);

  if (name && name.trim()) {
    return (
      <ContactAvatar
        workspaceId={workspaceId}
        name={name}
        seed={avatarTarget || name}
        avatarTarget={avatarTarget}
        size="md"
        shape="circle"
        className="grayscale bg-zinc-200 text-zinc-600 border-zinc-300 dark:bg-zinc-700 dark:text-zinc-300 dark:border-zinc-600"
      />
    );
  }

  return (
    <div
      className="relative h-9 w-9 shrink-0 rounded-full border border-zinc-300 bg-zinc-200 text-zinc-500 dark:border-zinc-600 dark:bg-zinc-700 dark:text-zinc-300 flex items-center justify-center overflow-hidden grayscale select-none"
      aria-hidden="true"
    >
      <IconUser size={17} stroke={1.8} />
      {imgSrc && !imgFailed && (
        <img
          src={imgSrc}
          alt="Contato não cadastrado"
          loading="lazy"
          decoding="async"
          className={cn(
            "absolute inset-0 h-full w-full object-cover rounded-full grayscale transition-opacity duration-150",
            imgLoaded ? "opacity-100" : "opacity-0"
          )}
          onLoad={(e) => {
            if (e.currentTarget.naturalWidth > 0) {
              setImgLoaded(true);
            } else {
              setImgFailed(true);
            }
          }}
          onError={() => setImgFailed(true)}
        />
      )}
    </div>
  );
};

export interface ChatContactCardProps {
  workspaceId?: string;
  resolved: ResolvedMessageContact;
  isOutbound?: boolean;
  onOpenConversation?: (resolved: ResolvedMessageContact) => void;
  onInsertContact?: (contact: DetectedMessageContact) => void;
}

export const ChatContactCard: React.FC<ChatContactCardProps> = ({
  workspaceId,
  resolved,
  isOutbound = false,
  onOpenConversation,
  onInsertContact,
}) => {
  const { detected, existsInBase, displayName, secondaryPersonName } = resolved;

  const handleClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (existsInBase) {
      onOpenConversation?.(resolved);
    } else {
      onInsertContact?.(detected);
    }
  };

  return (
    <button
      type="button"
      onClick={handleClick}
      data-testid={`chat-contact-card-${detected.phoneKey}`}
      data-contact-status={existsInBase ? "registered" : "unregistered"}
      title={
        existsInBase
          ? `Abrir conversa 1:1 com ${displayName}`
          : "Contato não cadastrado — clique para inserir no sistema"
      }
      className={cn(
        "w-full min-w-[220px] max-w-xs text-left rounded-xl border px-3 py-2.5 flex items-center justify-between gap-2.5 transition-colors cursor-pointer",
        existsInBase
          ? isOutbound
            ? "bg-card/95 dark:bg-card/85 text-foreground border-primary/20 hover:bg-card shadow-2xs"
            : "bg-muted/40 text-foreground border-border hover:bg-muted/70 shadow-2xs"
          : isOutbound
            ? "bg-zinc-100/95 dark:bg-zinc-800/90 text-zinc-700 dark:text-zinc-200 border-zinc-300/90 dark:border-zinc-600 hover:bg-zinc-200/90 dark:hover:bg-zinc-800"
            : "bg-zinc-100 dark:bg-zinc-800/70 text-zinc-600 dark:text-zinc-300 border-zinc-300/80 dark:border-zinc-700 hover:bg-zinc-200/70 dark:hover:bg-zinc-800"
      )}
    >
      <div className="flex items-center gap-2.5 min-w-0 flex-1">
        <div className="relative shrink-0">
          {existsInBase ? (
            <ContactAvatar
              workspaceId={workspaceId}
              name={displayName}
              seed={resolved.seed}
              avatarTarget={resolved.avatarTarget}
              avatarUrl={resolved.avatarUrl}
              size="md"
              shape="circle"
            />
          ) : (
            <UnregisteredContactGrayAvatar
              workspaceId={workspaceId}
              name={detected.extractedName}
              avatarTarget={resolved.avatarTarget}
            />
          )}

          <div
            data-testid={`chat-contact-card-badge-${detected.phoneKey}`}
            className={cn(
              "absolute -bottom-0.5 -right-0.5 h-4 w-4 rounded-full border flex items-center justify-center shadow-2xs",
              existsInBase
                ? "bg-emerald-600 border-card text-white"
                : "bg-zinc-400 dark:bg-zinc-600 border-zinc-100 dark:border-zinc-800 text-white"
            )}
          >
            <IconAddressBook size={10} stroke={2} />
          </div>
        </div>

        <div className="min-w-0 flex-1">
          <div
            className={cn(
              "text-xs font-semibold truncate leading-tight",
              existsInBase
                ? "text-foreground"
                : "text-zinc-700 dark:text-zinc-200"
            )}
          >
            {displayName}
          </div>
          {secondaryPersonName ? (
            <div className="text-[10px] text-muted-foreground truncate leading-tight">
              {secondaryPersonName}
            </div>
          ) : null}
          <div
            className={cn(
              "text-[11px] font-mono truncate mt-0.5",
              existsInBase
                ? "text-muted-foreground"
                : "text-zinc-500 dark:text-zinc-400"
            )}
          >
            {detected.formattedPhone}
          </div>
          {!existsInBase && (
            <div className="text-[10px] text-zinc-500 dark:text-zinc-400 truncate">
              Não cadastrado · Inserir contato
            </div>
          )}
        </div>
      </div>

      <span
        className={cn(
          "h-7 w-7 rounded-full flex items-center justify-center shrink-0 border",
          existsInBase
            ? "bg-primary/10 border-primary/20 text-primary"
            : "bg-zinc-200/80 dark:bg-zinc-700/80 border-zinc-300 dark:border-zinc-600 text-zinc-500 dark:text-zinc-300"
        )}
      >
        {existsInBase ? <IconMessageCircle size={14} /> : <IconUserPlus size={14} />}
      </span>
    </button>
  );
};

export interface OpenThreadForContactParams {
  workspaceId: string;
  resolved: ResolvedMessageContact;
  defaultChannel?: string;
  upsertSavedContact?: (saved: ConversaContactItem) => void;
  onNavigateThread: (threadId: string) => void;
}

export async function openOrCreateThreadForResolvedContact({
  workspaceId,
  resolved,
  defaultChannel = "whatsapp",
  upsertSavedContact,
  onNavigateThread,
}: OpenThreadForContactParams): Promise<void> {
  if (!workspaceId) return;
  let targetContact = resolved.conversaContact;

  if (!targetContact && resolved.person) {
    const waDigits = toCanonicalWaDigits(
      resolved.person.ct_whatsapp_phone ||
        resolved.person.ct_mobile_phone ||
        resolved.person.ct_landline_phone ||
        resolved.detected.phoneKey
    );
    const chosenName =
      (resolved.person.profile_name || resolved.person.name || resolved.detected.formattedPhone).trim();

    try {
      const createdRes = await AXIOS_INSTANCE.post<ConversaContactItem>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts`,
        {
          channel: defaultChannel,
          wa_identity: waDigits,
          phone: waDigits,
          name: chosenName,
          name_source: "manual",
          source: "organico",
        }
      );
      targetContact = createdRes.data;
    } catch {
      const lookupRes = await AXIOS_INSTANCE.get<ConversaContactItem[]>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts?q=${encodeURIComponent(waDigits)}`
      );
      const aliases = new Set(buildPhoneLookupAliases(waDigits, true));
      targetContact =
        (Array.isArray(lookupRes.data) ? lookupRes.data : []).find((c) =>
          buildPhoneLookupAliases(c.phone || c.wa_identity, true).some((a) => aliases.has(a))
        ) || null;
    }

    if (targetContact && !targetContact.person_id) {
      const linkedRes = await AXIOS_INSTANCE.patch<ConversaContactItem>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts/${targetContact.id}`,
        {
          name: chosenName,
          phone: waDigits,
          person_id: resolved.person.id,
        }
      );
      targetContact = linkedRes.data;
    }
    if (targetContact) {
      upsertSavedContact?.(targetContact);
    }
  }

  if (!targetContact) return;

  const threadRes = await AXIOS_INSTANCE.post<{ id: string; code?: string }>(
    `/api/v1/workspaces/${workspaceId}/conversa/threads`,
    {
      contact_id: targetContact.id,
      channel: targetContact.channel || defaultChannel,
    }
  );
  if (threadRes.data?.id) {
    onNavigateThread(threadRes.data.code || threadRes.data.id);
  }
}
