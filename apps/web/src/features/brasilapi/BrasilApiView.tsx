import React, { useCallback, useEffect, useState } from "react";
import {
  IconBuildingBank,
  IconBuildingSkyscraper,
  IconCalendarEvent,
  IconMapPin,
  IconPhone,
  IconRefresh,
  IconSearch,
  IconUsers,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "brasilapi",
  slug: "brasilapi",
  aliases: ["brasil-api", "dados-publicos", "receita"],
  label: "BrasilAPI",
  icon: IconMapPin,
  category: "core",
  order: 75,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar consulta BrasilAPI...",
  subNav: [
    {
      id: "consultas",
      label: "Consultas Públicas",
      items: [
        {
          id: "cnpj",
          title: "Consulta CNPJ",
          summary: "Receita Federal, CNAE, Simples/MEI e Quadro Societário",
          icon: IconBuildingSkyscraper,
        },
        {
          id: "cep-ddd",
          title: "CEP v2 & DDD",
          summary: "Endereços, coordenadas GPS e municípios por DDD",
          icon: IconMapPin,
        },
        {
          id: "feriados",
          title: "Feriados Nacionais",
          summary: "Calendário oficial de feriados nacionais por ano",
          icon: IconCalendarEvent,
        },
        {
          id: "bancos-ibge",
          title: "Bancos & IBGE",
          summary: "Instituições COMPE/ISPB e municípios do IBGE por UF",
          icon: IconBuildingBank,
        },
      ],
    },
  ],
};

type BrasilApiSubTab = "cnpj" | "cep-ddd" | "feriados" | "bancos-ibge";

interface CnpjData {
  cnpj: string;
  razao_social: string;
  nome_fantasia?: string | null;
  situacao_cadastral: string;
  data_inicio_atividade?: string | null;
  cnae_fiscal?: number | string | null;
  cnae_fiscal_descricao?: string | null;
  porte?: string | null;
  natureza_juridica?: string | null;
  capital_social?: number | null;
  opcao_pelo_simples?: boolean | null;
  opcao_pelo_mei?: boolean | null;
  logradouro?: string | null;
  numero?: string | null;
  complemento?: string | null;
  bairro?: string | null;
  cep?: string | null;
  municipio?: string | null;
  uf?: string | null;
  ddd_telefone_1?: string | null;
  email?: string | null;
  qsa: Array<{
    nome_socio: string;
    qualificacao_socio?: string | null;
    faixa_etaria?: string | null;
  }>;
  cached: boolean;
}

interface CepData {
  cep: string;
  state: string;
  city: string;
  neighborhood?: string | null;
  street?: string | null;
  service?: string | null;
  latitude?: string | null;
  longitude?: string | null;
  cached: boolean;
}

interface DddData {
  ddd: string;
  state: string;
  state_name: string;
  cities: string[];
  cached: boolean;
}

interface FeriadoItem {
  date: string;
  name: string;
  type: string;
}

interface BankItem {
  ispb: string;
  name: string;
  code?: number | null;
  fullName?: string | null;
}

interface IbgeMunicipioItem {
  nome: string;
  codigo_ibge: string;
}

const UF_OPTIONS: SearchableOption[] = [
  { value: "SP", label: "SP — São Paulo" },
  { value: "RJ", label: "RJ — Rio de Janeiro" },
  { value: "MG", label: "MG — Minas Gerais" },
  { value: "PR", label: "PR — Paraná" },
  { value: "RS", label: "RS — Rio Grande do Sul" },
  { value: "SC", label: "SC — Santa Catarina" },
  { value: "BA", label: "BA — Bahia" },
  { value: "GO", label: "GO — Goiás" },
  { value: "DF", label: "DF — Distrito Federal" },
  { value: "PE", label: "PE — Pernambuco" },
  { value: "CE", label: "CE — Ceará" },
  { value: "ES", label: "ES — Espírito Santo" },
  { value: "MT", label: "MT — Mato Grosso" },
  { value: "MS", label: "MS — Mato Grosso do Sul" },
  { value: "PA", label: "PA — Pará" },
  { value: "AM", label: "AM — Amazonas" },
];

