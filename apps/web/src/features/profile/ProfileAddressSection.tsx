import React, { useCallback, useEffect, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconExternalLink,
  IconMapPin,
  IconSearch,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { useRouter } from "@/core/router";
import { normalizeUppercaseText } from "@/lib/text";
import { useOptionalWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  type MyPersonAddress,
  getMyAddress,
  lookupCep,
  updateMyAddress,
} from "./profileApi";

interface AddressFormState {
  addr_postcode: string;
  addr_street: string;
  addr_number: string;
  addr_complement: string;
  addr_neighborhood: string;
  addr_city: string;
  addr_state: string;
  addr_ibge_code: string;
}

const EMPTY_ADDRESS_FORM: AddressFormState = {
  addr_postcode: "",
  addr_street: "",
  addr_number: "",
  addr_complement: "",
  addr_neighborhood: "",
  addr_city: "",
  addr_state: "",
  addr_ibge_code: "",
};

function onlyDigits(raw: string): string {
  return raw.replace(/\D+/g, "");
}

function toFormState(data: MyPersonAddress): AddressFormState {
  return {
    addr_postcode: data.addr_postcode || "",
    addr_street: data.addr_street || "",
    addr_number: data.addr_number || "",
    addr_complement: data.addr_complement || "",
    addr_neighborhood: data.addr_neighborhood || "",
    addr_city: data.addr_city || "",
    addr_state: data.addr_state || "",
    addr_ibge_code: data.addr_ibge_code || "",
  };
}

export const ProfileAddressSection: React.FC = () => {
  const { navigate } = useRouter();
  const wsContext = useOptionalWorkspaces();
  const activeWorkspace = wsContext?.activeWorkspace ?? null;

  const [addressData, setAddressData] = useState<MyPersonAddress | null>(null);
  const [form, setForm] = useState<AddressFormState>(EMPTY_ADDRESS_FORM);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [enrichingCep, setEnrichingCep] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  const loadAddress = useCallback(async (workspaceId: string) => {
    setLoading(true);
    setFeedback(null);
    try {
      const data = await getMyAddress(workspaceId);
      setAddressData(data);
      setForm(toFormState(data));
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string; message?: string } } })?.response?.data
          ?.detail ||
        (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
        "Não foi possível carregar o seu endereço vinculado em Pessoas.";
      setFeedback({ type: "error", text: msg });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!activeWorkspace?.id) {
      setAddressData(null);
      setForm(EMPTY_ADDRESS_FORM);
      return;
    }
    void loadAddress(activeWorkspace.id);
  }, [activeWorkspace?.id, loadAddress]);

  const handleEnrichCep = async (overrideCep?: string) => {
    const digits = onlyDigits(overrideCep ?? form.addr_postcode);
    if (digits.length !== 8) return;
    setEnrichingCep(true);
    try {
      const d = await lookupCep(digits);
      setForm((prev) => ({
        ...prev,
        addr_postcode: `${digits.slice(0, 5)}-${digits.slice(5, 8)}`,
        addr_street: normalizeUppercaseText(d.street) || prev.addr_street,
        addr_neighborhood: normalizeUppercaseText(d.neighborhood) || prev.addr_neighborhood,
        addr_city: normalizeUppercaseText(d.city) || prev.addr_city,
        addr_state: normalizeUppercaseText(d.state || prev.addr_state).slice(0, 2),
      }));
    } catch {
      // Silencioso no blur se CEP não encontrado
    } finally {
      setEnrichingCep(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id) return;
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await updateMyAddress(activeWorkspace.id, {
        addr_postcode: form.addr_postcode.trim() || null,
        addr_street: normalizeUppercaseText(form.addr_street) || null,
        addr_number: normalizeUppercaseText(form.addr_number) || null,
        addr_complement: normalizeUppercaseText(form.addr_complement) || null,
        addr_neighborhood: normalizeUppercaseText(form.addr_neighborhood) || null,
        addr_city: normalizeUppercaseText(form.addr_city) || null,
        addr_state: normalizeUppercaseText(form.addr_state).slice(0, 2) || null,
        addr_ibge_code: form.addr_ibge_code.trim() || null,
      });
      setAddressData(updated);
      setForm(toFormState(updated));
      setFeedback({ type: "success", text: "Endereço atualizado com sucesso!" });
      window.setTimeout(() => setFeedback(null), 3500);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string; message?: string } } })?.response?.data
          ?.detail ||
        (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
        "Não foi possível salvar o endereço.";
      setFeedback({ type: "error", text: msg });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card className="border-border">
        <CardHeader>
          <CardTitle className="text-base font-bold flex items-center gap-2">
            <IconMapPin size={18} className="text-primary" />
            <span>Endereço Cadastral em Pessoas</span>
          </CardTitle>
          <CardDescription className="text-xs">
            As alterações ficam salvas exclusivamente na Pessoa vinculada ao seu usuário neste workspace.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="space-y-4">
            {addressData && (
              <div
                data-testid="profile-address-person-banner"
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-lg border border-border bg-muted/25 px-3.5 py-2.5 text-xs"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="font-semibold text-foreground truncate">
                    #{addressData.person_code} — {addressData.person_name}
                  </div>
                  <div className="text-[11px] text-muted-foreground truncate">
                    Workspace ativo: {activeWorkspace?.name || "Workspace atual"}
                  </div>
                </div>
                {addressData.can_open_in_pessoas && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => navigate("/pessoas/todas")}
                    className="h-8 text-xs gap-1.5 shrink-0"
                  >
                    <span>Abrir em Pessoas</span>
                    <IconExternalLink size={13} />
                  </Button>
                )}
              </div>
            )}

            {feedback && (
              <div
                className={
                  feedback.type === "success"
                    ? "rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2"
                    : "rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive flex items-center gap-2"
                }
              >
                {feedback.type === "success" ? (
                  <IconCheck size={15} className="shrink-0" />
                ) : (
                  <IconAlertTriangle size={15} className="shrink-0" />
                )}
                <span>{feedback.text}</span>
              </div>
            )}

            {!activeWorkspace ? (
              <div className="rounded-md border border-dashed border-border p-4 text-xs text-muted-foreground">
                Selecione um workspace ativo para visualizar e editar seu endereço em Pessoas.
              </div>
            ) : loading && !addressData ? (
              <div className="py-6 text-xs text-muted-foreground">
                Carregando endereço vinculado...
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
                  <p className="text-[11px] text-muted-foreground">
                    Informe o CEP e clique fora ou em Buscar CEP para preencher via BrasilAPI.
                  </p>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => void handleEnrichCep()}
                    disabled={enrichingCep}
                    className="h-8 text-xs gap-1.5"
                  >
                    <IconSearch size={14} />
                    <span>{enrichingCep ? "Buscando CEP..." : "Buscar CEP"}</span>
                  </Button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                  <div className="md:col-span-3">
                    <label
                      htmlFor="profile-addr-postcode"
                      className="block font-normal text-muted-foreground text-xs mb-1"
                    >
                      CEP
                    </label>
                    <ClearableInput
                      id="profile-addr-postcode"
                      value={form.addr_postcode}
                      onChange={(e) => setForm((p) => ({ ...p, addr_postcode: e.target.value }))}
                      onClear={() => setForm((p) => ({ ...p, addr_postcode: "" }))}
                      onBlur={() => void handleEnrichCep()}
                      placeholder="00000-000"
                    />
                  </div>

                  <div className="md:col-span-6">
                    <label
                      htmlFor="profile-addr-street"
                      className="block font-normal text-muted-foreground text-xs mb-1"
                    >
                      Logradouro
                    </label>
                    <ClearableInput
                      id="profile-addr-street"
                      uppercase
                      value={form.addr_street}
                      onChange={(e) => setForm((p) => ({ ...p, addr_street: e.target.value }))}
                      onClear={() => setForm((p) => ({ ...p, addr_street: "" }))}
                      placeholder="Rua, Avenida, Alameda..."
                    />
                  </div>

                  <div className="md:col-span-3">
                    <label
                      htmlFor="profile-addr-number"
                      className="block font-normal text-muted-foreground text-xs mb-1"
                    >
                      Número
                    </label>
                    <ClearableInput
                      id="profile-addr-number"
                      uppercase
                      value={form.addr_number}
                      onChange={(e) => setForm((p) => ({ ...p, addr_number: e.target.value }))}
                      onClear={() => setForm((p) => ({ ...p, addr_number: "" }))}
                      placeholder="Ex: 120, S/N"
                    />
                  </div>

                  <div className="md:col-span-4">
                    <label
                      htmlFor="profile-addr-complement"
                      className="block font-normal text-muted-foreground text-xs mb-1"
                    >
                      Complemento
                    </label>
                    <ClearableInput
                      id="profile-addr-complement"
                      uppercase
                      value={form.addr_complement}
                      onChange={(e) =>
                        setForm((p) => ({ ...p, addr_complement: e.target.value }))
                      }
                      onClear={() => setForm((p) => ({ ...p, addr_complement: "" }))}
                      placeholder="Sala, Bloco, Apto..."
                    />
                  </div>

                  <div className="md:col-span-4">
                    <label
                      htmlFor="profile-addr-neighborhood"
                      className="block font-normal text-muted-foreground text-xs mb-1"
                    >
                      Bairro
                    </label>
                    <ClearableInput
                      id="profile-addr-neighborhood"
                      uppercase
                      value={form.addr_neighborhood}
                      onChange={(e) =>
                        setForm((p) => ({ ...p, addr_neighborhood: e.target.value }))
                      }
                      onClear={() => setForm((p) => ({ ...p, addr_neighborhood: "" }))}
                      placeholder="Bairro"
                    />
                  </div>

                  <div className="md:col-span-3">
                    <label
                      htmlFor="profile-addr-city"
                      className="block font-normal text-muted-foreground text-xs mb-1"
                    >
                      Cidade
                    </label>
                    <ClearableInput
                      id="profile-addr-city"
                      uppercase
                      value={form.addr_city}
                      onChange={(e) => setForm((p) => ({ ...p, addr_city: e.target.value }))}
                      onClear={() => setForm((p) => ({ ...p, addr_city: "" }))}
                      placeholder="Município"
                    />
                  </div>

                  <div className="md:col-span-1">
                    <label
                      htmlFor="profile-addr-state"
                      className="block font-normal text-muted-foreground text-xs mb-1"
                    >
                      UF
                    </label>
                    <ClearableInput
                      id="profile-addr-state"
                      uppercase
                      value={form.addr_state}
                      onChange={(e) =>
                        setForm((p) => ({
                          ...p,
                          addr_state: e.target.value.toUpperCase().slice(0, 2),
                        }))
                      }
                      onClear={() => setForm((p) => ({ ...p, addr_state: "" }))}
                      placeholder="UF"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-end pt-2">
                  <Button type="submit" disabled={saving || loading} className="gap-1.5">
                    <IconCheck size={16} />
                    <span>{saving ? "Salvando..." : "Salvar"}</span>
                  </Button>
                </div>
              </>
            )}
          </form>
        </CardContent>
      </Card>
  );
};
