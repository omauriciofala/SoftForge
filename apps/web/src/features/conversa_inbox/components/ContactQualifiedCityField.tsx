import React, { useEffect, useMemo, useRef, useState } from "react";
import { IconCheck, IconEdit, IconX } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type { ConversaContactItem } from "@/features/conversa_contacts/components/ConversaContactEditModal";

interface IbgeMunicipioItem {
  nome: string;
  codigo_ibge: string;
}

const BR_UFS: ReadonlyArray<{ sigla: string; nome: string }> = [
  { sigla: "AC", nome: "Acre" },
  { sigla: "AL", nome: "Alagoas" },
  { sigla: "AP", nome: "Amapá" },
  { sigla: "AM", nome: "Amazonas" },
  { sigla: "BA", nome: "Bahia" },
  { sigla: "CE", nome: "Ceará" },
  { sigla: "DF", nome: "Distrito Federal" },
  { sigla: "ES", nome: "Espírito Santo" },
  { sigla: "GO", nome: "Goiás" },
  { sigla: "MA", nome: "Maranhão" },
  { sigla: "MT", nome: "Mato Grosso" },
  { sigla: "MS", nome: "Mato Grosso do Sul" },
  { sigla: "MG", nome: "Minas Gerais" },
  { sigla: "PA", nome: "Pará" },
  { sigla: "PB", nome: "Paraíba" },
  { sigla: "PR", nome: "Paraná" },
  { sigla: "PE", nome: "Pernambuco" },
  { sigla: "PI", nome: "Piauí" },
  { sigla: "RJ", nome: "Rio de Janeiro" },
  { sigla: "RN", nome: "Rio Grande do Norte" },
  { sigla: "RS", nome: "Rio Grande do Sul" },
  { sigla: "RO", nome: "Rondônia" },
  { sigla: "RR", nome: "Roraima" },
  { sigla: "SC", nome: "Santa Catarina" },
  { sigla: "SP", nome: "São Paulo" },
  { sigla: "SE", nome: "Sergipe" },
  { sigla: "TO", nome: "Tocantins" },
];

const DDD_TO_UF: Record<string, string> = {
  "11": "SP", "12": "SP", "13": "SP", "14": "SP", "15": "SP", "16": "SP", "17": "SP", "18": "SP", "19": "SP",
  "21": "RJ", "22": "RJ", "24": "RJ", "27": "ES", "28": "ES",
  "31": "MG", "32": "MG", "33": "MG", "34": "MG", "35": "MG", "37": "MG", "38": "MG",
  "41": "PR", "42": "PR", "43": "PR", "44": "PR", "45": "PR", "46": "PR",
  "47": "SC", "48": "SC", "49": "SC",
  "51": "RS", "53": "RS", "54": "RS", "55": "RS",
  "61": "DF", "62": "GO", "63": "TO", "64": "GO", "65": "MT", "66": "MT", "67": "MS", "68": "AC", "69": "RO",
  "71": "BA", "73": "BA", "74": "BA", "75": "BA", "77": "BA", "79": "SE",
  "81": "PE", "82": "AL", "83": "PB", "84": "RN", "85": "CE", "86": "PI", "87": "PE", "88": "CE", "89": "PI",
  "91": "PA", "92": "AM", "93": "PA", "94": "PA", "95": "RR", "96": "AP", "97": "AM", "98": "MA", "99": "MA",
};

const VALID_UF_SET = new Set(BR_UFS.map((item) => item.sigla));
const UF_NAME_MAP = Object.fromEntries(BR_UFS.map((item) => [item.sigla, item.nome]));

const UF_OPTIONS: SearchableOption[] = BR_UFS.map((item) => ({
  value: item.sigla,
  label: `${item.sigla} — ${item.nome}`,
}));