export const BrasilApiView: React.FC = () => {
  const { segments } = useRouter();
  const rawSub = segments[1];
  const resolvedSub: BrasilApiSubTab =
    rawSub === "cep-ddd" || rawSub === "feriados" || rawSub === "bancos-ibge"
      ? rawSub
      : "cnpj";

  const [activeSubTab, setActiveSubTab] = useState<BrasilApiSubTab>(resolvedSub);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  // CNPJ state
  const [cnpjQuery, setCnpjQuery] = useState("19131243000197");
  const [cnpjResult, setCnpjResult] = useState<CnpjData | null>(null);
  const [loadingCnpj, setLoadingCnpj] = useState(false);

  // CEP & DDD state
  const [cepQuery, setCepQuery] = useState("01310930");
  const [cepResult, setCepResult] = useState<CepData | null>(null);
  const [loadingCep, setLoadingCep] = useState(false);

  const [dddQuery, setDddQuery] = useState("11");
  const [dddResult, setDddResult] = useState<DddData | null>(null);
  const [loadingDdd, setLoadingDdd] = useState(false);

  // Feriados state
  const [feriadoYear, setFeriadoYear] = useState(String(new Date().getFullYear()));
  const [feriados, setFeriados] = useState<FeriadoItem[]>([]);
  const [loadingFeriados, setLoadingFeriados] = useState(false);

  // Bancos & IBGE state
  const [bankQuery, setBankQuery] = useState("");
  const [banks, setBanks] = useState<BankItem[]>([]);
  const [loadingBanks, setLoadingBanks] = useState(false);

  const [selectedUf, setSelectedUf] = useState("SP");
  const [municipios, setMunicipios] = useState<IbgeMunicipioItem[]>([]);
  const [loadingMunicipios, setLoadingMunicipios] = useState(false);

  useEffect(() => {
    setActiveSubTab(resolvedSub);
    setErrorBanner(null);
  }, [resolvedSub]);

  const handleLookupCnpj = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const digits = cnpjQuery.replace(/\D/g, "");
    if (digits.length !== 14) {
      setErrorBanner("Informe um CNPJ válido com 14 dígitos.");
      return;
    }
    setLoadingCnpj(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<CnpjData>(`/api/v1/brasilapi/cnpj/${digits}`);
      setCnpjResult(res.data);
    } catch (err: any) {
      setErrorBanner(
        err?.response?.data?.message || "Não foi possível consultar este CNPJ na BrasilAPI."
      );
    } finally {
      setLoadingCnpj(false);
    }
  };

  const handleLookupCep = async (e: React.FormEvent) => {
    e.preventDefault();
    const digits = cepQuery.replace(/\D/g, "");
    if (digits.length !== 8) {
      setErrorBanner("Informe um CEP válido com 8 dígitos.");
      return;
    }
    setLoadingCep(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<CepData>(`/api/v1/brasilapi/cep/${digits}`);
      setCepResult(res.data);
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "CEP não encontrado.");
    } finally {
      setLoadingCep(false);
    }
  };

  const handleLookupDdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const digits = dddQuery.replace(/\D/g, "");
    if (digits.length !== 2) {
      setErrorBanner("Informe um DDD brasileiro de 2 dígitos (ex: 11, 21, 31).");
      return;
    }
    setLoadingDdd(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<DddData>(`/api/v1/brasilapi/ddd/${digits}`);
      setDddResult(res.data);
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "DDD inválido.");
    } finally {
      setLoadingDdd(false);
    }
  };

  const fetchFeriados = useCallback(async (yearStr: string) => {
    const yearNum = Number(yearStr) || new Date().getFullYear();
    setLoadingFeriados(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<FeriadoItem[]>(
        `/api/v1/brasilapi/feriados/${yearNum}`
      );
      setFeriados(res.data);
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao consultar feriados.");
    } finally {
      setLoadingFeriados(false);
    }
  }, []);

  const fetchBanksAndIbge = useCallback(async () => {
    setLoadingBanks(true);
    setLoadingMunicipios(true);
    try {
      const [bRes, mRes] = await Promise.all([
        AXIOS_INSTANCE.get<BankItem[]>(
          `/api/v1/brasilapi/banks${bankQuery ? `?q=${encodeURIComponent(bankQuery)}` : ""}`
        ),
        AXIOS_INSTANCE.get<IbgeMunicipioItem[]>(
          `/api/v1/brasilapi/ibge/municipios/${selectedUf}`
        ),
      ]);
      setBanks(bRes.data);
      setMunicipios(mRes.data);
    } catch {
      // Silencioso em carga inicial
    } finally {
      setLoadingBanks(false);
      setLoadingMunicipios(false);
    }
  }, [bankQuery, selectedUf]);

  useEffect(() => {
    if (activeSubTab === "feriados" && feriados.length === 0) {
      fetchFeriados(feriadoYear);
    }
    if (activeSubTab === "bancos-ibge") {
      fetchBanksAndIbge();
    }
  }, [activeSubTab, feriadoYear, feriados.length, fetchFeriados, fetchBanksAndIbge]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="BrasilAPI"
        subtitle="Consultas de CNPJ, CEP v2, DDD, Feriados, Bancos e IBGE."
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              if (activeSubTab === "feriados") fetchFeriados(feriadoYear);
              if (activeSubTab === "bancos-ibge") fetchBanksAndIbge();
            }}
          >
            <IconRefresh className="mr-1.5 h-4 w-4" />
            Atualizar
          </Button>
        }
      />

      {errorBanner && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive">
          {errorBanner}
        </div>
      )}

      {/* ===================================================================
          1. CONSULTA CNPJ (RECEITA FEDERAL)
         =================================================================== */}
      {activeSubTab === "cnpj" && (
        <div className="space-y-6">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Consultar CNPJ na Receita Federal (BrasilAPI v1)
              </CardTitle>
              <CardDescription className="text-xs">
                Retorna Razão Social, Nome Fantasia, Situação Cadastral, CNAE, Simples Nacional/MEI, Endereço e Quadro Societário (QSA) com cache de 24h.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={handleLookupCnpj}
                className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3"
              >
                <div className="flex-1">
                  <ClearableInput
                    placeholder="Digite o CNPJ (ex: 19.131.243/0001-97)"
                    value={cnpjQuery}
                    onChange={(e) => setCnpjQuery(e.target.value)}
                    onClear={() => setCnpjQuery("")}
                    leftIcon={<IconSearch size={14} />}
                  />
                </div>
                <Button type="submit" size="sm" disabled={loadingCnpj}>
                  <IconBuildingSkyscraper className="mr-1.5 h-4 w-4" />
                  {loadingCnpj ? "Consultando..." : "Consultar CNPJ"}
                </Button>
              </form>
            </CardContent>
          </Card>

          {!cnpjResult ? (
            <DataTableCard>
              <EmptyState
                icon={<IconBuildingSkyscraper className="h-5 w-5" />}
                title="Nenhum CNPJ consultado"
                description="Informe um CNPJ acima e clique em Consultar CNPJ para visualizar os dados da Receita Federal."
              />
            </DataTableCard>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <CardTitle className="text-base font-semibold">
                        {cnpjResult.razao_social}
                      </CardTitle>
                      <CardDescription className="text-xs font-mono">
                        CNPJ: {cnpjResult.cnpj}{" "}
                        {cnpjResult.nome_fantasia ? `• ${cnpjResult.nome_fantasia}` : ""}
                      </CardDescription>
                    </div>
                    <span className="rounded-md border border-emerald-500/20 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                      {cnpjResult.situacao_cadastral}
                    </span>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div className="grid grid-cols-2 gap-3 rounded-lg bg-muted/40 p-3 border border-border/50">
                    <div>
                      <span className="text-muted-foreground block text-[11px]">
                        CNAE Principal
                      </span>
                      <span className="font-medium text-foreground">
                        {cnpjResult.cnae_fiscal_descricao || "Não informado"}
                      </span>
                    </div>
                    <div>
                      <span className="text-muted-foreground block text-[11px]">
                        Porte / Capital Social
                      </span>
                      <span className="font-medium text-foreground">
                        {cnpjResult.porte || "—"} • R${" "}
                        {(cnpjResult.capital_social || 0).toLocaleString("pt-BR")}
                      </span>
                    </div>
                    <div>
                      <span className="text-muted-foreground block text-[11px]">
                        Simples Nacional / MEI
                      </span>
                      <span className="font-medium text-foreground">
                        Simples: {cnpjResult.opcao_pelo_simples ? "Sim" : "Não"} | MEI:{" "}
                        {cnpjResult.opcao_pelo_mei ? "Sim" : "Não"}
                      </span>
                    </div>
                    <div>
                      <span className="text-muted-foreground block text-[11px]">
                        Localização
                      </span>
                      <span className="font-medium text-foreground">
                        {cnpjResult.municipio || "—"} / {cnpjResult.uf || "—"} (CEP:{" "}
                        {cnpjResult.cep || "—"})
                      </span>
                    </div>
                  </div>
                  {cnpjResult.logradouro && (
                    <p className="text-muted-foreground">
                      <strong className="text-foreground">Endereço:</strong>{" "}
                      {cnpjResult.logradouro}, {cnpjResult.numero || "S/N"} —{" "}
                      {cnpjResult.bairro || ""}
                    </p>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-sm flex items-center gap-2">
                    <IconUsers className="h-4 w-4 text-primary" />
                    Quadro de Sócios e Administradores ({cnpjResult.qsa.length})
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Sócios registrados na Receita Federal para este CNPJ.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {cnpjResult.qsa.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-4 text-center">
                      Nenhum sócio listado no QSA deste CNPJ.
                    </p>
                  ) : (
                    <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                      {cnpjResult.qsa.map((s, idx) => (
                        <div
                          key={`${s.nome_socio}-${idx}`}
                          className="flex items-center justify-between px-3 py-2.5 text-xs"
                        >
                          <div>
                            <p className="font-semibold text-foreground">{s.nome_socio}</p>
                            <p className="text-[11px] text-muted-foreground">
                              {s.qualificacao_socio || "Sócio"}
                            </p>
                          </div>
                          {s.faixa_etaria && (
                            <span className="text-[11px] text-muted-foreground font-mono">
                              {s.faixa_etaria}
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      )}

      {/* ===================================================================
          2. CEP v2 & DDD
         =================================================================== */}
      {activeSubTab === "cep-ddd" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Consulta CEP v2 (Multi-Provider + Coordenadas GPS)
              </CardTitle>
              <CardDescription className="text-xs">
                Consulta simultânea nos Correios, ViaCEP e WideNet com retorno de latitude e longitude.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <form onSubmit={handleLookupCep} className="flex items-center gap-2">
                <div className="flex-1">
                  <ClearableInput
                    placeholder="Digite o CEP (ex: 01310-930)"
                    value={cepQuery}
                    onChange={(e) => setCepQuery(e.target.value)}
                    onClear={() => setCepQuery("")}
                  />
                </div>
                <Button type="submit" size="sm" disabled={loadingCep}>
                  <IconMapPin className="mr-1.5 h-4 w-4" />
                  {loadingCep ? "Buscando..." : "Buscar CEP"}
                </Button>
              </form>

              {cepResult && (
                <div className="rounded-lg bg-muted/40 p-3.5 border border-border/60 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-bold text-foreground text-sm">
                      CEP {cepResult.cep}
                    </span>
                    <span className="text-muted-foreground">
                      {cepResult.city} / {cepResult.state}
                    </span>
                  </div>
                  <p className="text-foreground font-medium">
                    {cepResult.street || "Logradouro geral"} —{" "}
                    {cepResult.neighborhood || "Centro"}
                  </p>
                  {cepResult.latitude && cepResult.longitude && (
                    <p className="text-[11px] font-mono text-muted-foreground">
                      GPS: {cepResult.latitude}, {cepResult.longitude}
                    </p>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Consulta DDD Brasileiro (Anatel — UF e Municípios)
              </CardTitle>
              <CardDescription className="text-xs">
                Utilizado automaticamente pelo Conversa para identificar a UF dos contatos de WhatsApp (+55 DD).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <form onSubmit={handleLookupDdd} className="flex items-center gap-2">
                <div className="flex-1">
                  <ClearableInput
                    placeholder="DDD de 2 dígitos (ex: 11, 21, 31)"
                    value={dddQuery}
                    onChange={(e) => setDddQuery(e.target.value)}
                    onClear={() => setDddQuery("")}
                  />
                </div>
                <Button type="submit" size="sm" disabled={loadingDdd}>
                  <IconPhone className="mr-1.5 h-4 w-4" />
                  {loadingDdd ? "Buscando..." : "Consultar DDD"}
                </Button>
              </form>

              {dddResult && (
                <div className="rounded-lg bg-muted/40 p-3.5 border border-border/60 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-foreground text-sm">
                      DDD ({dddResult.ddd}) — {dddResult.state_name} ({dddResult.state})
                    </span>
                    <span className="font-mono text-muted-foreground">
                      {dddResult.cities.length} cidade(s)
                    </span>
                  </div>
                  {dddResult.cities.length > 0 && (
                    <div className="max-h-40 overflow-y-auto text-[11px] text-muted-foreground leading-relaxed pt-1 border-t border-border/50">
                      {dddResult.cities.join(" • ")}
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* ===================================================================
          3. FERIADOS NACIONAIS
         =================================================================== */}
      {activeSubTab === "feriados" && (
        <div className="space-y-6">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Calendário de Feriados Nacionais (Integrado à Agenda do Conversa)
              </CardTitle>
              <CardDescription className="text-xs">
                Consulte os feriados nacionais fixos e móveis de qualquer ano para validação de agendamentos.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  fetchFeriados(feriadoYear);
                }}
                className="flex items-center gap-3 max-w-md"
              >
                <ClearableInput
                  placeholder="Ano (ex: 2026)"
                  value={feriadoYear}
                  onChange={(e) => setFeriadoYear(e.target.value)}
                  onClear={() => setFeriadoYear("")}
                />
                <Button type="submit" size="sm" disabled={loadingFeriados}>
                  <IconCalendarEvent className="mr-1.5 h-4 w-4" />
                  Consultar Ano
                </Button>
              </form>
            </CardContent>
          </Card>

          <DataTableCard>
            {feriados.length === 0 ? (
              <EmptyState
                icon={<IconCalendarEvent className="h-5 w-5" />}
                title="Nenhum feriado listado"
                description="Informe um ano válido acima para listar os feriados nacionais."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Data</th>
                      <th className="px-4 py-3 font-semibold">Feriado Nacional</th>
                      <th className="px-4 py-3 font-semibold">Tipo</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {feriados.map((f) => (
                      <tr key={f.date} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 font-mono font-semibold text-foreground">
                          {f.date.split("-").reverse().join("/")}
                        </td>
                        <td className="px-4 py-3 font-medium text-foreground">
                          {f.name}
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {f.type === "national" ? "Nacional" : f.type}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </DataTableCard>
        </div>
      )}

      {/* ===================================================================
          4. BANCOS & IBGE
         =================================================================== */}
      {activeSubTab === "bancos-ibge" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Catálogo de Bancos Brasileiros (COMPE & ISPB)
              </CardTitle>
              <CardDescription className="text-xs">
                Consulte instituições financeiras compensadas e participantes do PIX no Banco Central.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-center gap-2">
                <div className="flex-1">
                  <ClearableInput
                    placeholder="Filtrar por nome, código COMPE ou ISPB..."
                    value={bankQuery}
                    onChange={(e) => setBankQuery(e.target.value)}
                    onClear={() => setBankQuery("")}
                  />
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={fetchBanksAndIbge}
                  disabled={loadingBanks}
                >
                  Buscar
                </Button>
              </div>
              <div className="max-h-80 overflow-y-auto divide-y divide-border/60 rounded-lg border border-border/60">
                {banks.slice(0, 40).map((b, idx) => (
                  <div
                    key={`${b.ispb}-${idx}`}
                    className="flex items-center justify-between px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-foreground truncate">
                        {b.fullName || b.name}
                      </p>
                      <p className="text-[11px] font-mono text-muted-foreground">
                        ISPB: {b.ispb || "—"}
                      </p>
                    </div>
                    <span className="font-mono font-semibold text-foreground shrink-0 ml-2">
                      {b.code != null ? `Cód. ${String(b.code).padStart(3, "0")}` : "PIX"}
                    </span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Municípios do IBGE por Unidade Federativa ({municipios.length})
              </CardTitle>
              <CardDescription className="text-xs">
                Lista oficial de municípios e códigos IBGE de 7 dígitos por estado.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <SearchableSelect
                options={UF_OPTIONS}
                value={selectedUf}
                onChange={setSelectedUf}
                placeholder="Selecione a UF"
              />
              <div className="max-h-80 overflow-y-auto divide-y divide-border/60 rounded-lg border border-border/60">
                {loadingMunicipios ? (
                  <p className="p-4 text-center text-xs text-muted-foreground">
                    Carregando municípios de {selectedUf}...
                  </p>
                ) : (
                  municipios.slice(0, 100).map((m) => (
                    <div
                      key={m.codigo_ibge || m.nome}
                      className="flex items-center justify-between px-3 py-2 text-xs"
                    >
                      <span className="font-medium text-foreground">{m.nome}</span>
                      <span className="font-mono text-[11px] text-muted-foreground">
                        IBGE: {m.codigo_ibge}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
};
export default BrasilApiView;
