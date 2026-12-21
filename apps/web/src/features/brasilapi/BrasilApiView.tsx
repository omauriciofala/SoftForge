import React, { useCallback, useEffect, useState } from "react";
import {
  IconBuildingBank,
  IconBuildingSkyscraper,
  IconCalendarEvent,
  IconCar,
  IconMapPin,
  IconPhone,
  IconSearch,
  IconUsers,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import { parseAppRouteSegments } from "@/features/registry";

export { FEATURE_META } from "./meta";

type BrasilApiSubTab = "cnpj" | "cep-ddd" | "feriados" | "bancos-ibge" | "fipe";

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
  logo_url?: string | null;
  localizacao_sede?: string | null;
}

interface PixParticipantItem {
  ispb: string;
  nome: string;
  nome_reduzido?: string | null;
  modalidade_participacao?: string | null;
  tipo_participacao?: string | null;
  inicio_operacao?: string | null;
}

interface BusinessDaysData {
  data_inicial: string;
  data_final: string;
  total_dias_uteis: number;
  dias_uteis: string[];
  cached: boolean;
}

interface FipeBrandItem {
  nome: string;
  valor: string;
}

interface FipeModelItem {
  modelo: string;
  valor?: string | null;
}

interface FipeYearItem {
  nome: string;
  valor: string;
}

interface FipeDetailItem {
  valor: string;
  marca: string;
  modelo: string;
  ano_modelo: number;
  combustivel: string;
  codigo_fipe: string;
  mes_referencia: string;
  tipo_veiculo?: number | null;
  sigla_combustivel?: string | null;
  price_cents?: number | null;
  source?: string | null;
  cached?: boolean;
}

interface IbgeMunicipioItem {
  nome: string;
  codigo_ibge: string;
}

const UF_OPTIONS: SearchableOption[] = [
  { value: "AC", label: "AC — Acre" },
  { value: "AL", label: "AL — Alagoas" },
  { value: "AM", label: "AM — Amazonas" },
  { value: "AP", label: "AP — Amapá" },
  { value: "BA", label: "BA — Bahia" },
  { value: "CE", label: "CE — Ceará" },
  { value: "DF", label: "DF — Distrito Federal" },
  { value: "ES", label: "ES — Espírito Santo" },
  { value: "GO", label: "GO — Goiás" },
  { value: "MA", label: "MA — Maranhão" },
  { value: "MG", label: "MG — Minas Gerais" },
  { value: "MS", label: "MS — Mato Grosso do Sul" },
  { value: "MT", label: "MT — Mato Grosso" },
  { value: "PA", label: "PA — Pará" },
  { value: "PB", label: "PB — Paraíba" },
  { value: "PE", label: "PE — Pernambuco" },
  { value: "PI", label: "PI — Piauí" },
  { value: "PR", label: "PR — Paraná" },
  { value: "RJ", label: "RJ — Rio de Janeiro" },
  { value: "RN", label: "RN — Rio Grande do Norte" },
  { value: "RO", label: "RO — Rondônia" },
  { value: "RR", label: "RR — Roraima" },
  { value: "RS", label: "RS — Rio Grande do Sul" },
  { value: "SC", label: "SC — Santa Catarina" },
  { value: "SE", label: "SE — Sergipe" },
  { value: "SP", label: "SP — São Paulo" },
  { value: "TO", label: "TO — Tocantins" },
];