function resolveInitialUf(
  ficha?: Record<string, unknown> | null,
  phone?: string | null
): string {
  const rawUf = String(ficha?.uf || "").trim().toUpperCase().slice(0, 2);
  if (rawUf && VALID_UF_SET.has(rawUf)) return rawUf;

  const rawDdd = String(ficha?.ddd || "").replace(/\D+/g, "").slice(0, 2);
  if (rawDdd && DDD_TO_UF[rawDdd]) return DDD_TO_UF[rawDdd];

  const digits = String(phone || "").replace(/\D+/g, "");
  const local = digits.startsWith("55") && digits.length >= 12 ? digits.slice(2) : digits;
  const ddd = local.slice(0, 2);
  if (ddd && DDD_TO_UF[ddd]) return DDD_TO_UF[ddd];

  return "SP";
}

export interface ContactQualifiedCityFieldProps {
  workspaceId: string;
  contactId: string;
  ficha?: Record<string, unknown> | null;
  phone?: string | null;
  canEdit: boolean;
  onSaved: (updated: ConversaContactItem) => void;
}

export const ContactQualifiedCityField: React.FC<ContactQualifiedCityFieldProps> = ({
  workspaceId,
  contactId,
  ficha,
  phone,
  canEdit,
  onSaved,
}) => {
  const currentCity = String(ficha?.cidade || "").trim();
  const currentUf = String(ficha?.uf || "").trim().toUpperCase().slice(0, 2);

  const [editing, setEditing] = useState(false);
  const [selectedUf, setSelectedUf] = useState<string>(() => resolveInitialUf(ficha, phone));
  const [cityDraft, setCityDraft] = useState<string>(currentCity);
  const [manualMode, setManualMode] = useState(false);
  const [municipiosByUf, setMunicipiosByUf] = useState<Record<string, IbgeMunicipioItem[]>>({});
  const [loadingCities, setLoadingCities] = useState(false);
  const [apiError, setApiError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const loadedUfsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    setEditing(false);
    setManualMode(false);
    setSaveError(null);
    setSelectedUf(resolveInitialUf(ficha, phone));
    setCityDraft(String(ficha?.cidade || "").trim());
  }, [contactId, ficha, phone]);

  useEffect(() => {
    if (!editing || !selectedUf || loadedUfsRef.current.has(selectedUf)) return;
    let cancelled = false;
    setLoadingCities(true);
    setApiError(false);

    AXIOS_INSTANCE.get<IbgeMunicipioItem[]>(
      `/api/v1/brasilapi/ibge/municipios/${encodeURIComponent(selectedUf)}`
    )
      .then((res) => {
        if (cancelled) return;
        const list = Array.isArray(res.data) ? res.data : [];
        loadedUfsRef.current.add(selectedUf);
        setMunicipiosByUf((prev) => ({ ...prev, [selectedUf]: list }));
      })
      .catch(() => {
        if (cancelled) return;
        setApiError(true);
        setManualMode(true);
      })
      .finally(() => {
        if (!cancelled) setLoadingCities(false);
      });

    return () => {
      cancelled = true;
    };
  }, [editing, selectedUf]);

  const cityOptions = useMemo<SearchableOption[]>(() => {
    const items = municipiosByUf[selectedUf] || [];
    const mapped = items.map((m) => ({
      value: m.nome,
      label: m.nome,
      subtitle: selectedUf,
    }));
    const trimmed = cityDraft.trim();
    if (trimmed && !mapped.some((opt) => opt.value.toLowerCase() === trimmed.toLowerCase())) {
      mapped.unshift({
        value: trimmed,
        label: trimmed,
        subtitle: selectedUf,
      });
    }
    return mapped;
  }, [municipiosByUf, selectedUf, cityDraft]);

  const handleOpenEdit = () => {
    if (!canEdit) return;
    setSelectedUf(resolveInitialUf(ficha, phone));
    setCityDraft(currentCity);
    setManualMode(false);
    setSaveError(null);
    setEditing(true);
  };

  const handleSave = async () => {
    if (!canEdit || saving) return;
    setSaving(true);
    setSaveError(null);
    try {
      const nextFicha: Record<string, unknown> = { ...(ficha || {}) };
      const cleanCity = cityDraft.trim();
      if (cleanCity) {
        nextFicha.cidade = cleanCity;
        if (selectedUf) {
          nextFicha.uf = selectedUf;
          if (UF_NAME_MAP[selectedUf]) {
            nextFicha.estado = UF_NAME_MAP[selectedUf];
          }
        }
      } else {
        delete nextFicha.cidade;
      }

      const res = await AXIOS_INSTANCE.patch<ConversaContactItem>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contactId}`,
        { ficha: nextFicha }
      );
      setEditing(false);
      onSaved(res.data);
    } catch (err: any) {
      setSaveError(
        err?.response?.data?.message || "Não foi possível salvar a cidade do contato."
      );
    } finally {
      setSaving(false);
    }
  };

  if (!editing) {
    return (
      <div
        data-testid="ficha-city-row"
        className="flex items-center justify-between px-3 py-2 text-xs gap-2"
      >
        <div className="min-w-0">
          <span className="font-semibold text-foreground">cidade:</span>{" "}
          {currentCity ? (
            <span className="text-muted-foreground break-words">
              {currentUf ? `${currentCity} - ${currentUf}` : currentCity}
            </span>
          ) : (
            <span className="text-muted-foreground/70 italic">Não informada</span>
          )}
        </div>
        {canEdit && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            data-testid="edit-ficha-city-btn"
            aria-label="Editar cidade"
            title="Editar cidade"
            onClick={handleOpenEdit}
            className="h-6 px-2 text-[11px] shrink-0 text-muted-foreground hover:text-foreground"
          >
            <IconEdit size={13} />
          </Button>
        )}
      </div>
    );
  }

  return (
    <div
      data-testid="ficha-city-row"
      className="px-3 py-2.5 text-xs space-y-2 bg-muted/20"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-foreground">cidade (IBGE / UF):</span>
        {!apiError && (
          <button
            type="button"
            onClick={() => setManualMode((prev) => !prev)}
            className="text-[11px] text-primary hover:underline"
          >
            {manualMode ? "Selecionar da lista IBGE" : "Digitar manualmente"}
          </button>
        )}
      </div>

      <div className="space-y-1.5" data-testid="city-uf-select">
        <SearchableSelect
          options={UF_OPTIONS}
          value={selectedUf}
          clearable={false}
          disabled={saving}
          onChange={(nextUf) => {
            if (!nextUf) return;
            setSelectedUf(nextUf);
            setCityDraft("");
          }}
          placeholder="UF..."
          searchPlaceholder="Buscar UF..."
        />
      </div>

      {manualMode || apiError ? (
        <div className="space-y-1">
          <ClearableInput
            aria-label="Cidade do contato"
            value={cityDraft}
            disabled={saving}
            onChange={(e) => setCityDraft(e.target.value)}
            onClear={() => setCityDraft("")}
            placeholder="Digite o nome da cidade..."
          />
          {apiError && (
            <p className="text-[10px] text-muted-foreground">
              BrasilAPI indisponível no momento; informe manualmente.
            </p>
          )}
        </div>
      ) : (
        <div data-testid="city-municipio-select">
          <SearchableSelect
            options={cityOptions}
            value={cityDraft}
            disabled={saving}
            clearable={true}
            onChange={(val) => setCityDraft(val)}
            placeholder={loadingCities ? "Carregando municípios..." : "Selecionar município..."}
            searchPlaceholder="Filtrar município..."
            emptyMessage={
              loadingCities
                ? "Carregando lista do IBGE..."
                : "Nenhum município encontrado nessa UF."
            }
          />
        </div>
      )}

      {saveError && (
        <p role="alert" className="text-[11px] text-destructive">
          {saveError}
        </p>
      )}

      <div className="flex items-center justify-end gap-1.5">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={saving}
          onClick={() => {
            setEditing(false);
            setCityDraft(currentCity);
            setSelectedUf(resolveInitialUf(ficha, phone));
            setSaveError(null);
          }}
          className="h-7 px-2.5 text-[11px] gap-1"
        >
          <IconX size={12} />
          <span>Cancelar</span>
        </Button>
        <Button
          type="button"
          size="sm"
          disabled={saving}
          onClick={() => void handleSave()}
          className="h-7 px-2.5 text-[11px] gap-1"
        >
          <IconCheck size={12} />
          <span>Salvar</span>
        </Button>
      </div>
    </div>
  );
};
