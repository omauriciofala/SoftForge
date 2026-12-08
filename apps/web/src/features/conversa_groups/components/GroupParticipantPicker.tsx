import React, { useEffect, useMemo, useRef, useState } from "react";
import { IconLoader2, IconSearch, IconX } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import {
  ContactPersonLinkIcon,
  getContactPersonAvatarRingClass,
} from "@/features/conversa_inbox/components/ContactPersonLinkIndicator";
import { type ConversaContactItem } from "@/features/conversa_contacts/components/ConversaContactEditModal";
import { type PessoasPerson } from "@/features/pessoas_todas/pessoasApi";
import { cn } from "@/lib/utils";

export interface VerifiedGroupParticipant {
  key: string;
  name: string;
  phone: string;
  jid: string;
  source: "contact" | "person";
}

interface CandidateDirectoryEntry {
  key: string;
  name: string;
  phone: string;
  displayPhone: string;
  subtitle: string;
  source: "contact" | "person";
  seed: string;
  personId?: string | null;
  personName?: string | null;
  organizationPersonId?: string | null;
  organizationPersonName?: string | null;
}

interface WhatsAppCheckApiResponse {
  instance_name: string;
  results: Array<{
    input: string;
    phone: string;
    is_registered: boolean;
    jid?: string | null;
  }>;
}

export interface GroupParticipantPickerProps {
  workspaceId: string;
  instanceName?: string;
  selected: VerifiedGroupParticipant[];
  onChange: (next: VerifiedGroupParticipant[]) => void;
  excludePhones?: string[];
  compact?: boolean;
  disabled?: boolean;
  onCheckingChange?: (checking: boolean) => void;
  searchPlaceholder?: string;
}

