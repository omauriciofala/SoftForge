import React, { useCallback, useEffect, useState } from "react";
import {
  IconAlertCircle,
  IconBolt,
  IconBuildingSkyscraper,
  IconCheck,
  IconId,
  IconLoader2,
  IconMapPin,
  IconPhone,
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
  brToIsoDate,
  isoToBrDate,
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
  expires_at: string;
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

const ROLE_LABELS: Record<string, string> = {
  customer: "Cliente",
  supplier: "Fornecedor",
  employee: "Colaborador",
};

export const PessoasPublicAutoCadastroPage: React.FC<{ token: string }> = ({ token }) => {
  const [loadingInvite, setLoadingInvite] = useState(true);
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [inviteInfo, setInviteInfo] = useState<PublicInviteInfo | null>(null);

  // Estado do formulário
  const [docNum, setDocNum] = useState("");
  const [name, setName] = useState("");
  const [profileName, setProfileName] = useState("");

  // PF
  const [pfRg, setPfRg] = useState("");
  const [pfBirthDateBr, setPfBirthDateBr] = useState("");
  const [pfGender, setPfGender] = useState("");
  const [motherName, setMotherName] = useState("");
  const [fatherName, setFatherName] = useState("");
  const [placeOfBirth, setPlaceOfBirth] = useState("");
  const [educationLevel, setEducationLevel] = useState("");
  const [maritalStatus, setMaritalStatus] = useState("");

  // PJ
  const [pjStateNumber, setPjStateNumber] = useState("");
  const [pjCityNumber, setPjCityNumber] = useState("");
  const [pjFoundationDateBr, setPjFoundationDateBr] = useState("");
  const [pjCnae, setPjCnae] = useState("");

  // Contato
  const [ctMainEmail, setCtMainEmail] = useState("");
  const [ctMobilePhone, setCtMobilePhone] = useState("");
  const [ctWhatsappPhone, setCtWhatsappPhone] = useState("");
  const [ctLandlinePhone, setCtLandlinePhone] = useState("");
  const [ctWebsiteUrl, setCtWebsiteUrl] = useState("");

  // Endereço
  const [addrPostcode, setAddrPostcode] = useState("");
  const [addrStreet, setAddrStreet] = useState("");
  const [addrNumber, setAddrNumber] = useState("");
  const [addrComplement, setAddrComplement] = useState("");
  const [addrNeighborhood, setAddrNeighborhood] = useState("");
  const [addrCity, setAddrCity] = useState("");
  const [addrState, setAddrState] = useState("");
  const [addrIbgeCode, setAddrIbgeCode] = useState("");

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
      if (cnpjDigits.length !== 14) return;
      setEnrichingCnpj(true);
      setFormError(null);
      try {
        const res = await fetch(
          `/api/v1/pessoas/auto-cadastro/${encodeURIComponent(token)}/cnpj/${cnpjDigits}`,
          { headers: { Accept: "application/json" } }
        );
        if (!res.ok) return;
        const d = await res.json();
        setName((prev) => d.razao_social || prev);
        setProfileName((prev) => d.nome_fantasia || prev);
        if (d.data_inicio_atividade) {
          setPjFoundationDateBr((prev) => isoToBrDate(d.data_inicio_atividade) || prev);
        }
        if (d.cnae_fiscal_descricao) {
          setPjCnae(
            d.cnae_fiscal
              ? `${d.cnae_fiscal} - ${d.cnae_fiscal_descricao}`
              : d.cnae_fiscal_descricao
          );
        }
        if (d.email) setCtMainEmail((prev) => prev || d.email);
        if (d.ddd_telefone_1) {
          setCtMobilePhone((prev) => prev || d.ddd_telefone_1);
          setCtWhatsappPhone((prev) => prev || d.ddd_telefone_1);
        }
        if (d.cep) setAddrPostcode((prev) => prev || d.cep);
        if (d.logradouro) setAddrStreet((prev) => prev || d.logradouro);
        if (d.numero) setAddrNumber((prev) => prev || d.numero);
        if (d.complemento) setAddrComplement((prev) => prev || d.complemento);
        if (d.bairro) setAddrNeighborhood((prev) => prev || d.bairro);
        if (d.municipio) setAddrCity((prev) => prev || d.municipio);
        if (d.uf) setAddrState((prev) => prev || d.uf);
        if (d.codigo_municipio_ibge) {
          setAddrIbgeCode((prev) => prev || String(d.codigo_municipio_ibge));
        }
        setFormNotice("Dados de CNPJ preenchidos automaticamente via Receita Federal (BrasilAPI).");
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
        if (d.street) setAddrStreet(d.street);
        if (d.neighborhood) setAddrNeighborhood(d.neighborhood);
        if (d.city) setAddrCity(d.city);
        if (d.state) setAddrState(d.state);
      } catch {
        // Silencioso
      } finally {
        setEnrichingCep(false);
      }
    },
    [token]
  );

  // Disparo automático quando digita 14 dígitos (CNPJ)
  useEffect(() => {
    if (docDigits.length === 14 && docDigits !== lastEnrichedCnpj) {
      setLastEnrichedCnpj(docDigits);
      handleLookupCnpj(docDigits);
    }
  }, [docDigits, lastEnrichedCnpj, handleLookupCnpj]);

  // Disparo automático quando digita 8 dígitos no CEP
  useEffect(() => {
    const cepDigits = onlyDigits(addrPostcode);
    if (cepDigits.length === 8 && cepDigits !== lastEnrichedCep) {
      setLastEnrichedCep(cepDigits);
      handleLookupCep(cepDigits);
    }
  }, [addrPostcode, lastEnrichedCep, handleLookupCep]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setFormNotice(null);

    if (!detectedType) {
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

    setSubmitting(true);
    try {
      const payload = {
        name: name.trim(),
        profile_name: profileName.trim() || null,
        doc_num: docDigits,
        person_type: detectedType,
        pf_rg: pfRg.trim() || null,
        pf_birth_date: brToIsoDate(pfBirthDateBr),
        pf_gender: pfGender || null,
        mother_name: motherName.trim() || null,
        father_name: fatherName.trim() || null,
        place_of_birth: placeOfBirth.trim() || null,
        education_level: educationLevel || null,
        marital_status: maritalStatus || null,
        pj_state_number: pjStateNumber.trim() || null,
        pj_city_number: pjCityNumber.trim() || null,
        pj_foundation_date: brToIsoDate(pjFoundationDateBr),
        pj_cnae: pjCnae.trim() || null,
        ct_main_email: ctMainEmail.trim() || null,
        ct_website_url: ctWebsiteUrl.trim() || null,
        ct_mobile_phone: onlyDigits(ctMobilePhone) || null,
        ct_whatsapp_phone: onlyDigits(ctWhatsappPhone || ctMobilePhone) || null,
        ct_landline_phone: onlyDigits(ctLandlinePhone) || null,
        addr_postcode: onlyDigits(addrPostcode) || null,
        addr_street: addrStreet.trim() || null,
        addr_number: addrNumber.trim() || null,
        addr_complement: addrComplement.trim() || null,
        addr_neighborhood: addrNeighborhood.trim() || null,
        addr_city: addrCity.trim() || null,
        addr_state: addrState.trim().toUpperCase() || null,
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

  return (
    <div className="min-h-screen bg-background text-foreground py-8 px-4 sm:px-6 flex flex-col items-center">
      <div className="w-full max-w-4xl space-y-6">
        {/* Cabeçalho Público Limpo da Organização */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-xs">
              <IconBolt size={20} stroke={2.2} />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-foreground">
                {inviteInfo?.workspace_name || "Cadastro de Pessoa"}
              </h1>
              <p className="text-xs text-muted-foreground">
                Formulário Público de Auto-Cadastro PF / PJ
                {inviteInfo?.default_role
                  ? ` • Perfil: ${ROLE_LABELS[inviteInfo.default_role] || "Cadastro Geral"}`
                  : ""}
              </p>
            </div>
          </div>

          <div className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <IconShieldCheck size={16} className="text-emerald-600 shrink-0" />
            <span>Link seguro temporário (uso único • 24h)</span>
          </div>
        </div>

        {/* Estado 1: Carregando Validação do Token */}
        {loadingInvite && (
          <Card>
            <CardContent className="py-16 flex flex-col items-center justify-center gap-3 text-center">
              <IconLoader2 size={28} className="animate-spin text-primary" />
              <p className="text-sm font-medium text-muted-foreground">
                Validando código de acesso do link de auto-cadastro...
              </p>
            </CardContent>
          </Card>
        )}

        {/* Estado 2: Link Inválido, Expirado ou Já Utilizado */}
        {!loadingInvite && inviteError && (
          <Card className="border-destructive/40">
            <CardContent className="py-12 px-6 flex flex-col items-center text-center space-y-3">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-destructive/10 text-destructive">
                <IconAlertCircle size={26} />
              </div>
              <h2 className="text-base font-bold text-foreground">
                Link de Auto-Cadastro Indisponível
              </h2>
              <p className="text-xs text-muted-foreground max-w-md leading-relaxed">
                {inviteError}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Solicite um novo link temporário de auto-cadastro ao responsável pelo atendimento.
              </p>
            </CardContent>
          </Card>
        )}

        {/* Estado 3: Cadastro Concluído com Sucesso */}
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

        {/* Estado 4: Formulário Progressivo de Auto-Cadastro */}
        {!loadingInvite && !inviteError && inviteInfo && !registrationDone && (
          <form onSubmit={handleSubmit} className="space-y-5">
            {formError && (
              <div className="flex items-center gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive">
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

            {/* SEÇÃO 1: PRINCIPAL & DOCUMENTOS (CPF / CNPJ) */}
            <Card>
              <CardHeader className="pb-3 border-b border-border/60">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-2">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary text-primary-foreground text-xs font-bold">
                      1
                    </span>
                    <div>
                      <CardTitle className="text-sm">Principal & Documentos</CardTitle>
                      <CardDescription className="text-xs">
                        Informe primeiro o CPF (11 dígitos) ou CNPJ (14 dígitos) para liberar os campos correspondentes.
                      </CardDescription>
                    </div>
                  </div>
                  {detectedType && (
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
                  )}
                </div>
              </CardHeader>
              <CardContent className="pt-4 space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
                  <div className="md:col-span-4 space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      CPF / CNPJ *
                    </label>
                    <div className="flex items-center gap-1.5">
                      <MaskedInput
                        mask="cpf_cnpj"
                        value={docNum}
                        onValueChange={(formatted) => setDocNum(formatted)}
                        placeholder="000.000.000-00 ou 00.000.000/0000-00"
                        autoFocus
                      />
                      {detectedType === "PJ" && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => handleLookupCnpj(docDigits)}
                          disabled={enrichingCnpj}
                          title="Consultar CNPJ na Receita Federal"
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
                    {!detectedType && (
                      <p className="text-[11px] text-muted-foreground">
                        Digite os 11 dígitos do CPF ou os 14 dígitos do CNPJ para continuar.
                      </p>
                    )}
                  </div>

                  {detectedType && (
                    <>
                      <div className="md:col-span-5 space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          {detectedType === "PJ" ? "Razão Social *" : "Nome Completo *"}
                        </label>
                        <ClearableInput
                          value={name}
                          onChange={(e) => setName(e.target.value)}
                          onClear={() => setName("")}
                          placeholder={
                            detectedType === "PJ"
                              ? "Razão social da empresa"
                              : "Nome completo sem abreviações"
                          }
                          required
                        />
                      </div>

                      <div className="md:col-span-3 space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          {detectedType === "PJ"
                            ? "Nome Fantasia"
                            : "Nome de Perfil / Apelido"}
                        </label>
                        <ClearableInput
                          value={profileName}
                          onChange={(e) => setProfileName(e.target.value)}
                          onClear={() => setProfileName("")}
                          placeholder={
                            detectedType === "PJ" ? "Nome fantasia" : "Como prefere ser chamado"
                          }
                        />
                      </div>
                    </>
                  )}
                </div>

                {/* Campos específicos de Pessoa Física (PF) */}
                {detectedType === "PF" && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 pt-2 border-t border-border/60">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">RG</label>
                      <ClearableInput
                        value={pfRg}
                        onChange={(e) => setPfRg(e.target.value)}
                        onClear={() => setPfRg("")}
                        placeholder="Número do RG"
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
                        value={placeOfBirth}
                        onChange={(e) => setPlaceOfBirth(e.target.value)}
                        onClear={() => setPlaceOfBirth("")}
                        placeholder="Cidade / UF de nascimento"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Nome da Mãe
                      </label>
                      <ClearableInput
                        value={motherName}
                        onChange={(e) => setMotherName(e.target.value)}
                        onClear={() => setMotherName("")}
                        placeholder="Nome completo da mãe"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Nome do Pai
                      </label>
                      <ClearableInput
                        value={fatherName}
                        onChange={(e) => setFatherName(e.target.value)}
                        onClear={() => setFatherName("")}
                        placeholder="Nome completo do pai"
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

                {/* Campos específicos de Pessoa Jurídica (PJ) */}
                {detectedType === "PJ" && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 pt-2 border-t border-border/60">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Inscrição Estadual (IE)
                      </label>
                      <ClearableInput
                        value={pjStateNumber}
                        onChange={(e) => setPjStateNumber(e.target.value)}
                        onClear={() => setPjStateNumber("")}
                        placeholder="Isento ou número IE"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Inscrição Municipal (IM)
                      </label>
                      <ClearableInput
                        value={pjCityNumber}
                        onChange={(e) => setPjCityNumber(e.target.value)}
                        onClear={() => setPjCityNumber("")}
                        placeholder="Número IM"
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
                        value={pjCnae}
                        onChange={(e) => setPjCnae(e.target.value)}
                        onClear={() => setPjCnae("")}
                        placeholder="Atividade econômica"
                      />
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* SEÇÃO 2: CONTATO (Exibida após informar CPF/CNPJ) */}
            {detectedType && (
              <Card>
                <CardHeader className="pb-3 border-b border-border/60">
                  <div className="flex items-center gap-2">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary text-primary-foreground text-xs font-bold">
                      2
                    </span>
                    <div className="flex items-center gap-1.5">
                      <IconPhone size={15} className="text-primary" />
                      <CardTitle className="text-sm">Contato</CardTitle>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="pt-4">
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        E-mail Principal
                      </label>
                      <ClearableInput
                        type="email"
                        value={ctMainEmail}
                        onChange={(e) => setCtMainEmail(e.target.value)}
                        onClear={() => setCtMainEmail("")}
                        placeholder="contato@exemplo.com.br"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Celular / WhatsApp
                      </label>
                      <MaskedInput
                        mask="phone"
                        value={ctMobilePhone}
                        onValueChange={(v) => {
                          setCtMobilePhone(v);
                          if (!ctWhatsappPhone) setCtWhatsappPhone(v);
                        }}
                        placeholder="(00) 00000-0000"
                      />
                    </div>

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
                        Site ou Rede Social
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
              </Card>
            )}

            {/* SEÇÃO 3: ENDEREÇO (Exibida após informar CPF/CNPJ) */}
            {detectedType && (
              <Card>
                <CardHeader className="pb-3 border-b border-border/60">
                  <div className="flex items-center gap-2">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary text-primary-foreground text-xs font-bold">
                      3
                    </span>
                    <div className="flex items-center gap-1.5">
                      <IconMapPin size={15} className="text-primary" />
                      <CardTitle className="text-sm">Endereço</CardTitle>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="pt-4">
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-12 gap-3">
                    <div className="md:col-span-3 space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">CEP</label>
                      <div className="flex items-center gap-1.5">
                        <MaskedInput
                          mask="cep"
                          value={addrPostcode}
                          onValueChange={(v) => setAddrPostcode(v)}
                          placeholder="00000-000"
                        />
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => handleLookupCep(onlyDigits(addrPostcode))}
                          disabled={enrichingCep || onlyDigits(addrPostcode).length !== 8}
                          title="Buscar endereço pelo CEP"
                          className="h-9 px-2.5 shrink-0"
                        >
                          {enrichingCep ? (
                            <IconLoader2 size={15} className="animate-spin" />
                          ) : (
                            <IconSearch size={15} />
                          )}
                        </Button>
                      </div>
                    </div>

                    <div className="md:col-span-7 space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Logradouro (Rua / Av.)
                      </label>
                      <ClearableInput
                        value={addrStreet}
                        onChange={(e) => setAddrStreet(e.target.value)}
                        onClear={() => setAddrStreet("")}
                        placeholder="Rua, Avenida, Praça..."
                      />
                    </div>

                    <div className="md:col-span-2 space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">Número</label>
                      <ClearableInput
                        value={addrNumber}
                        onChange={(e) => setAddrNumber(e.target.value)}
                        onClear={() => setAddrNumber("")}
                        placeholder="Nº / S/N"
                      />
                    </div>

                    <div className="md:col-span-4 space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Complemento
                      </label>
                      <ClearableInput
                        value={addrComplement}
                        onChange={(e) => setAddrComplement(e.target.value)}
                        onClear={() => setAddrComplement("")}
                        placeholder="Sala, Bloco, Apto..."
                      />
                    </div>

                    <div className="md:col-span-4 space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">Bairro</label>
                      <ClearableInput
                        value={addrNeighborhood}
                        onChange={(e) => setAddrNeighborhood(e.target.value)}
                        onClear={() => setAddrNeighborhood("")}
                        placeholder="Bairro"
                      />
                    </div>

                    <div className="md:col-span-3 space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">Cidade</label>
                      <ClearableInput
                        value={addrCity}
                        onChange={(e) => setAddrCity(e.target.value)}
                        onClear={() => setAddrCity("")}
                        placeholder="Município"
                      />
                    </div>

                    <div className="md:col-span-1 space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">UF</label>
                      <SearchableSelect
                        value={addrState}
                        onChange={setAddrState}
                        placeholder="UF"
                        options={UF_OPTIONS}
                      />
                    </div>
                  </div>
                </CardContent>
              </Card>
            )}

            {/* Botão Finalizar Cadastro */}
            <div className="flex items-center justify-end gap-3 pt-1">
              <Button
                type="submit"
                disabled={!detectedType || !name.trim() || submitting}
                className="gap-1.5"
              >
                {submitting ? (
                  <>
                    <IconLoader2 size={16} className="animate-spin" />
                    <span>Enviando Cadastro...</span>
                  </>
                ) : (
                  <>
                    <IconCheck size={16} stroke={2.2} />
                    <span>Finalizar Cadastro</span>
                  </>
                )}
              </Button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};

export default PessoasPublicAutoCadastroPage;
