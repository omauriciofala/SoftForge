import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBuildingBank,
  IconCash,
  IconCreditCard,
  IconEdit,
  IconPigMoney,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconTrendingUp,
  IconWallet,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export { FEATURE_META } from "./meta";

const ACCOUNT_TYPE_FILTER_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todos os tipos de conta" },
  { value: "checking", label: "Conta Corrente Bancária" },
  { value: "savings", label: "Poupança" },
  { value: "investment", label: "Investimento" },
  { value: "digital_wallet", label: "Carteira Digital" },
  { value: "cash", label: "Dinheiro / Caixa Físico" },
  { value: "credit_card", label: "Cartão de Crédito" },
];

const ACCOUNT_TYPE_OPTIONS: SearchableOption[] = [
  { value: "checking", label: "Conta Corrente Bancária" },
  { value: "savings", label: "Poupança" },
  { value: "investment", label: "Investimento" },
  { value: "digital_wallet", label: "Carteira Digital" },
  { value: "cash", label: "Dinheiro / Caixa Físico" },
  { value: "credit_card", label: "Cartão de Crédito" },
];

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const FinancasAccountsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [accounts, setAccounts] = useState<any[]>([]);
  const [metrics, setMetrics] = useState<any>({});
  const [banksCatalog, setBanksCatalog] = useState<SearchableOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [typeFilter, setTypeFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  // Modal/Form de Conta
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [accountType, setAccountType] = useState("checking");
  const [bankCode, setBankCode] = useState("");
  const [bankName, setBankName] = useState("");
  const [agency, setAgency] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [pixKey, setPixKey] = useState("");
  const [initialBalance, setInitialBalance] = useState("0,00");
  const [creditLimit, setCreditLimit] = useState("0,00");
  const [closingDay, setClosingDay] = useState("25");
  const [dueDay, setDueDay] = useState("5");
  const [isDefault, setIsDefault] = useState(false);
  const [observations, setObservations] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const fetchAccounts = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (typeFilter !== "all") params.set("account_type", typeFilter);
      if (searchQuery.trim()) params.set("q", searchQuery.trim());
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/accounts?${params.toString()}`
      );
      setAccounts(res.data?.rows || []);
      setMetrics(res.data?.metrics || {});
    } catch (err) {
      console.error("Erro ao carregar contas financeiras:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, typeFilter, searchQuery]);

  useEffect(() => {
    fetchAccounts();
  }, [fetchAccounts]);

  // Carrega catálogo de Bancos COMPE/ISPB via fatia BrasilAPI
  useEffect(() => {
    AXIOS_INSTANCE.get<Array<{ code?: number | null; name: string; fullName?: string | null }>>(
      "/api/v1/brasilapi/banks"
    )
      .then((res) => {
        const opts: SearchableOption[] = [
          { value: "", label: "Selecionar instituição (BrasilAPI COMPE)..." },
          ...(res.data || [])
            .filter((b) => b.name)
            .slice(0, 120)
            .map((b) => {
              const codeStr = b.code ? String(b.code).padStart(3, "0") : "ISP";
              return {
                value: `${codeStr}|${b.fullName || b.name}`,
                label: `${codeStr} - ${b.fullName || b.name}`,
              };
            }),
        ];
        setBanksCatalog(opts);
      })
      .catch(() => setBanksCatalog([]));
  }, []);

  const handleOpenCreate = () => {
    setEditingId(null);
    setName("");
    setAccountType("checking");
    setBankCode("");
    setBankName("");
    setAgency("");
    setAccountNumber("");
    setPixKey("");
    setInitialBalance("0,00");
    setCreditLimit("0,00");
    setClosingDay("25");
    setDueDay("5");
    setIsDefault(false);
    setObservations("");
    setShowForm(true);
  };

  const handleOpenEdit = (row: any) => {
    setEditingId(row.id);
    setName(row.name || "");
    setAccountType(row.account_type || "checking");
    setBankCode(row.bank_code || "");
    setBankName(row.bank_name || "");
    setAgency(row.agency || "");
    setAccountNumber(row.account_number || "");
    setPixKey(row.pix_key || "");
    setInitialBalance(formatBrl(row.initial_balance));
    setCreditLimit(formatBrl(row.credit_limit));
    setClosingDay(String(row.closing_day || 25));
    setDueDay(String(row.due_day || 5));
    setIsDefault(Boolean(row.is_default));
    setObservations(row.observations || "");
    setShowForm(true);
  };

  const handleSaveAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !name.trim()) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const initBal = parseFloat(initialBalance.replace(/\./g, "").replace(",", ".")) || 0;
      const credLim = parseFloat(creditLimit.replace(/\./g, "").replace(",", ".")) || 0;
      const body = {
        name: name.trim(),
        account_type: accountType,
        bank_code: bankCode || undefined,
        bank_name: bankName.trim() || undefined,
        agency: agency.trim() || undefined,
        account_number: accountNumber.trim() || undefined,
        pix_key: pixKey.trim() || undefined,
        initial_balance: initBal,
        credit_limit: credLim,
        closing_day: accountType === "credit_card" ? parseInt(closingDay, 10) || 25 : undefined,
        due_day: accountType === "credit_card" ? parseInt(dueDay, 10) || 5 : undefined,
        is_default: isDefault,
        observations: observations.trim() || undefined,
      };
      if (editingId) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/accounts/${editingId}`,
          body
        );
        setFeedback("Conta / Carteira atualizada com sucesso.");
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/accounts`,
          body
        );
        setFeedback("Nova Conta / Carteira cadastrada com sucesso.");
      }
      setShowForm(false);
      await fetchAccounts();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao salvar conta financeira.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteAccount = async (id: string) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/accounts/${id}`
      );
      setFeedback(res.data?.message || "Conta removida.");
      await fetchAccounts();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Não foi possível excluir a conta.");
    }
  };

  const selectedBankValue = useMemo(() => {
    if (!bankCode && !bankName) return "";
    const match = banksCatalog.find(
      (b) => b.value.startsWith(`${bankCode}|`) || b.label.includes(bankName)
    );
    return match ? match.value : "";
  }, [bankCode, bankName, banksCatalog]);

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Cadastros de Contas & Carteiras"
        subtitle="Caixa físico, contas correntes bancárias e cartões corporativos."
        primaryActionLabel="Nova Conta / Carteira"
        primaryActionIcon={<IconPlus className="h-4 w-4" />}
        onPrimaryAction={handleOpenCreate}
        actions={
          <Button variant="outline" size="sm" onClick={fetchAccounts} disabled={loading}>
            <IconRefresh className="mr-1.5 h-4 w-4" />
            Atualizar
          </Button>
        }
      />

      {feedback && (
        <div className="rounded-md border border-primary/30 bg-primary/5 px-4 py-2.5 text-xs font-medium text-foreground">
          {feedback}
        </div>
      )}

      {/* KPIs de Liquidez e Contas */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="border-primary/40 bg-primary/5">
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-primary font-semibold">
              Liquidez Imediata (Caixa + Bancos)
            </CardDescription>
            <CardTitle className="text-base font-mono text-primary">
              R$ {formatBrl(metrics.immediate_liquidity)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            {metrics.total_count || 0} conta(s) ativa(s)
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase">
              Contas Correntes ({metrics.checking_count || 0})
            </CardDescription>
            <CardTitle className="text-base font-mono">
              R$ {formatBrl(metrics.checking_balance)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Saldo bancário conciliado
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-emerald-600">
              Caixa Físico ({metrics.cash_count || 0})
            </CardDescription>
            <CardTitle className="text-base font-mono text-emerald-600">
              R$ {formatBrl(metrics.cash_balance)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Disponível em espécie
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-purple-600">
              Cartões de Crédito ({metrics.credit_card_count || 0})
            </CardDescription>
            <CardTitle className="text-base font-mono text-rose-600">
              Fatura: R$ {formatBrl(metrics.credit_card_open_invoice)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-[11px] text-muted-foreground">
            Limite Total: R$ {formatBrl(metrics.credit_card_limit)}
          </CardContent>
        </Card>
      </div>

      {/* Formulário de Criação/Edição */}
      {showForm && (
        <Card className="border-primary/40">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              {editingId ? "Editar Conta / Carteira" : "Nova Conta / Carteira Financeira"}
            </CardTitle>
            <CardDescription className="text-xs">
              Vincule ao catálogo oficial de bancos (COMPE/ISPB via BrasilAPI) e defina o saldo inicial.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveAccount} className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Nome da Conta / Carteira
                </label>
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex: Itaú Empresas Principal"
                  required
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Modalidade
                </label>
                <SearchableSelect
                  options={ACCOUNT_TYPE_OPTIONS}
                  value={accountType}
                  onChange={setAccountType}
                  placeholder="Modalidade"
                />
              </div>

              <div className="space-y-1 md:col-span-2">
                <label className="text-xs font-normal text-muted-foreground">
                  Instituição Bancária (Catálogo COMPE — BrasilAPI)
                </label>
                <SearchableSelect
                  options={banksCatalog}
                  value={selectedBankValue}
                  onChange={(val) => {
                    if (!val) {
                      setBankCode("");
                      return;
                    }
                    const [code, bName] = val.split("|");
                    setBankCode(code || "");
                    if (bName) setBankName(bName);
                  }}
                  placeholder="Buscar banco por código COMPE ou nome..."
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Nome do Banco / Instituição
                </label>
                <ClearableInput
                  value={bankName}
                  onChange={(e) => setBankName(e.target.value)}
                  onClear={() => setBankName("")}
                  placeholder="Ex: Banco Itaú Unibanco"
                />
              </div>

              {accountType !== "credit_card" ? (
                <>
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Agência</label>
                    <ClearableInput
                      value={agency}
                      onChange={(e) => setAgency(e.target.value)}
                      onClear={() => setAgency("")}
                      placeholder="0001"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Número da Conta
                    </label>
                    <ClearableInput
                      value={accountNumber}
                      onChange={(e) => setAccountNumber(e.target.value)}
                      onClear={() => setAccountNumber("")}
                      placeholder="12345-6"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">Chave PIX</label>
                    <ClearableInput
                      value={pixKey}
                      onChange={(e) => setPixKey(e.target.value)}
                      onClear={() => setPixKey("")}
                      placeholder="CNPJ, E-mail ou Aleatória"
                    />
                  </div>
                </>
              ) : (
                <>
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Limite do Cartão (R$)
                    </label>
                    <ClearableInput
                      value={creditLimit}
                      onChange={(e) => setCreditLimit(e.target.value)}
                      onClear={() => setCreditLimit("0,00")}
                      placeholder="15.000,00"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Dia de Fechamento
                    </label>
                    <ClearableInput
                      value={closingDay}
                      onChange={(e) => setClosingDay(e.target.value)}
                      onClear={() => setClosingDay("25")}
                      placeholder="25"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Dia de Vencimento
                    </label>
                    <ClearableInput
                      value={dueDay}
                      onChange={(e) => setDueDay(e.target.value)}
                      onClear={() => setDueDay("5")}
                      placeholder="5"
                    />
                  </div>
                </>
              )}

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Saldo Inicial (R$)
                </label>
                <ClearableInput
                  value={initialBalance}
                  onChange={(e) => setInitialBalance(e.target.value)}
                  onClear={() => setInitialBalance("0,00")}
                  placeholder="0,00"
                />
              </div>

              <div className="space-y-1 md:col-span-2">
                <label className="text-xs font-normal text-muted-foreground">Observações</label>
                <ClearableInput
                  value={observations}
                  onChange={(e) => setObservations(e.target.value)}
                  onClear={() => setObservations("")}
                  placeholder="Observações internas da conta..."
                />
              </div>

              <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
                <span className="text-xs font-medium text-foreground">Conta Padrão</span>
                <Switch checked={isDefault} onCheckedChange={setIsDefault} />
              </div>

              <div className="md:col-span-4 flex items-center justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowForm(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting}>
                  {submitting ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar por nome, banco, agência, conta ou PIX..."
        leftSlot={
          <div className="w-60">
            <SearchableSelect
              options={ACCOUNT_TYPE_FILTER_OPTIONS}
              value={typeFilter}
              onChange={setTypeFilter}
              placeholder="Tipo de Conta"
            />
          </div>
        }
      />

      <DataTableCard>
        {accounts.length === 0 ? (
          <EmptyState
            icon={<IconBuildingBank className="h-5 w-5" />}
            title="Nenhuma conta ou carteira encontrada"
            description="Cadastre suas contas bancárias, caixas físicos e cartões corporativos."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold whitespace-nowrap">Conta / Carteira</th>
                  <th className="px-4 py-3 font-semibold whitespace-nowrap">Modalidade</th>
                  <th className="px-4 py-3 font-semibold whitespace-nowrap">Dados Bancários / PIX</th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap">Saldo Inicial</th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap">Saldo Atual</th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap">Saldo Projetado</th>
                  <th className="px-4 py-3 text-right font-semibold whitespace-nowrap">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {accounts.map((acc) => (
                  <tr key={acc.id} className="hover:bg-muted/30">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <span
                          className="h-3 w-3 rounded-full shrink-0"
                          style={{ backgroundColor: acc.color || "#06064D" }}
                        />
                        <div>
                          <div className="font-semibold text-foreground">
                            {acc.name}
                            {acc.is_default ? " (Padrão)" : ""}
                          </div>
                          {acc.observations && (
                            <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                              {acc.observations}
                            </div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5">
                        {acc.account_type === "cash" ? (
                          <IconCash className="h-3.5 w-3.5 text-emerald-600" />
                        ) : acc.account_type === "credit_card" ? (
                          <IconCreditCard className="h-3.5 w-3.5 text-purple-600" />
                        ) : acc.account_type === "savings" ? (
                          <IconPigMoney className="h-3.5 w-3.5 text-sky-600" />
                        ) : acc.account_type === "investment" ? (
                          <IconTrendingUp className="h-3.5 w-3.5 text-amber-600" />
                        ) : acc.account_type === "digital_wallet" ? (
                          <IconWallet className="h-3.5 w-3.5 text-indigo-600" />
                        ) : (
                          <IconBuildingBank className="h-3.5 w-3.5 text-sky-600" />
                        )}
                        {acc.account_type_label}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">
                      <div>
                        {acc.bank_code ? `[${acc.bank_code}] ` : ""}
                        {acc.bank_name || "--"}
                      </div>
                      {(acc.agency || acc.account_number) && (
                        <div className="font-mono text-[10px]">
                          Ag: {acc.agency || "--"} • CC: {acc.account_number || "--"}
                        </div>
                      )}
                      {acc.pix_key && (
                        <div className="font-mono text-[10px] text-primary">
                          PIX: {acc.pix_key}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-muted-foreground whitespace-nowrap tabular-nums">
                      R$ {formatBrl(acc.initial_balance)}
                    </td>
                    <td
                      className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap tabular-nums ${
                        acc.current_balance >= 0 ? "text-foreground" : "text-rose-600"
                      }`}
                    >
                      R$ {formatBrl(acc.current_balance)}
                    </td>
                    <td
                      className={`px-4 py-3 text-right font-mono font-semibold whitespace-nowrap tabular-nums ${
                        acc.projected_balance >= 0 ? "text-emerald-600" : "text-rose-600"
                      }`}
                    >
                      R$ {formatBrl(acc.projected_balance)}
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <ActionMenu align="right" title={`Ações de ${acc.name}`}>
                        <ActionMenuItem
                          icon={<IconEdit className="h-4 w-4" />}
                          onClick={() => handleOpenEdit(acc)}
                        >
                          Editar Conta
                        </ActionMenuItem>
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          icon={<IconTrash className="h-4 w-4" />}
                          variant="danger"
                          onClick={() => handleDeleteAccount(acc.id)}
                        >
                          Excluir Conta
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    </div>
  );
};

export default FinancasAccountsView;