export const BrasilApiView: React.FC = () => {
  const { segments } = useRouter();
  const rawSub = parseAppRouteSegments(segments).subSegment?.toLowerCase();
  const resolvedSub: BrasilApiSubTab =
    rawSub === "cep-ddd" ||
    rawSub === "feriados" ||
    rawSub === "bancos-ibge" ||
    rawSub === "fipe"
      ? rawSub
      : "cnpj";

  const [activeSubTab, setActiveSubTab] = useState<BrasilApiSubTab>(resolvedSub);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  // CNPJ state (sem dados pré-preenchidos)
  const [cnpjQuery, setCnpjQuery] = useState("");
  const [cnpjResult, setCnpjResult] = useState<CnpjData | null>(null);
  const [loadingCnpj, setLoadingCnpj] = useState(false);

  // CEP & DDD state (sem dados pré-preenchidos)
  const [cepQuery, setCepQuery] = useState("");
  const [cepResult, setCepResult] = useState<CepData | null>(null);
  const [loadingCep, setLoadingCep] = useState(false);

  const [dddQuery, setDddQuery] = useState("");
  const [dddResult, setDddResult] = useState<DddData | null>(null);
  const [loadingDdd, setLoadingDdd] = useState(false);

  // Feriados state (sem dados pré-preenchidos nem carga automática)
  const [feriadoYear, setFeriadoYear] = useState("");
  const [feriados, setFeriados] = useState<FeriadoItem[]>([]);
  const [loadingFeriados, setLoadingFeriados] = useState(false);

  // Bancos & IBGE state (sem dados pré-preenchidos nem carga automática)
  const [bankQuery, setBankQuery] = useState("");
  const [banks, setBanks] = useState<BankItem[]>([]);
  const [loadingBanks, setLoadingBanks] = useState(false);

  const [selectedUf, setSelectedUf] = useState("");
  const [municipios, setMunicipios] = useState<IbgeMunicipioItem[]>([]);
  const [loadingMunicipios, setLoadingMunicipios] = useState(false);
  const [failedBankLogos, setFailedBankLogos] = useState<Record<string, boolean>>({});

  // PIX Participantes state
  const [pixQuery, setPixQuery] = useState("");
  const [pixParticipants, setPixParticipants] = useState<PixParticipantItem[]>([]);
  const [loadingPix, setLoadingPix] = useState(false);

  // Calculadora de Dias Úteis state
  const [bdStart, setBdStart] = useState("");
  const [bdEnd, setBdEnd] = useState("");
  const [bdResult, setBdResult] = useState<BusinessDaysData | null>(null);
  const [loadingBd, setLoadingBd] = useState(false);

  // Tabela FIPE (4 passos + código direto) state
  const [fipeType, setFipeType] = useState<"carros" | "motos" | "caminhoes">("carros");
  const [fipeBrands, setFipeBrands] = useState<FipeBrandItem[]>([]);
  const [fipeBrandCode, setFipeBrandCode] = useState("");
  const [fipeModels, setFipeModels] = useState<FipeModelItem[]>([]);
  const [fipeModelCode, setFipeModelCode] = useState("");
  const [fipeYears, setFipeYears] = useState<FipeYearItem[]>([]);
  const [fipeYearCode, setFipeYearCode] = useState("");
  const [fipeDetail, setFipeDetail] = useState<FipeDetailItem | null>(null);
  const [fipeCodeQuery, setFipeCodeQuery] = useState("");
  const [fipeCodeResults, setFipeCodeResults] = useState<FipeDetailItem[]>([]);
  const [loadingFipe, setLoadingFipe] = useState(false);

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
      setErrorBanner("Informe um DDD brasileiro de 2 dígitos.");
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
    const trimmed = yearStr.replace(/\D/g, "");
    if (trimmed.length !== 4) {
      setErrorBanner("Informe um ano válido com 4 dígitos para consultar os feriados.");
      return;
    }
    const yearNum = Number(trimmed);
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

  const handleSearchBanks = useCallback(
    async (e?: React.FormEvent) => {
      if (e) e.preventDefault();
      const q = bankQuery.trim();
      if (!q) {
        setErrorBanner("Digite o nome, código COMPE ou ISPB do banco para pesquisar.");
        return;
      }
      setLoadingBanks(true);
      setErrorBanner(null);
      try {
        const res = await AXIOS_INSTANCE.get<BankItem[]>(
          `/api/v1/brasilapi/banks?q=${encodeURIComponent(q)}`
        );
        setBanks(res.data);
      } catch (err: any) {
        setErrorBanner(err?.response?.data?.message || "Erro ao pesquisar bancos.");
      } finally {
        setLoadingBanks(false);
      }
    },
    [bankQuery]
  );

  const handleSearchMunicipios = useCallback(
    async (e?: React.FormEvent) => {
      if (e) e.preventDefault();
      if (!selectedUf) {
        setErrorBanner("Selecione uma Unidade Federativa (UF) para pesquisar os municípios.");
        return;
      }
      setLoadingMunicipios(true);
      setErrorBanner(null);
      try {
        const res = await AXIOS_INSTANCE.get<IbgeMunicipioItem[]>(
          `/api/v1/brasilapi/ibge/municipios/${selectedUf}`
        );
        setMunicipios(res.data);
      } catch (err: any) {
        setErrorBanner(err?.response?.data?.message || "Erro ao consultar municípios do IBGE.");
      } finally {
        setLoadingMunicipios(false);
      }
    },
    [selectedUf]
  );

  const handleSearchPix = useCallback(
    async (e?: React.FormEvent) => {
      if (e) e.preventDefault();
      setLoadingPix(true);
      setErrorBanner(null);
      try {
        const qs = pixQuery.trim() ? `?q=${encodeURIComponent(pixQuery.trim())}` : "";
        const res = await AXIOS_INSTANCE.get<PixParticipantItem[]>(
          `/api/v1/brasilapi/pix/participantes${qs}`
        );
        setPixParticipants(res.data);
      } catch (err: any) {
        setErrorBanner(
          err?.response?.data?.message || "Não foi possível consultar participantes PIX."
        );
      } finally {
        setLoadingPix(false);
      }
    },
    [pixQuery]
  );

  const parseBrDateToIso = (val: string): string | null => {
    const match = val.trim().match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
    if (!match) return null;
    const [, dd, mm, yyyy] = match;
    return `${yyyy}-${mm}-${dd}`;
  };

  const handleCalcBusinessDays = async (e: React.FormEvent) => {
    e.preventDefault();
    const startIso = parseBrDateToIso(bdStart);
    const endIso = parseBrDateToIso(bdEnd);
    if (!startIso || !endIso) {
      setErrorBanner("Informe as datas inicial e final no formato DD/MM/AAAA.");
      return;
    }
    setLoadingBd(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<BusinessDaysData>(
        `/api/v1/brasilapi/dias-uteis?data_inicial=${encodeURIComponent(startIso)}&data_final=${encodeURIComponent(endIso)}`
      );
      setBdResult(res.data);
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao calcular dias úteis.");
    } finally {
      setLoadingBd(false);
    }
  };

  useEffect(() => {
    if (activeSubTab !== "fipe") return;
    let active = true;
    setFipeBrandCode("");
    setFipeModels([]);
    setFipeModelCode("");
    setFipeYears([]);
    setFipeYearCode("");
    setFipeDetail(null);
    setLoadingFipe(true);
    AXIOS_INSTANCE.get<FipeBrandItem[]>(`/api/v1/brasilapi/fipe/marcas/${fipeType}`)
      .then((res) => {
        if (active) setFipeBrands(res.data);
      })
      .catch((err: any) => {
        if (active) {
          setFipeBrands([]);
          setErrorBanner(err?.response?.data?.message || "Erro ao carregar marcas FIPE.");
        }
      })
      .finally(() => {
        if (active) setLoadingFipe(false);
      });
    return () => {
      active = false;
    };
  }, [activeSubTab, fipeType]);

  const handleSelectFipeBrand = async (brandCode: string) => {
    setFipeBrandCode(brandCode);
    setFipeModels([]);
    setFipeModelCode("");
    setFipeYears([]);
    setFipeYearCode("");
    setFipeDetail(null);
    if (!brandCode) return;
    setLoadingFipe(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<FipeModelItem[]>(
        `/api/v1/brasilapi/fipe/veiculos/${fipeType}/${encodeURIComponent(brandCode)}`
      );
      setFipeModels(res.data);
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao carregar modelos FIPE.");
    } finally {
      setLoadingFipe(false);
    }
  };

  const handleSelectFipeModel = async (modelCode: string) => {
    setFipeModelCode(modelCode);
    setFipeYears([]);
    setFipeYearCode("");
    setFipeDetail(null);
    if (!fipeBrandCode || !modelCode) return;
    setLoadingFipe(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<FipeYearItem[]>(
        `/api/v1/brasilapi/fipe/anos/${fipeType}/${encodeURIComponent(fipeBrandCode)}/${encodeURIComponent(modelCode)}`
      );
      setFipeYears(res.data);
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao carregar anos FIPE.");
    } finally {
      setLoadingFipe(false);
    }
  };

  const handleSelectFipeYear = async (yearCode: string) => {
    setFipeYearCode(yearCode);
    setFipeDetail(null);
    if (!fipeBrandCode || !fipeModelCode || !yearCode) return;
    setLoadingFipe(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<FipeDetailItem>(
        `/api/v1/brasilapi/fipe/detalhes/${fipeType}/${encodeURIComponent(fipeBrandCode)}/${encodeURIComponent(fipeModelCode)}/${encodeURIComponent(yearCode)}`
      );
      setFipeDetail(res.data);
    } catch (err: any) {
      setErrorBanner(err?.response?.data?.message || "Erro ao consultar detalhes FIPE.");
    } finally {
      setLoadingFipe(false);
    }
  };

  const handleLookupFipeByCode = async (e: React.FormEvent) => {
    e.preventDefault();
    const code = fipeCodeQuery.trim();
    if (!code) {
      setErrorBanner("Informe o código FIPE (ex.: 001267-0).");
      return;
    }
    setLoadingFipe(true);
    setErrorBanner(null);
    try {
      const res = await AXIOS_INSTANCE.get<FipeDetailItem[]>(
        `/api/v1/brasilapi/fipe/preco/${encodeURIComponent(code)}`
      );
      setFipeCodeResults(res.data);
    } catch (err: any) {
      setFipeCodeResults([]);
      setErrorBanner(
        err?.response?.data?.message ||
          "Consulta direta por código FIPE indisponível. Use a busca guiada acima."
      );
    } finally {
      setLoadingFipe(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="BrasilAPI"
        subtitle="CNPJ, CEP v2, DDD, Feriados, Bancos, PIX e Tabela FIPE."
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
                    placeholder="Digite o CNPJ (14 dígitos)"
                    value={cnpjQuery}
                    onChange={(e) => setCnpjQuery(e.target.value)}
                    onClear={() => {
                      setCnpjQuery("");
                      setCnpjResult(null);
                    }}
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
                    placeholder="Digite o CEP (8 dígitos)"
                    value={cepQuery}
                    onChange={(e) => setCepQuery(e.target.value)}
                    onClear={() => {
                      setCepQuery("");
                      setCepResult(null);
                    }}
                  />
                </div>
                <Button type="submit" size="sm" disabled={loadingCep}>
                  <IconMapPin className="mr-1.5 h-4 w-4" />
                  {loadingCep ? "Buscando..." : "Buscar CEP"}
                </Button>
              </form>

              {!cepResult ? (
                <DataTableCard>
                  <EmptyState
                    icon={<IconMapPin className="h-5 w-5" />}
                    title="Nenhum CEP consultado"
                    description="Informe o CEP acima e clique em Buscar CEP para visualizar o endereço e coordenadas."
                  />
                </DataTableCard>
              ) : (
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
                    placeholder="Digite o DDD (2 dígitos)"
                    value={dddQuery}
                    onChange={(e) => setDddQuery(e.target.value)}
                    onClear={() => {
                      setDddQuery("");
                      setDddResult(null);
                    }}
                  />
                </div>
                <Button type="submit" size="sm" disabled={loadingDdd}>
                  <IconPhone className="mr-1.5 h-4 w-4" />
                  {loadingDdd ? "Buscando..." : "Consultar DDD"}
                </Button>
              </form>

              {!dddResult ? (
                <DataTableCard>
                  <EmptyState
                    icon={<IconPhone className="h-5 w-5" />}
                    title="Nenhum DDD consultado"
                    description="Informe o DDD acima e clique em Consultar DDD para listar a UF e os municípios atendidos."
                  />
                </DataTableCard>
              ) : (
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
                    <div className="text-[11px] text-muted-foreground leading-relaxed pt-1 border-t border-border/50">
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
                  placeholder="Digite o ano (4 dígitos)"
                  value={feriadoYear}
                  onChange={(e) => setFeriadoYear(e.target.value)}
                  onClear={() => {
                    setFeriadoYear("");
                    setFeriados([]);
                  }}
                />
                <Button type="submit" size="sm" disabled={loadingFeriados}>
                  <IconCalendarEvent className="mr-1.5 h-4 w-4" />
                  {loadingFeriados ? "Consultando..." : "Consultar Ano"}
                </Button>
                <ColumnSelector />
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

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Calculadora de Dias Úteis</CardTitle>
              <CardDescription className="text-xs">
                Calcula os dias úteis entre duas datas considerando feriados nacionais oficiais (máximo 366 dias).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <form
                onSubmit={handleCalcBusinessDays}
                className="flex flex-col sm:flex-row sm:items-end gap-3 max-w-2xl"
              >
                <div className="flex-1">
                  <label className="block text-[11px] font-medium text-muted-foreground mb-1">
                    Data inicial
                  </label>
                  <MaskedInput
                    mask="date"
                    value={bdStart}
                    onValueChange={(masked) => setBdStart(masked)}
                  />
                </div>
                <div className="flex-1">
                  <label className="block text-[11px] font-medium text-muted-foreground mb-1">
                    Data final
                  </label>
                  <MaskedInput
                    mask="date"
                    value={bdEnd}
                    onValueChange={(masked) => setBdEnd(masked)}
                  />
                </div>
                <Button type="submit" size="sm" disabled={loadingBd}>
                  <IconCalendarEvent className="mr-1.5 h-4 w-4" />
                  {loadingBd ? "Calculando..." : "Calcular Dias Úteis"}
                </Button>
              </form>

              {bdResult && (
                <div className="rounded-lg border border-border/60 bg-muted/40 p-3.5 space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">
                      {bdResult.total_dias_uteis} dia(s) útil(eis)
                    </span>
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {bdResult.data_inicial.split("-").reverse().join("/")} até{" "}
                      {bdResult.data_final.split("-").reverse().join("/")}
                    </span>
                  </div>
                  {bdResult.dias_uteis.length > 0 && (
                    <p className="text-[11px] font-mono text-muted-foreground leading-relaxed pt-2 border-t border-border/50">
                      {bdResult.dias_uteis
                        .map((d) => d.split("-").reverse().join("/"))
                        .join(" • ")}
                    </p>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* ===================================================================
          4. BANCOS & IBGE
         =================================================================== */}
      {activeSubTab === "bancos-ibge" && (
        <div className="space-y-5">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Catálogo de Bancos Brasileiros (COMPE & ISPB)
              </CardTitle>
              <CardDescription className="text-xs">
                Consulte instituições financeiras compensadas no Banco Central com logo e sede.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <form onSubmit={handleSearchBanks} className="flex items-center gap-2">
                <div className="flex-1">
                  <ClearableInput
                    placeholder="Digite o nome, código COMPE ou ISPB..."
                    value={bankQuery}
                    onChange={(e) => setBankQuery(e.target.value)}
                    onClear={() => {
                      setBankQuery("");
                      setBanks([]);
                    }}
                  />
                </div>
                <Button
                  type="submit"
                  size="sm"
                  disabled={loadingBanks}
                >
                  <IconSearch className="mr-1.5 h-4 w-4" />
                  {loadingBanks ? "Buscando..." : "Buscar"}
                </Button>
              </form>

              {banks.length === 0 ? (
                <DataTableCard>
                  <EmptyState
                    icon={<IconBuildingBank className="h-5 w-5" />}
                    title="Nenhum banco pesquisado"
                    description="Informe o nome, código COMPE ou ISPB acima e clique em Buscar."
                  />
                </DataTableCard>
              ) : (
                <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                  {banks.slice(0, 40).map((b, idx) => {
                    const showLogo = Boolean(b.logo_url) && !failedBankLogos[b.ispb];
                    return (
                      <div
                        key={`${b.ispb}-${idx}`}
                        className="flex items-center justify-between gap-3 px-3 py-2 text-xs"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded border border-border/60 bg-background">
                            {showLogo ? (
                              <img
                                src={b.logo_url || ""}
                                alt={b.name}
                                className="h-5 w-5 object-contain"
                                onError={() =>
                                  setFailedBankLogos((prev) => ({ ...prev, [b.ispb]: true }))
                                }
                              />
                            ) : (
                              <IconBuildingBank size={14} className="text-muted-foreground" />
                            )}
                          </div>
                          <div className="min-w-0">
                            <p className="font-medium text-foreground truncate">
                              {b.fullName || b.name}
                            </p>
                            <p className="text-[11px] font-mono text-muted-foreground truncate">
                              ISPB: {b.ispb || "—"}
                              {b.localizacao_sede ? ` • ${b.localizacao_sede}` : ""}
                            </p>
                          </div>
                        </div>
                        <span className="font-mono font-semibold text-foreground shrink-0 ml-2">
                          {b.code != null ? `Cód. ${String(b.code).padStart(3, "0")}` : "PIX"}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Municípios do IBGE por Unidade Federativa
                {municipios.length > 0 ? ` (${municipios.length})` : ""}
              </CardTitle>
              <CardDescription className="text-xs">
                Lista oficial de municípios e códigos IBGE de 7 dígitos por estado.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <form onSubmit={handleSearchMunicipios} className="flex items-center gap-2">
                <div className="flex-1">
                  <SearchableSelect
                    options={UF_OPTIONS}
                    value={selectedUf}
                    onChange={(nextUf) => {
                      setSelectedUf(nextUf);
                      if (!nextUf) {
                        setMunicipios([]);
                      }
                    }}
                    placeholder="Selecione a UF..."
                  />
                </div>
                <Button
                  type="submit"
                  size="sm"
                  disabled={loadingMunicipios}
                >
                  <IconSearch className="mr-1.5 h-4 w-4" />
                  {loadingMunicipios ? "Buscando..." : "Buscar"}
                </Button>
              </form>

              {municipios.length === 0 ? (
                <DataTableCard>
                  <EmptyState
                    icon={<IconMapPin className="h-5 w-5" />}
                    title="Nenhuma UF pesquisada"
                    description="Selecione uma Unidade Federativa acima e clique em Buscar para listar os municípios do IBGE."
                  />
                </DataTableCard>
              ) : (
                <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                  {municipios.slice(0, 100).map((m) => (
                    <div
                      key={m.codigo_ibge || m.nome}
                      className="flex items-center justify-between px-3 py-2 text-xs"
                    >
                      <span className="font-medium text-foreground">{m.nome}</span>
                      <span className="font-mono text-[11px] text-muted-foreground">
                        IBGE: {m.codigo_ibge}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Participantes PIX (BACEN)</CardTitle>
            <CardDescription className="text-xs">
              Consulte instituições participantes do arranjo PIX por nome, ISPB ou modalidade.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <form onSubmit={handleSearchPix} className="flex items-center gap-2 max-w-xl">
              <div className="flex-1">
                <ClearableInput
                  placeholder="Filtrar por nome, ISPB ou modalidade (vazio lista os primeiros 100)"
                  value={pixQuery}
                  onChange={(e) => setPixQuery(e.target.value)}
                  onClear={() => {
                    setPixQuery("");
                    setPixParticipants([]);
                  }}
                />
              </div>
              <Button type="submit" size="sm" disabled={loadingPix}>
                <IconSearch className="mr-1.5 h-4 w-4" />
                {loadingPix ? "Buscando..." : "Consultar PIX"}
              </Button>
            </form>

            {pixParticipants.length === 0 ? (
              <DataTableCard>
                <EmptyState
                  icon={<IconBuildingBank className="h-5 w-5" />}
                  title="Nenhum participante listado"
                  description="Clique em Consultar PIX para pesquisar na lista oficial de participantes do Banco Central."
                />
              </DataTableCard>
            ) : (
              <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                {pixParticipants.slice(0, 40).map((p, idx) => (
                  <div
                    key={`${p.ispb}-${idx}`}
                    className="flex items-center justify-between gap-3 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-foreground truncate">{p.nome}</p>
                      <p className="text-[11px] font-mono text-muted-foreground truncate">
                        ISPB: {p.ispb}
                        {p.modalidade_participacao ? ` • ${p.modalidade_participacao}` : ""}
                      </p>
                    </div>
                    <span className="text-[11px] font-medium text-muted-foreground shrink-0">
                      {p.tipo_participacao || "—"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
        </div>
      )}

      {/* ===================================================================
          5. TABELA FIPE (FLUXO 4 PASSOS + CÓDIGO DIRETO)
         =================================================================== */}
      {activeSubTab === "fipe" && (
        <div className="space-y-5">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">
                Consulta Guiada Tabela FIPE (Tipo → Marca → Modelo → Ano)
              </CardTitle>
              <CardDescription className="text-xs">
                Descubra automaticamente o código FIPE e o valor atualizado com fallback automático para Parallelum.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <select
                  value={fipeType}
                  onChange={(e) =>
                    setFipeType(e.target.value as "carros" | "motos" | "caminhoes")
                  }
                  className="h-9 rounded-md border border-input bg-background px-2.5 text-xs"
                >
                  <option value="carros">Carros</option>
                  <option value="motos">Motos</option>
                  <option value="caminhoes">Caminhões</option>
                </select>
                <SearchableSelect
                  options={fipeBrands.map((b) => ({ value: b.valor, label: b.nome }))}
                  value={fipeBrandCode}
                  onChange={(val) => void handleSelectFipeBrand(val)}
                  placeholder="Selecione a marca..."
                />
                <SearchableSelect
                  options={fipeModels.map((m) => ({
                    value: m.valor || m.modelo,
                    label: m.modelo,
                  }))}
                  value={fipeModelCode}
                  onChange={(val) => void handleSelectFipeModel(val)}
                  placeholder={fipeBrandCode ? "Selecione o modelo..." : "Escolha a marca primeiro"}
                />
                <SearchableSelect
                  options={fipeYears.map((y) => ({ value: y.valor, label: y.nome }))}
                  value={fipeYearCode}
                  onChange={(val) => void handleSelectFipeYear(val)}
                  placeholder={fipeModelCode ? "Selecione o ano..." : "Escolha o modelo primeiro"}
                />
              </div>

              {loadingFipe && (
                <p className="text-xs text-muted-foreground">Consultando Tabela FIPE...</p>
              )}

              {fipeDetail && (
                <div className="rounded-lg border border-border/60 bg-muted/40 p-4 space-y-2 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-sm font-semibold text-foreground">
                        {fipeDetail.marca} {fipeDetail.modelo}
                      </p>
                      <p className="text-[11px] font-mono text-muted-foreground">
                        Código FIPE: {fipeDetail.codigo_fipe} • Referência:{" "}
                        {fipeDetail.mes_referencia}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-base font-bold text-foreground font-mono">
                        {fipeDetail.valor}
                      </p>
                      <p className="text-[11px] text-muted-foreground">
                        Fonte: {fipeDetail.source === "parallelum" ? "Parallelum" : "BrasilAPI"}
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-4 pt-2 border-t border-border/50 text-[11px] text-muted-foreground">
                    <span>Ano Modelo: {fipeDetail.ano_modelo}</span>
                    <span>Combustível: {fipeDetail.combustivel}</span>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Consulta Direta por Código FIPE (Secundária)</CardTitle>
              <CardDescription className="text-xs">
                Quando a fonte oficial direta estiver indisponível, o cache local de consultas guiadas anteriores é reutilizado automaticamente.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <form onSubmit={handleLookupFipeByCode} className="flex items-center gap-2 max-w-md">
                <div className="flex-1">
                  <ClearableInput
                    placeholder="Ex.: 001267-0"
                    value={fipeCodeQuery}
                    onChange={(e) => setFipeCodeQuery(e.target.value)}
                    onClear={() => {
                      setFipeCodeQuery("");
                      setFipeCodeResults([]);
                    }}
                  />
                </div>
                <Button type="submit" size="sm" disabled={loadingFipe}>
                  <IconCar className="mr-1.5 h-4 w-4" />
                  Consultar Código
                </Button>
              </form>

              {fipeCodeResults.length > 0 && (
                <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                  {fipeCodeResults.map((item, idx) => (
                    <div
                      key={`${item.codigo_fipe}-${item.ano_modelo}-${idx}`}
                      className="flex items-center justify-between gap-3 px-3 py-2.5 text-xs"
                    >
                      <div className="min-w-0">
                        <p className="font-medium text-foreground truncate">
                          {item.marca} {item.modelo}
                        </p>
                        <p className="text-[11px] font-mono text-muted-foreground">
                          {item.codigo_fipe} • {item.ano_modelo} • {item.combustivel} •{" "}
                          {item.mes_referencia}
                        </p>
                      </div>
                      <span className="font-mono font-semibold text-foreground shrink-0">
                        {item.valor}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
};
export default BrasilApiView;
