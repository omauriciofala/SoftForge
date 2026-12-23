import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  IconCash,
  IconEdit,
  IconPaperclip,
  IconPlus,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { AXIOS_INSTANCE } from "@/lib/api-client";

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function formatDateBr(iso?: string | null): string {
  if (!iso) return "--";
  const parts = String(iso).slice(0, 10).split("-");
  if (parts.length !== 3) return String(iso);
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function todayBrDate(): string {
  return formatDateBr(new Date().toISOString().slice(0, 10));
}

function brDateToIso(br: string): string {
  const parts = String(br || "").trim().split("/");
  if (parts.length === 3 && parts[2].length === 4) {
    return `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`;
  }
  return new Date().toISOString().slice(0, 10);
}

function parseBrlNumber(raw: string): number {
  const clean = String(raw || "").trim();
  if (!clean) return 0;
  if (clean.includes(",")) {
    return parseFloat(clean.replace(/\./g, "").replace(",", ".")) || 0;
  }
  return parseFloat(clean) || 0;
}

function statusLabel(status: string, isPayable: boolean): string {
  if (status === "paid") return isPayable ? "Pago" : "Recebido";
  if (status === "partial") return "Parcial";
  if (status === "cancelled") return "Cancelado";
  return "Em aberto";
}

function statusTextClass(status: string): string {
  if (status === "paid") return "text-emerald-600 dark:text-emerald-400";
  if (status === "partial") return "text-sky-600 dark:text-sky-400";
  if (status === "cancelled") return "text-muted-foreground";
  return "text-amber-600 dark:text-amber-400";
}

export interface FinancasTitleSettlementsTabProps {
  workspaceId: string;
  entry: any;
  accounts: any[];
  paymentMethods: any[];
  initialEditingSettlementId?: string | null;
  onChanged: () => Promise<void> | void;
  onOpenAttachments?: () => void;
}

export const FinancasTitleSettlementsTab: React.FC<FinancasTitleSettlementsTabProps> = ({
  workspaceId,
  entry,
  accounts,
  paymentMethods,
  initialEditingSettlementId,
  onChanged,
  onOpenAttachments,
}) => {
  const isPayable = entry?.entry_type !== "receivable";
  const settlements: any[] = useMemo(
    () => (Array.isArray(entry?.settlements) ? entry.settlements : []),
    [entry?.settlements]
  );

  const [panelMode, setPanelMode] = useState<"closed" | "create" | "edit">("closed");
  const [editingSettlementId, setEditingSettlementId] = useState<string | null>(null);
  const [accountId, setAccountId] = useState("");
  const [paymentMethodId, setPaymentMethodId] = useState("");
  const [settlementDate, setSettlementDate] = useState(() => todayBrDate());
  const [principalAmount, setPrincipalAmount] = useState("");
  const [interestAmount, setInterestAmount] = useState("0,00");
  const [discountAmount, setDiscountAmount] = useState("0,00");
  const [feeAmount, setFeeAmount] = useState("0,00");
  const [documentRef, setDocumentRef] = useState("");
  const [observations, setObservations] = useState("");
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  const autoOpenedRef = useRef<string | null>(null);

  const accountOptions: SearchableOption[] = useMemo(
    () =>
      (accounts || []).map((a: any) => ({
        value: String(a.id),
        label: a.account_type_label ? `${a.name} (${a.account_type_label})` : String(a.name),
      })),
    [accounts]
  );

  const paymentMethodOptions: SearchableOption[] = useMemo(
    () => [
      { value: "", label: "Não informada" },
      ...(paymentMethods || []).map((pm: any) => ({
        value: String(pm.id),
        label: String(pm.name),
      })),
    ],
    [paymentMethods]
  );

  const openCreateForm = () => {
    setErrorMsg(null);
    setFeedbackMsg(null);
    setEditingSettlementId(null);
    const defaultAcc =
      entry?.account_id || accounts.find((a: any) => a.is_default)?.id || accounts[0]?.id || "";
    setAccountId(defaultAcc ? String(defaultAcc) : "");
    setPaymentMethodId(
      entry?.payment_method_id
        ? String(entry.payment_method_id)
        : paymentMethods[0]?.id
          ? String(paymentMethods[0].id)
          : ""
    );
    setSettlementDate(todayBrDate());
    setPrincipalAmount(formatBrl(entry?.balance_amount));
    setInterestAmount("0,00");
    setDiscountAmount("0,00");
    setFeeAmount("0,00");
    setDocumentRef(entry?.document_number || "");
    setObservations("");
    setPanelMode("create");
  };

  const openEditForm = (s: any) => {
    setErrorMsg(null);
    setFeedbackMsg(null);
    setEditingSettlementId(String(s.id));
    setAccountId(s.account_id ? String(s.account_id) : "");
    setPaymentMethodId(s.payment_method_id ? String(s.payment_method_id) : "");
    setSettlementDate(s.settlement_date ? formatDateBr(s.settlement_date) : todayBrDate());
    setPrincipalAmount(formatBrl(s.principal_amount));
    setInterestAmount(formatBrl(s.interest_amount));
    setDiscountAmount(formatBrl(s.discount_amount));
    setFeeAmount(formatBrl(s.fee_amount));
    setDocumentRef(s.document_ref || "");
    setObservations(s.observations || "");
    setPanelMode("edit");
  };

  useEffect(() => {
    if (!initialEditingSettlementId) {
      autoOpenedRef.current = null;
      return;
    }
    if (autoOpenedRef.current === initialEditingSettlementId) return;
    const match = settlements.find((s) => String(s.id) === String(initialEditingSettlementId));
    if (match) {
      autoOpenedRef.current = initialEditingSettlementId;
      openEditForm(match);
    }
  }, [initialEditingSettlementId, settlements]);

  const netPreview = useMemo(() => {
    const p = parseBrlNumber(principalAmount);
    const i = Math.max(0, parseBrlNumber(interestAmount));
    const d = Math.max(0, parseBrlNumber(discountAmount));
    const f = Math.max(0, parseBrlNumber(feeAmount));
    return Math.max(0, Number((isPayable ? p + i + f - d : p + i - d - f).toFixed(2)));
  }, [principalAmount, interestAmount, discountAmount, feeAmount, isPayable]);

  const handleClosePanel = () => {
    if (saving) return;
    setPanelMode("closed");
    setEditingSettlementId(null);
    setErrorMsg(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !entry?.id) return;
    setErrorMsg(null);
    setFeedbackMsg(null);

    if (!accountId) {
      setErrorMsg("Selecione a conta / carteira da movimentação.");
      return;
    }
    const principal = parseBrlNumber(principalAmount);
    if (principal <= 0) {
      setErrorMsg("Informe um valor amortizado maior que zero.");
      return;
    }

    const payload = {
      account_id: accountId,
      payment_method_id: paymentMethodId || null,
      settlement_date: brDateToIso(settlementDate),
      principal_amount: principal,
      interest_amount: Math.max(0, parseBrlNumber(interestAmount)),
      discount_amount: Math.max(0, parseBrlNumber(discountAmount)),
      fee_amount: Math.max(0, parseBrlNumber(feeAmount)),
      document_ref: documentRef.trim() || null,
      observations: observations.trim() || null,
    };

    setSaving(true);
    try {
      if (panelMode === "edit" && editingSettlementId) {
        const res = await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${workspaceId}/financas/settlements/${editingSettlementId}`,
          payload
        );
        setFeedbackMsg(res.data?.message || "Lançamento atualizado com sucesso.");
      } else {
        const res = await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/financas/entries/${entry.id}/settlements`,
          payload
        );
        setFeedbackMsg(res.data?.message || "Baixa registrada com sucesso.");
      }
      setPanelMode("closed");
      setEditingSettlementId(null);
      await onChanged();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao salvar lançamento."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleReverse = async (s: any) => {
    if (!workspaceId) return;
    if (
      !window.confirm(
        `Deseja estornar a baixa de ${formatDateBr(s.settlement_date)} (R$ ${formatBrl(s.net_amount)})?`
      )
    ) {
      return;
    }
    setErrorMsg(null);
    setFeedbackMsg(null);
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/financas/settlements/${s.id}`
      );
      if (editingSettlementId === String(s.id)) {
        setPanelMode("closed");
        setEditingSettlementId(null);
      }
      setFeedbackMsg(res.data?.message || "Baixa estornada com sucesso.");
      await onChanged();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao estornar baixa."
      );
    }
  };

  const canRegisterNew =
    Number(entry?.balance_amount || 0) > 0.009 && entry?.status !== "cancelled";

  return (
    <div className="space-y-4">
      {/* Resumo Financeiro do Título */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">Valor Original</div>
          <div className="mt-1 font-mono text-sm font-bold text-foreground tabular-nums">
            R$ {formatBrl(entry?.original_amount)}
          </div>
        </div>
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">Total Baixado</div>
          <div className="mt-1 font-mono text-sm font-bold text-emerald-600 dark:text-emerald-400 tabular-nums">
            R$ {formatBrl(entry?.paid_amount)}
          </div>
        </div>
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">Saldo em Aberto</div>
          <div
            className={`mt-1 font-mono text-sm font-bold tabular-nums ${
              Number(entry?.balance_amount || 0) > 0
                ? "text-amber-600 dark:text-amber-400"
                : "text-muted-foreground"
            }`}
          >
            R$ {formatBrl(entry?.balance_amount)}
          </div>
        </div>
        <div className="rounded-lg border border-border bg-card px-4 py-3">
          <div className="text-[11px] font-medium text-muted-foreground">Situação</div>
          <div className={`mt-1 text-sm font-bold ${statusTextClass(entry?.status)}`}>
            {statusLabel(entry?.status, isPayable)}
          </div>
        </div>
      </div>

      {feedbackMsg && (
        <div
          role="status"
          className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs font-medium text-emerald-700 dark:text-emerald-300"
        >
          {feedbackMsg}
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
        >
          {errorMsg}
        </div>
      )}

      {/* Barra de Ações da Aba */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {canRegisterNew && (
            <Button
              type="button"
              size="sm"
              onClick={openCreateForm}
              className="gap-1.5"
            >
              <IconPlus size={14} />
              <span>Novo Lançamento</span>
            </Button>
          )}
          {onOpenAttachments && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onOpenAttachments}
              className="gap-1.5"
            >
              <IconPaperclip size={14} />
              <span>Comprovantes</span>
            </Button>
          )}
        </div>
        <ColumnSelector tableKey="financas_title_settlements" />
      </div>

      {/* Painel / Formulário Inline Expansível (Nova Baixa ou Edição) */}
      {panelMode !== "closed" && (
        <form
          data-testid="title-settlement-inline-form"
          onSubmit={handleSubmit}
          className="rounded-lg border border-primary/30 bg-muted/20 p-4 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2">
            <h4 className="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground">
              <IconCash size={14} className="text-primary" />
              <span>
                {panelMode === "edit" ? "Editar lançamento" : "Registrar nova baixa"}
              </span>
            </h4>
            <div className="text-xs text-muted-foreground">
              Líquido no caixa:{" "}
              <strong className="font-mono text-foreground">R$ {formatBrl(netPreview)}</strong>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Conta / Carteira
              </label>
              <SearchableSelect
                options={accountOptions}
                value={accountId}
                onChange={setAccountId}
                placeholder="Selecione a conta..."
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Forma de Pagamento
              </label>
              <SearchableSelect
                options={paymentMethodOptions}
                value={paymentMethodId}
                onChange={setPaymentMethodId}
                placeholder="Não informada"
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="title-settle-date-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Data da Baixa
              </label>
              <MaskedInput
                id="title-settle-date-input"
                mask="date"
                value={settlementDate}
                onChange={(e) => setSettlementDate(e.target.value)}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="space-y-1">
              <label
                htmlFor="title-settle-principal-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Valor Amortizado (R$)
              </label>
              <ClearableInput
                id="title-settle-principal-input"
                inputMode="decimal"
                value={principalAmount}
                onChange={(e) => setPrincipalAmount(e.target.value)}
                onClear={() => setPrincipalAmount("")}
                required
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="title-settle-interest-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Juros / Multa (+)
              </label>
              <ClearableInput
                id="title-settle-interest-input"
                inputMode="decimal"
                value={interestAmount}
                onChange={(e) => setInterestAmount(e.target.value)}
                onClear={() => setInterestAmount("0,00")}
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="title-settle-discount-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Desconto (-)
              </label>
              <ClearableInput
                id="title-settle-discount-input"
                inputMode="decimal"
                value={discountAmount}
                onChange={(e) => setDiscountAmount(e.target.value)}
                onClear={() => setDiscountAmount("0,00")}
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="title-settle-fee-input"
                className="text-xs font-normal text-muted-foreground"
              >
                {isPayable ? "Taxa / Tarifa (+)" : "Taxa / Tarifa (-)"}
              </label>
              <ClearableInput
                id="title-settle-fee-input"
                inputMode="decimal"
                value={feeAmount}
                onChange={(e) => setFeeAmount(e.target.value)}
                onClear={() => setFeeAmount("0,00")}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label
                htmlFor="title-settle-doc-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Documento / Comprovante
              </label>
              <ClearableInput
                id="title-settle-doc-input"
                value={documentRef}
                onChange={(e) => setDocumentRef(e.target.value)}
                onClear={() => setDocumentRef("")}
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="title-settle-obs-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Observações
              </label>
              <ClearableInput
                id="title-settle-obs-input"
                value={observations}
                onChange={(e) => setObservations(e.target.value)}
                onClear={() => setObservations("")}
                placeholder="Detalhes desta baixa..."
              />
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={saving}
              onClick={handleClosePanel}
            >
              Cancelar
            </Button>
            <Button type="submit" size="sm" disabled={saving}>
              {saving ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </form>
      )}

      {/* Grid de Baixas Vinculadas ao Título */}
      <DataTableCard tableKey="financas_title_settlements">
        {settlements.length === 0 ? (
          <EmptyState
            icon={<IconCash className="h-5 w-5" />}
            title="Nenhum lançamento registrado neste título"
            description="Clique em + Novo Lançamento para registrar uma baixa parcial ou total."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap w-px">Data</th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">Conta</th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">
                    Forma de Pagamento
                  </th>
                  <th className="px-3 py-2.5 text-right font-semibold whitespace-nowrap w-px">
                    Amortizado
                  </th>
                  <th className="px-3 py-2.5 text-right font-semibold whitespace-nowrap w-px">
                    Juros / Desc. / Taxa
                  </th>
                  <th className="px-3 py-2.5 text-right font-semibold whitespace-nowrap w-px">
                    Líquido
                  </th>
                  <th className="px-3 py-2.5 font-semibold whitespace-nowrap">
                    Documento / Obs.
                  </th>
                  <th className="px-3 py-2.5 text-right font-semibold whitespace-nowrap w-px">
                    Ações
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {settlements.map((s) => {
                  const adjParts: string[] = [];
                  if (Number(s.interest_amount || 0) > 0) {
                    adjParts.push(`+Juros R$ ${formatBrl(s.interest_amount)}`);
                  }
                  if (Number(s.discount_amount || 0) > 0) {
                    adjParts.push(`-Desc R$ ${formatBrl(s.discount_amount)}`);
                  }
                  if (Number(s.fee_amount || 0) > 0) {
                    adjParts.push(`Taxa R$ ${formatBrl(s.fee_amount)}`);
                  }
                  const docObs = [s.document_ref, s.observations].filter(Boolean).join(" • ");
                  return (
                    <tr key={s.id} className="hover:bg-muted/30">
                      <td className="px-3 py-2.5 font-mono whitespace-nowrap w-px">
                        {formatDateBr(s.settlement_date)}
                      </td>
                      <td className="px-3 py-2.5 font-medium text-foreground">
                        {s.account_name || "—"}
                      </td>
                      <td className="px-3 py-2.5 text-muted-foreground">
                        {s.payment_method_name || "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap w-px tabular-nums">
                        R$ {formatBrl(s.principal_amount)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-[11px] text-muted-foreground whitespace-nowrap w-px tabular-nums">
                        {adjParts.length > 0 ? adjParts.join(" · ") : "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono font-semibold text-foreground whitespace-nowrap w-px tabular-nums">
                        R$ {formatBrl(s.net_amount)}
                      </td>
                      <td className="px-3 py-2.5 text-muted-foreground max-w-[240px] truncate" title={docObs || undefined}>
                        {docObs || "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right whitespace-nowrap w-px">
                        <ActionMenu align="right" title="Ações do lançamento">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openEditForm(s)}
                          >
                            Editar
                          </ActionMenuItem>
                          {onOpenAttachments && (
                            <ActionMenuItem
                              icon={<IconPaperclip size={14} />}
                              onClick={onOpenAttachments}
                            >
                              Comprovantes
                            </ActionMenuItem>
                          )}
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => void handleReverse(s)}
                          >
                            Estornar
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    </div>
  );
};
