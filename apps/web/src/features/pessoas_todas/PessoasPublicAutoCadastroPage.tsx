import React, { useCallback, useEffect, useState } from "react";
import {
  IconAlertCircle,
  IconBolt,
  IconBuildingSkyscraper,
  IconCheck,
  IconChevronDown,
  IconChevronUp,
  IconId,
  IconLoader2,
  IconSearch,
  IconShieldCheck,
  IconUser,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { updateDocumentFavicon, updateDocumentTitle } from "@/core/router";
import {
  INVITE_ROLE_DEFINITIONS,
  brToIsoDate,
  isValidCnpj,
  isValidCpfCnpj,
  isoToBrDate,
  normalizePersonNameUppercase,
  onlyDigits,
} from "./pessoasApi";

const UF_OPTIONS = [
  { value: "", label: "UF" },
  ...[
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO",
    "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI",
    "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
  ].map((uf) => ({ value: uf, label: uf })),
];

interface PublicInviteInfo {
  token: string;
  workspace_name: string;
  default_role: string;
  roles?: string[];
  invite_mode?: string;
  expires_at: string;
  prefill_name?: string | null;
  prefill_phone?: string | null;
  education_levels: string[];
  marital_statuses: string[];
}

interface PublicRegistrationSuccess {
  status: string;
  person_id: string;
  name: string;
  person_type: string;
  doc_num: string;
}

const ROLE_LABELS: Record<string, string> = Object.fromEntries(
  INVITE_ROLE_DEFINITIONS.map((r) => [r.value, r.label])
);

export const PessoasPublicAutoCadastroPage: React.FC<{ token: string }> = ({ token }) => {
  const [loadingInvite, setLoadingInvite] = useState(true);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [inviteInfo, setInviteInfo] = useState<PublicInviteInfo | null>(null);

  // Bloco 1: Identificação
  const [docNum, setDocNum] = useState("");
  const [name, setName] = useState("");
  const [profileName, setProfileName] = useState("");

  // Bloco 2: Contato
  const [ctMainEmail, setCtMainEmail] = useState("");
  const [ctWhatsappPhone, setCtWhatsappPhone] = useState("");
  const [ctMobilePhone, setCtMobilePhone] = useState("");
  const [ctLandlinePhone, setCtLandlinePhone] = useState("");
  const [ctWebsiteUrl, setCtWebsiteUrl] = useState("");

  // Bloco 3: Endereço (opcional)
  const [addrPostcode, setAddrPostcode] = useState("");
  const [addrStreet, setAddrStreet] = useState("");
  const [addrNumber, setAddrNumber] = useState("");
  const [addrComplement, setAddrComplement] = useState("");
  const [addrNeighborhood, setAddrNeighborhood] = useState("");
  const [addrCity, setAddrCity] = useState("");
  const [addrState, setAddrState] = useState("");
  const [addrIbgeCode, setAddrIbgeCode] = useState("");

  // Seção recolhida: Dados adicionais (opcional)
  const [showAdditional, setShowAdditional] = useState(false);
  const [pfRg, setPfRg] = useState("");
  const [pfBirthDateBr, setPfBirthDateBr] = useState("");
  const [pfGender, setPfGender] = useState("");
  const [motherName, setMotherName] = useState("");
  const [fatherName, setFatherName] = useState("");
  const [placeOfBirth, setPlaceOfBirth] = useState("");
  const [educationLevel, setEducationLevel] = useState("");
  const [maritalStatus, setMaritalStatus] = useState("");

  const [pjStateNumber, setPjStateNumber] = useState("");
  const [pjCityNumber, setPjCityNumber] = useState("");
  const [pjFoundationDateBr, setPjFoundationDateBr] = useState("");
  const [pjCnae, setPjCnae] = useState("");

  // Enriquecimento e envio
  const [enrichingCnpj, setEnrichingCnpj] = useState(false);
  const [enrichingCep, setEnrichingCep] = useState(false);
  const [lastEnrichedCnpj, setLastEnrichedCnpj] = useState("");
  const [lastEnrichedCep, setLastEnrichedCep] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [formNotice, setFormNotice] = useState<string | null>(null);
  const [registrationDone, setRegistrationDone] = useState<PublicRegistrationSuccess | null>(null);

  const docDigits = onlyDigits(docNum);
  const detectedType: "PF" | "PJ" | null =
    docDigits.length === 11 ? "PF" : docDigits.length === 14 ? "PJ" : null;
  const docInvalid =
    (docDigits.length === 11 || docDigits.length === 14) && !isValidCpfCnpj(docDigits);

  useEffect(() => {
    updateDocumentFavicon(IconId);
    updateDocumentTitle("Auto-Cadastro de Pessoa");
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function loadInvite() {
      setLoadingInvite(true);
      setInviteError(null);
      try {
        const res = await fetch(
          `/api/v1/pessoas/auto-cadastro/${encodeURIComponent(token)}`,
          {
            method: "GET",
            headers: { Accept: "application/json" },
          }
        );
        if (!res.ok) {
          let detail = "Este link de auto-cadastro é inválido ou expirou.";
          try {
            const data = await res.json();
            if (data?.detail) detail = String(data.detail);
          } catch {
            // ignore
          }
          if (!cancelled) setInviteError(detail);
          return;
        }
        const data: PublicInviteInfo = await res.json();
        if (!cancelled) {
          setInviteInfo(data);
          if (data.prefill_phone) {
            setCtWhatsappPhone((prev) => prev || data.prefill_phone || "");
            setCtMobilePhone((prev) => prev || data.prefill_phone || "");
          }
          if (data.prefill_name) {
            setProfileName(
              (prev) => prev || normalizePersonNameUppercase(data.prefill_name) || ""
            );
          }
          updateDocumentTitle("Auto-Cadastro de Pessoa", data.workspace_name);
        }
      } catch {
        if (!cancelled) {
          setInviteError("Não foi possível validar o link de auto-cadastro no momento.");
        }
      } finally {
        if (!cancelled) setLoadingInvite(false);
      }
    }
    loadInvite();
    return () => {
      cancelled = true;
    };
  }, [token]);

  const handleLookupCnpj = useCallback(
    async (cnpjDigits: string) => {
      if (!isValidCnpj(cnpjDigits)) return;
      setEnrichingCnpj(true);
      setFormError(null);
      try {
        const res = await fetch(
          `/api/v1/pessoas/auto-cadastro/${encodeURIComponent(token)}/cnpj/${cnpjDigits}`,
          { headers: { Accept: "application/json" } }
        );
        if (!res.ok) return;
        const d = await res.json();
        if (d.razao_social) {
          setName((prev) => prev || normalizePersonNameUppercase(d.razao_social));
        }
        if (d.nome_fantasia) {
          setProfileName((prev) => prev || normalizePersonNameUppercase(d.nome_fantasia));
        }
        if (d.data_inicio_atividade) {
          setPjFoundationDateBr((prev) => isoToBrDate(d.data_inicio_atividade) || prev);
        }
        if (d.cnae_fiscal_descricao) {
          setPjCnae(
            normalizePersonNameUppercase(
              d.cnae_fiscal
                ? `${d.cnae_fiscal} - ${d.cnae_fiscal_descricao}`
                : d.cnae_fiscal_descricao
            )
          );
        }
        if (d.email) setCtMainEmail((prev) => prev || String(d.email).trim().toLowerCase());
        if (d.ddd_telefone_1) {
          setCtMobilePhone((prev) => prev || d.ddd_telefone_1);
          setCtWhatsappPhone((prev) => prev || d.ddd_telefone_1);
        }
        if (d.cep) setAddrPostcode((prev) => prev || d.cep);
        if (d.logradouro) setAddrStreet((prev) => prev || normalizePersonNameUppercase(d.logradouro));
        if (d.numero) setAddrNumber((prev) => prev || normalizePersonNameUppercase(d.numero));
        if (d.complemento) setAddrComplement((prev) => prev || normalizePersonNameUppercase(d.complemento));
        if (d.bairro) setAddrNeighborhood((prev) => prev || normalizePersonNameUppercase(d.bairro));
        if (d.municipio) setAddrCity((prev) => prev || normalizePersonNameUppercase(d.municipio));
        if (d.uf) setAddrState((prev) => prev || normalizePersonNameUppercase(d.uf));
        if (d.codigo_municipio_ibge) {
          setAddrIbgeCode((prev) => prev || String(d.codigo_municipio_ibge));
        }
        setFormNotice("Dados do CNPJ preenchidos automaticamente via BrasilAPI.");
      } catch {
        // Silencioso para permitir preenchimento manual
      } finally {
        setEnrichingCnpj(false);
      }
    },
    [token]
  );

  const handleLookupCep = useCallback(
    async (cepDigits: string) => {
      if (cepDigits.length !== 8) return;
      setEnrichingCep(true);
      try {
        const res = await fetch(
          `/api/v1/pessoas/auto-cadastro/${encodeURIComponent(token)}/cep/${cepDigits}`,
          { headers: { Accept: "application/json" } }
        );
        if (!res.ok) return;
        const d = await res.json();
        if (d.street) setAddrStreet(normalizePersonNameUppercase(d.street));
        if (d.neighborhood) setAddrNeighborhood(normalizePersonNameUppercase(d.neighborhood));
        if (d.city) setAddrCity(normalizePersonNameUppercase(d.city));
        if (d.state) setAddrState(normalizePersonNameUppercase(d.state));
      } catch {
        // Silencioso
      } finally {
        setEnrichingCep(false);
      }
    },
    [token]
  );

  useEffect(() => {
    if (docDigits.length === 14 && isValidCnpj(docDigits) && docDigits !== lastEnrichedCnpj) {
      setLastEnrichedCnpj(docDigits);
      void handleLookupCnpj(docDigits);
    }
  }, [docDigits, lastEnrichedCnpj, handleLookupCnpj]);

  useEffect(() => {
    const cepDigits = onlyDigits(addrPostcode);
    if (cepDigits.length === 8 && cepDigits !== lastEnrichedCep) {
      setLastEnrichedCep(cepDigits);
      void handleLookupCep(cepDigits);
    }
  }, [addrPostcode, lastEnrichedCep, handleLookupCep]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setFormNotice(null);

    if (!detectedType || !isValidCpfCnpj(docDigits)) {
      setFormError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido para prosseguir.");
      return;
    }
    if (!name.trim()) {
      setFormError(
        detectedType === "PJ"
          ? "Informe a Razão Social da empresa."
          : "Informe o Nome Completo."
      );
      return;
    }
    const cleanEmail = ctMainEmail.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(cleanEmail)) {
      setFormError("Informe um e-mail principal válido.");
      return;
    }

    setSubmitting(true);
    try {
      const payload = {
        name: normalizePersonNameUppercase(name),
        profile_name: profileName.trim() ? normalizePersonNameUppercase(profileName) : null,
        doc_num: docDigits,
        person_type: detectedType,
        ct_main_email: cleanEmail.toLowerCase(),
        ct_whatsapp_phone: onlyDigits(ctWhatsappPhone || ctMobilePhone) || null,
        ct_mobile_phone: onlyDigits(ctMobilePhone || ctWhatsappPhone) || null,
        ct_landline_phone: onlyDigits(ctLandlinePhone) || null,
        ct_website_url: ctWebsiteUrl.trim() || null,
        pf_rg: normalizePersonNameUppercase(pfRg) || null,
        pf_birth_date: brToIsoDate(pfBirthDateBr),
        pf_gender: pfGender || null,
        mother_name: motherName.trim() ? normalizePersonNameUppercase(motherName) : null,
        father_name: fatherName.trim() ? normalizePersonNameUppercase(fatherName) : null,
        place_of_birth: normalizePersonNameUppercase(placeOfBirth) || null,
        education_level: educationLevel || null,
        marital_status: maritalStatus || null,
        pj_state_number: normalizePersonNameUppercase(pjStateNumber) || null,
        pj_city_number: normalizePersonNameUppercase(pjCityNumber) || null,
        pj_foundation_date: brToIsoDate(pjFoundationDateBr),
        pj_cnae: normalizePersonNameUppercase(pjCnae) || null,
        addr_postcode: onlyDigits(addrPostcode) || null,
        addr_street: normalizePersonNameUppercase(addrStreet) || null,
        addr_number: normalizePersonNameUppercase(addrNumber) || null,
        addr_complement: normalizePersonNameUppercase(addrComplement) || null,
        addr_neighborhood: normalizePersonNameUppercase(addrNeighborhood) || null,
        addr_city: normalizePersonNameUppercase(addrCity) || null,
        addr_state: normalizePersonNameUppercase(addrState) || null,
        addr_ibge_code: addrIbgeCode.trim() || null,
      };

      const res = await fetch(
        `/api/v1/pessoas/auto-cadastro/${encodeURIComponent(token)}`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify(payload),
        }
      );

      if (!res.ok) {
        let detail = "Não foi possível concluir o cadastro. Verifique os dados informados.";
        try {
          const errData = await res.json();
          if (errData?.detail) {
            detail =
              typeof errData.detail === "string"
                ? errData.detail
                : JSON.stringify(errData.detail);
          }
        } catch {
          // ignore
        }
        setFormError(detail);
        return;
      }

      const result: PublicRegistrationSuccess = await res.json();
      setRegistrationDone(result);
    } catch {
      setFormError("Falha de conexão ao enviar o cadastro. Tente novamente.");
    } finally {
      setSubmitting(false);
    }
  };

  const rolesText = (
    inviteInfo?.roles && inviteInfo.roles.length > 0
      ? inviteInfo.roles
      : inviteInfo?.default_role
        ? [inviteInfo.default_role]
        : []
  )
    .map((r) => ROLE_LABELS[r] || r)
    .join(" · ");

  return (
    <div
      data-invite-mode={inviteInfo?.invite_mode || "basic_person"}
      className="min-h-screen bg-background text-foreground py-8 px-4 sm:px-6 flex flex-col items-center"
    >
      <div className="w-full max-w-3xl space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-xs">
              <IconBolt size={20} stroke={2.2} />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-foreground">
                {inviteInfo?.workspace_name || "Auto-Cadastro de Pessoa"}
              </h1>
              <p className="text-xs text-muted-foreground">
                Auto-Cadastro
                {rolesText ? ` • ${rolesText}` : ""}
              </p>
            </div>
          </div>

          {inviteInfo ? (
            <div className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
              <IconShieldCheck size={16} className="text-emerald-600 shrink-0" />
              <span>Uso único · válido até {isoToBrDate(inviteInfo.expires_at)}</span>
            </div>
          ) : null}
        </div>

        {loadingInvite && (
          <Card>
            <CardContent className="py-16 flex flex-col items-center justify-center gap-3 text-center">
              <IconLoader2 size={28} className="animate-spin text-primary" />
              <p className="text-sm font-medium text-muted-foreground">
                Validando link de auto-cadastro...
              </p>
            </CardContent>
          </Card>
        )}

        {!loadingInvite && inviteError && (
          <Card className="border-destructive/40">
            <CardContent className="py-12 px-6 flex flex-col items-center text-center space-y-3">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-destructive/10 text-destructive">
                <IconAlertCircle size={26} />
              </div>
              <h2 className="text-base font-bold text-foreground">
                Link de Auto-Cadastro Indisponível
              </h2>
              <p role="alert" className="text-xs text-muted-foreground max-w-md leading-relaxed">
                {inviteError}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Solicite um novo link temporário ao responsável pelo atendimento.
              </p>
            </CardContent>
          </Card>
        )}

        {!loadingInvite && !inviteError && registrationDone && (
          <Card className="border-emerald-500/40">
            <CardContent className="py-12 px-6 flex flex-col items-center text-center space-y-4">
              <div className="flex h-14 w-14 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-600">
                <IconCheck size={30} stroke={2.4} />
              </div>
              <div className="space-y-1">
                <h2 className="text-lg font-bold text-foreground">
                  Seu cadastro foi realizado com sucesso!
                </h2>
                <p className="text-xs text-muted-foreground max-w-md">
                  Os dados de <strong>{registrationDone.name}</strong> ({registrationDone.person_type}) foram registrados com segurança em{" "}
                  <strong>{inviteInfo?.workspace_name}</strong>.
                </p>
              </div>
              <div className="rounded-lg border border-border bg-muted/30 px-4 py-2.5 text-xs text-muted-foreground">
                Este link de uso único foi encerrado. Você já pode fechar esta janela.
              </div>
            </CardContent>
          </Card>
        )}

        {!loadingInvite && !inviteError && inviteInfo && !registrationDone && (
          <form onSubmit={handleSubmit} className="space-y-4">
            {formError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive"
              >
                <IconAlertCircle size={16} className="shrink-0" />
                <span>{formError}</span>
              </div>
            )}

            {formNotice && (
              <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                <IconCheck size={16} className="shrink-0" />
                <span>{formNotice}</span>
              </div>
            )}

            {/* Bloco 1: Identificação */}
            <Card>
              <CardHeader className="pb-3 border-b border-border/60">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <CardTitle className="text-sm">1. Identificação</CardTitle>
                    <CardDescription className="text-xs">
                      Informe CPF ou CNPJ para identificação automática PF/PJ.
                    </CardDescription>
                  </div>
                  {detectedType && !docInvalid ? (
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary">
                      {detectedType === "PJ" ? (
                        <>
                          <IconBuildingSkyscraper size={15} />
                          <span>Pessoa Jurídica (PJ)</span>
                        </>
                      ) : (
                        <>
                          <IconUser size={15} />
                          <span>Pessoa Física (PF)</span>
                        </>
                      )}
                    </span>
                  ) : null}
                </div>
              </CardHeader>
              <CardContent className="pt-4 space-y-3">
                <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                  <div className="md:col-span-4 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      CPF / CNPJ *
                    </label>
                    <div className="flex items-center gap-1.5">
                      <MaskedInput
                        mask="cpf_cnpj"
                        aria-label="CPF ou CNPJ"
                        value={docNum}
                        onValueChange={(formatted) => setDocNum(formatted)}
                        placeholder="000.000.000-00 ou 00.000.000/0000-00"
                        autoFocus
                      />
                      {detectedType === "PJ" && !docInvalid && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => void handleLookupCnpj(docDigits)}
                          disabled={enrichingCnpj}
                          title="Consultar CNPJ na BrasilAPI"
                          className="h-9 px-2.5 shrink-0"
                        >
                          {enrichingCnpj ? (
                            <IconLoader2 size={15} className="animate-spin" />
                          ) : (
                            <IconSearch size={15} />
                          )}
                        </Button>
                      )}
                    </div>
                    {docInvalid && (
                      <p role="alert" className="text-[11px] text-destructive">
                        CPF ou CNPJ inválido. Verifique os dígitos verificadores.
                      </p>
                    )}
                  </div>

                  <div className="md:col-span-5 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      {detectedType === "PJ" ? "Razão Social *" : "Nome Completo *"}
                    </label>
                    <ClearableInput
                      uppercase
                      aria-label={detectedType === "PJ" ? "Razão Social" : "Nome Completo"}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      onClear={() => setName("")}
                      placeholder={
                        detectedType === "PJ"
                          ? "Razão social da empresa"
                          : "Nome completo"
                      }
                      required
                    />
                  </div>

                  <div className="md:col-span-3 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      {detectedType === "PJ"
                        ? "Nome Fantasia"
                        : "Nome de Perfil / Fantasia"}
                    </label>
                    <ClearableInput
                      uppercase
                      value={profileName}
                      onChange={(e) => setProfileName(e.target.value)}
                      onClear={() => setProfileName("")}
                      placeholder="Como prefere ser chamado"
                    />
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Bloco 2: Contato */}
            <Card>
              <CardHeader className="pb-3 border-b border-border/60">
                <CardTitle className="text-sm">2. Contato</CardTitle>
                <CardDescription className="text-xs">
                  E-mail principal obrigatório e telefone para atendimento.
                </CardDescription>
              </CardHeader>
              <CardContent className="pt-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      E-mail Principal *
                    </label>
                    <ClearableInput
                      type="email"
                      aria-label="E-mail Principal"
                      value={ctMainEmail}
                      onChange={(e) => setCtMainEmail(e.target.value)}
                      onClear={() => setCtMainEmail("")}
                      placeholder="nome@empresa.com.br"
                      required
                    />
                  </div>

                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      WhatsApp / Celular
                    </label>
                    <MaskedInput
                      mask="phone"
                      aria-label="WhatsApp ou Celular"
                      value={ctWhatsappPhone}
                      onValueChange={(v) => setCtWhatsappPhone(v)}
                      placeholder="(00) 00000-0000"
                    />
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Bloco 3: Endereço (opcional) */}
            <Card>
              <CardHeader className="pb-3 border-b border-border/60">
                <CardTitle className="text-sm">3. Endereço (opcional)</CardTitle>
                <CardDescription className="text-xs">
                  Digite o CEP para preenchimento automático.
                </CardDescription>
              </CardHeader>
              <CardContent className="pt-4">
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
                  <div className="sm:col-span-3 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">CEP</label>
                    <div className="flex items-center gap-1.5">
                      <MaskedInput
                        mask="cep"
                        value={addrPostcode}
                        onValueChange={(v) => setAddrPostcode(v)}
                        placeholder="00000-000"
                      />
                      {enrichingCep && <IconLoader2 size={15} className="animate-spin text-primary" />}
                    </div>
                  </div>
                  <div className="sm:col-span-7 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Logradouro</label>
                    <ClearableInput
                      uppercase
                      value={addrStreet}
                      onChange={(e) => setAddrStreet(e.target.value)}
                      onClear={() => setAddrStreet("")}
                      placeholder="Rua, Avenida..."
                    />
                  </div>
                  <div className="sm:col-span-2 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Número</label>
                    <ClearableInput
                      uppercase
                      value={addrNumber}
                      onChange={(e) => setAddrNumber(e.target.value)}
                      onClear={() => setAddrNumber("")}
                      placeholder="Nº"
                    />
                  </div>
                  <div className="sm:col-span-4 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Bairro</label>
                    <ClearableInput
                      uppercase
                      value={addrNeighborhood}
                      onChange={(e) => setAddrNeighborhood(e.target.value)}
                      onClear={() => setAddrNeighborhood("")}
                      placeholder="Bairro"
                    />
                  </div>
                  <div className="sm:col-span-5 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Cidade</label>
                    <ClearableInput
                      uppercase
                      value={addrCity}
                      onChange={(e) => setAddrCity(e.target.value)}
                      onClear={() => setAddrCity("")}
                      placeholder="Cidade"
                    />
                  </div>
                  <div className="sm:col-span-3 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">UF</label>
                    <SearchableSelect
                      value={addrState}
                      onChange={setAddrState}
                      options={UF_OPTIONS}
                      placeholder="UF"
                    />
                  </div>
                  <div className="sm:col-span-12 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Complemento</label>
                    <ClearableInput
                      uppercase
                      value={addrComplement}
                      onChange={(e) => setAddrComplement(e.target.value)}
                      onClear={() => setAddrComplement("")}
                      placeholder="Sala, bloco, apartamento..."
                    />
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Seção recolhida sob demanda: Dados adicionais (opcional) */}
            <Card>
              <div className="px-6 py-3 flex items-center justify-between">
                <button
                  type="button"
                  aria-expanded={showAdditional}
                  onClick={() => setShowAdditional((prev) => !prev)}
                  className="flex w-full items-center justify-between text-left text-xs font-semibold text-foreground"
                >
                  <span>Dados adicionais (opcional)</span>
                  {showAdditional ? <IconChevronUp size={16} /> : <IconChevronDown size={16} />}
                </button>
              </div>
              {showAdditional && (
                <CardContent className="pt-2 border-t border-border/60 space-y-3">
                  {detectedType === "PJ" ? (
                    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Inscrição Estadual
                        </label>
                        <ClearableInput
                          uppercase
                          value={pjStateNumber}
                          onChange={(e) => setPjStateNumber(e.target.value)}
                          onClear={() => setPjStateNumber("")}
                          placeholder="IE"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Inscrição Municipal
                        </label>
                        <ClearableInput
                          uppercase
                          value={pjCityNumber}
                          onChange={(e) => setPjCityNumber(e.target.value)}
                          onClear={() => setPjCityNumber("")}
                          placeholder="IM"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Data de Fundação
                        </label>
                        <MaskedInput
                          mask="date"
                          value={pjFoundationDateBr}
                          onValueChange={(v) => setPjFoundationDateBr(v)}
                          placeholder="DD/MM/AAAA"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          CNAE Principal
                        </label>
                        <ClearableInput
                          uppercase
                          value={pjCnae}
                          onChange={(e) => setPjCnae(e.target.value)}
                          onClear={() => setPjCnae("")}
                          placeholder="CNAE"
                        />
                      </div>
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">RG</label>
                        <ClearableInput
                          uppercase
                          value={pfRg}
                          onChange={(e) => setPfRg(e.target.value)}
                          onClear={() => setPfRg("")}
                          placeholder="RG"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Data de Nascimento
                        </label>
                        <MaskedInput
                          mask="date"
                          value={pfBirthDateBr}
                          onValueChange={(v) => setPfBirthDateBr(v)}
                          placeholder="DD/MM/AAAA"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">Gênero</label>
                        <SearchableSelect
                          value={pfGender}
                          onChange={setPfGender}
                          placeholder="Selecionar..."
                          options={[
                            { value: "", label: "Escolha" },
                            { value: "Masculino", label: "Masculino" },
                            { value: "Feminino", label: "Feminino" },
                            { value: "Outro", label: "Outro" },
                            { value: "Preferiu não dizer", label: "Preferiu não dizer" },
                          ]}
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Naturalidade
                        </label>
                        <ClearableInput
                          uppercase
                          value={placeOfBirth}
                          onChange={(e) => setPlaceOfBirth(e.target.value)}
                          onClear={() => setPlaceOfBirth("")}
                          placeholder="Cidade / UF"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Nome da Mãe
                        </label>
                        <ClearableInput
                          uppercase
                          value={motherName}
                          onChange={(e) => setMotherName(e.target.value)}
                          onClear={() => setMotherName("")}
                          placeholder="Nome da mãe"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Nome do Pai
                        </label>
                        <ClearableInput
                          uppercase
                          value={fatherName}
                          onChange={(e) => setFatherName(e.target.value)}
                          onClear={() => setFatherName("")}
                          placeholder="Nome do pai"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Grau de Instrução
                        </label>
                        <SearchableSelect
                          value={educationLevel}
                          onChange={setEducationLevel}
                          placeholder="Selecionar..."
                          options={[
                            { value: "", label: "Escolha" },
                            ...(inviteInfo.education_levels || []).map((lvl) => ({
                              value: lvl,
                              label: lvl,
                            })),
                          ]}
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Estado Civil
                        </label>
                        <SearchableSelect
                          value={maritalStatus}
                          onChange={setMaritalStatus}
                          placeholder="Selecionar..."
                          options={[
                            { value: "", label: "Escolha" },
                            ...(inviteInfo.marital_statuses || []).map((st) => ({
                              value: st,
                              label: st,
                            })),
                          ]}
                        />
                      </div>
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-border/60">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Telefone Fixo
                      </label>
                      <MaskedInput
                        mask="phone"
                        value={ctLandlinePhone}
                        onValueChange={(v) => setCtLandlinePhone(v)}
                        placeholder="(00) 0000-0000"
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Site / URL
                      </label>
                      <ClearableInput
                        value={ctWebsiteUrl}
                        onChange={(e) => setCtWebsiteUrl(e.target.value)}
                        onClear={() => setCtWebsiteUrl("")}
                        placeholder="https://..."
                      />
                    </div>
                  </div>
                </CardContent>
              )}
            </Card>

            <div className="flex justify-end">
              <Button
                type="submit"
                size="sm"
                disabled={submitting || !detectedType || docInvalid}
                className="gap-1.5"
              >
                {submitting ? (
                  <IconLoader2 size={15} className="animate-spin" />
                ) : (
                  <IconCheck size={15} />
                )}
                <span>{submitting ? "Enviando..." : "Concluir Cadastro"}</span>
              </Button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