export function normalizeBrWhatsAppDigits(raw: string | null | undefined): string {
  const trimmed = (raw || "").trim();
  const digits = trimmed.replace(/\D+/g, "");
  if (digits.length < 8 || digits.length > 15) return "";
  if (!trimmed.startsWith("+") && (digits.length === 10 || digits.length === 11)) {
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

function phonesEquivalent(aDigits: string, bDigits: string): boolean {
  if (!aDigits || !bDigits) return false;
  if (aDigits === bDigits) return true;
  if (aDigits.length >= 10 && bDigits.length >= 10) {
    return aDigits.slice(0, 4) === bDigits.slice(0, 4) && aDigits.slice(-8) === bDigits.slice(-8);
  }
  return false;
}

function extractApiErrorMessage(err: unknown, fallback: string): string {
  const respData = (
    err as { response?: { data?: { message?: unknown; error?: { message?: unknown } } } }
  )?.response?.data;
  const apiMsg = respData?.message ?? respData?.error?.message;
  if (typeof apiMsg === "string" && apiMsg.trim()) {
    return apiMsg.trim();
  }
  return fallback;
}

export const GroupParticipantPicker: React.FC<GroupParticipantPickerProps> = ({
  workspaceId,
  instanceName,
  selected,
  onChange,
  excludePhones = [],
  compact = false,
  disabled = false,
  onCheckingChange,
  searchPlaceholder = "Buscar contato ou pessoa cadastrado...",
}) => {
  const [contacts, setContacts] = useState<ConversaContactItem[]>([]);
  const [pessoas, setPessoas] = useState<PessoasPerson[]>([]);
  const [loadingDirectory, setLoadingDirectory] = useState(false);
  const [search, setSearch] = useState("");
  const [checkingKey, setCheckingKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [invalidMap, setInvalidMap] = useState<Record<string, boolean>>({});

  // Cache em sessão por (instância + telefone normalizado) para evitar chamadas repetidas ao IsOnWhatsApp
  const sessionCheckCacheRef = useRef<Map<string, { isRegistered: boolean; jid?: string }>>(
    new Map()
  );

  useEffect(() => {
    setErrorMsg(null);
  }, [instanceName]);

  useEffect(() => {
    if (!workspaceId) return;
    const controller = new AbortController();
    setLoadingDirectory(true);

    Promise.all([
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
    ])
      .then(([contactsData, pessoasData]) => {
        if (controller.signal.aborted) return;
        setContacts(contactsData);
        setPessoas(pessoasData);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingDirectory(false);
        }
      });

    return () => controller.abort();
  }, [workspaceId]);

  const normalizedExcludedPhones = useMemo(
    () =>
      excludePhones
        .map((p) => normalizeBrWhatsAppDigits(p))
        .filter((p): p is string => Boolean(p)),
    [excludePhones]
  );

  const selectedPhoneKeys = useMemo(
    () => new Set(selected.map((s) => s.phone)),
    [selected]
  );

  const candidates = useMemo<CandidateDirectoryEntry[]>(() => {
    const items: CandidateDirectoryEntry[] = [];
    const seenPhones = new Set<string>();
    const seenPersonIds = new Set<string>();

    const isExcluded = (phoneNorm: string) =>
      normalizedExcludedPhones.some((ex) => phonesEquivalent(phoneNorm, ex));

    for (const c of contacts) {
      if (!c) continue;
      if (c.person_id && seenPersonIds.has(c.person_id)) continue;
      const rawPhone = c.phone || extractUsablePhone(c.wa_identity);
      const normPhone = normalizeBrWhatsAppDigits(rawPhone);
      if (!normPhone || seenPhones.has(normPhone) || isExcluded(normPhone)) continue;

      seenPhones.add(normPhone);
      if (c.person_id) seenPersonIds.add(c.person_id);
      const displayName = (c.person_name || c.name || rawPhone).trim();
      items.push({
        key: `contact:${c.id}`,
        name: displayName,
        phone: normPhone,
        displayPhone: rawPhone || normPhone,
        subtitle: `Contato · ${rawPhone || normPhone}`,
        source: "contact",
        seed: c.wa_identity || c.id,
        personId: c.person_id ?? null,
        personName: c.person_name ?? null,
        organizationPersonId: c.organization_person_id ?? null,
        organizationPersonName: c.organization_person_name ?? null,
      });
    }

    for (const p of pessoas) {
      if (!p || p.is_trashed || p.status !== "active") continue;
      if (seenPersonIds.has(p.id)) continue;
      const rawPhone = p.ct_whatsapp_phone || p.ct_mobile_phone || p.ct_landline_phone || "";
      const normPhone = normalizeBrWhatsAppDigits(rawPhone);
      if (!normPhone || seenPhones.has(normPhone) || isExcluded(normPhone)) continue;

      seenPhones.add(normPhone);
      seenPersonIds.add(p.id);
      const displayName = (p.name || p.profile_name || rawPhone).trim();
      items.push({
        key: `person:${p.id}`,
        name: displayName,
        phone: normPhone,
        displayPhone: rawPhone || normPhone,
        subtitle: `Pessoa · ${rawPhone}`,
        source: "person",
        seed: p.id,
        personId: p.id,
        personName: displayName,
      });
    }

    return items.sort((a, b) => a.name.localeCompare(b.name, "pt-BR"));
  }, [contacts, pessoas, normalizedExcludedPhones]);

  const filteredCandidates = useMemo(() => {
    const q = search.trim().toLowerCase();
    const digitsQ = search.replace(/\D+/g, "");
    return candidates.filter((cand) => {
      if (selectedPhoneKeys.has(cand.phone)) return false;
      if (!q) return true;
      return (
        cand.name.toLowerCase().includes(q) ||
        cand.displayPhone.toLowerCase().includes(q) ||
        (digitsQ.length >= 2 && cand.phone.includes(digitsQ))
      );
    });
  }, [candidates, selectedPhoneKeys, search]);

  const instanceCacheScope = (instanceName || "__auto__").trim().toLowerCase();

  const handleSelectCandidate = async (candidate: CandidateDirectoryEntry) => {
    if (disabled || checkingKey) return;
    const cacheKey = `${instanceCacheScope}:${candidate.phone}`;
    const cached = sessionCheckCacheRef.current.get(cacheKey);

    if (cached) {
      if (cached.isRegistered && cached.jid) {
        setErrorMsg(null);
        onChange([
          ...selected,
          {
            key: candidate.key,
            name: candidate.name,
            phone: candidate.phone,
            jid: cached.jid,
            source: candidate.source,
          },
        ]);
      } else {
        setInvalidMap((prev) => ({ ...prev, [cacheKey]: true }));
        setErrorMsg(
          `${candidate.name} não possui WhatsApp ativo e não pode ser adicionado ao grupo.`
        );
      }
      return;
    }

    setCheckingKey(candidate.key);
    onCheckingChange?.(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.post<WhatsAppCheckApiResponse>(
        `/api/v1/workspaces/${workspaceId}/conversa/whatsapp/check-numbers`,
        {
          phones: [candidate.phone],
          instance_name: instanceName?.trim() || undefined,
        }
      );
      const firstResult = res.data?.results?.[0];
      if (firstResult?.is_registered && firstResult.jid) {
        sessionCheckCacheRef.current.set(cacheKey, {
          isRegistered: true,
          jid: firstResult.jid,
        });
        onChange([
          ...selected,
          {
            key: candidate.key,
            name: candidate.name,
            phone: candidate.phone,
            jid: firstResult.jid,
            source: candidate.source,
          },
        ]);
      } else {
        sessionCheckCacheRef.current.set(cacheKey, { isRegistered: false });
        setInvalidMap((prev) => ({ ...prev, [cacheKey]: true }));
        setErrorMsg(
          `${candidate.name} não possui WhatsApp ativo e não pode ser adicionado ao grupo.`
        );
      }
    } catch (err: unknown) {
      setErrorMsg(
        extractApiErrorMessage(
          err,
          "Não foi possível verificar se o contato possui WhatsApp no momento."
        )
      );
    } finally {
      setCheckingKey(null);
      onCheckingChange?.(false);
    }
  };

  const handleRemoveSelected = (keyToRemove: string) => {
    if (disabled) return;
    onChange(selected.filter((item) => item.key !== keyToRemove));
  };

  return (
    <div className="space-y-2" data-testid="group-participant-picker">
      {selected.length > 0 && (
        <div
          className="flex flex-wrap gap-1.5"
          data-testid="group-participant-selected-chips"
        >
          {selected.map((item) => (
            <span
              key={item.key}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-muted/60 px-2 py-1 text-xs font-medium text-foreground max-w-full"
            >
              <span className="truncate max-w-[180px]">{item.name}</span>
              <button
                type="button"
                onClick={() => handleRemoveSelected(item.key)}
                disabled={disabled}
                aria-label={`Remover ${item.name}`}
                className="text-muted-foreground hover:text-foreground shrink-0 disabled:opacity-50"
              >
                <IconX size={12} />
              </button>
            </span>
          ))}
        </div>
      )}

      <ClearableInput
        placeholder={searchPlaceholder}
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        onClear={() => setSearch("")}
        leftIcon={<IconSearch size={13} />}
        className={cn(compact ? "h-8 text-xs" : "h-9 text-xs")}
        disabled={disabled}
      />

      {errorMsg && (
        <div
          role="alert"
          data-testid="group-participant-picker-error"
          className="rounded-md border border-destructive/30 bg-destructive/10 px-2.5 py-1.5 text-[11px] text-destructive"
        >
          {errorMsg}
        </div>
      )}

      <div
        className={cn(
          "rounded-lg border border-border/70 bg-card divide-y divide-border/50 overflow-y-auto",
          compact ? "max-h-40" : "max-h-52"
        )}
      >
        {loadingDirectory ? (
          <div className="px-3 py-4 text-center text-xs text-muted-foreground">
            Carregando contatos cadastrados...
          </div>
        ) : filteredCandidates.length === 0 ? (
          <div className="px-3 py-4 text-center text-xs text-muted-foreground">
            {search.trim()
              ? "Nenhum contato cadastrado encontrado para a busca."
              : "Nenhum contato disponível para inclusão."}
          </div>
        ) : (
          filteredCandidates.map((cand) => {
            const cacheKey = `${instanceCacheScope}:${cand.phone}`;
            const isMarkedInvalid = Boolean(invalidMap[cacheKey]);
            const isCheckingThis = checkingKey === cand.key;
            const isBusy = Boolean(checkingKey) || disabled;

            return (
              <button
                key={cand.key}
                type="button"
                disabled={isBusy || isMarkedInvalid}
                onClick={() => void handleSelectCandidate(cand)}
                data-testid={`group-participant-candidate-${cand.phone}`}
                className={cn(
                  "w-full flex items-center justify-between gap-2 px-2.5 py-2 text-left transition-colors",
                  isMarkedInvalid
                    ? "opacity-55 cursor-not-allowed bg-muted/30"
                    : "hover:bg-muted/60 cursor-pointer disabled:opacity-60"
                )}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <ContactAvatar
                    workspaceId={workspaceId}
                    name={cand.name}
                    seed={cand.seed}
                    avatarTarget={cand.phone}
                    size="sm"
                    className={getContactPersonAvatarRingClass({
                      personId: cand.personId,
                      personName: cand.personName,
                      organizationPersonId: cand.organizationPersonId,
                      organizationPersonName: cand.organizationPersonName,
                    })}
                  />
                  <div className="min-w-0">
                    <div className="flex items-center gap-1 min-w-0">
                      <span className="text-xs font-medium text-foreground truncate">
                        {cand.name}
                      </span>
                      <ContactPersonLinkIcon
                        size={13}
                        personId={cand.personId}
                        personName={cand.personName}
                        organizationPersonId={cand.organizationPersonId}
                        organizationPersonName={cand.organizationPersonName}
                      />
                    </div>
                    <div className="text-[10px] font-mono text-muted-foreground truncate">
                      {cand.subtitle}
                    </div>
                  </div>
                </div>

                {isCheckingThis ? (
                  <IconLoader2
                    size={14}
                    className="animate-spin text-muted-foreground shrink-0"
                    aria-label="Verificando contato"
                  />
                ) : isMarkedInvalid ? (
                  <span className="text-[10px] font-medium text-destructive shrink-0">
                    Sem WhatsApp
                  </span>
                ) : null}
              </button>
            );
          })
        )}
      </div>
    </div>
  );
};
