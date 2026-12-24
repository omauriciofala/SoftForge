import React, { useCallback, useEffect, useState } from "react";
import {
  IconBuildingBank,
  IconCheck,
  IconCopy,
  IconEdit,
  IconPlus,
  IconQrcode,
  IconSend,
  IconStarFilled,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { normalizeUppercaseText } from "@/lib/text";
import {
  BANK_ACCOUNT_TYPE_OPTIONS,
  type BankAccountType,
  PIX_KEY_TYPE_OPTIONS,
  type PessoasFinancialAccount,
  type PessoasFinancialAccountPayload,
  type PixKeyType,
  createPersonFinancialAccount,
  deletePersonFinancialAccount,
  listPersonFinancialAccounts,
  updatePersonFinancialAccount,
} from "../pessoasApi";

export interface PersonFinancialAccountsSectionProps {
  workspaceId: string;
  personId: string;
  canEdit?: boolean;
  onInsertIntoChat?: (formattedText: string) => void;
  onChanged?: () => void;
}

interface AccountFormState {
  label: string;
  pix_key_type: string;
  pix_key: string;
  bank_code: string;
  bank_name: string;
  agency: string;
  account_number: string;
  account_type: string;
  holder_name: string;
  holder_document: string;
  is_default: boolean;
  notes: string;
}

function emptyAccountForm(): AccountFormState {
  return {
    label: "",
    pix_key_type: "cpf",
    pix_key: "",
    bank_code: "",
    bank_name: "",
    agency: "",
    account_number: "",
    account_type: "checking",
    holder_name: "",
    holder_document: "",
    is_default: false,
    notes: "",
  };
}

function accountToForm(acc: PessoasFinancialAccount): AccountFormState {
  return {
    label: acc.label || "",
    pix_key_type: acc.pix_key_type || "cpf",
    pix_key: acc.pix_key || "",
    bank_code: acc.bank_code || "",
    bank_name: acc.bank_name || "",
    agency: acc.agency || "",
    account_number: acc.account_number || "",
    account_type: acc.account_type || "checking",
    holder_name: acc.holder_name || "",
    holder_document: acc.holder_document || "",
    is_default: Boolean(acc.is_default),
    notes: acc.notes || "",
  };
}

function getPixKeyTypeLabel(t?: string | null): string {
  return PIX_KEY_TYPE_OPTIONS.find((o) => o.value === t)?.label || "Chave PIX";
}

function getAccountTypeLabel(t?: string | null): string {
  return BANK_ACCOUNT_TYPE_OPTIONS.find((o) => o.value === t)?.label || "Conta";
}

export function formatFinancialAccountForChat(acc: PessoasFinancialAccount): string {
  const lines: string[] = [];
  if (acc.label) {
    lines.push(`*Dados para pagamento (${acc.label}):*`);
  } else {
    lines.push("*Dados para pagamento:*");
  }
  if (acc.pix_key) {
    lines.push(`• Chave PIX (${getPixKeyTypeLabel(acc.pix_key_type)}): ${acc.pix_key}`);
  }
  if (acc.bank_name && acc.account_number) {
    const bankParts = [
      acc.bank_code ? `${acc.bank_code} - ${acc.bank_name}` : acc.bank_name,
      acc.agency ? `Ag: ${acc.agency}` : null,
      `Conta: ${acc.account_number} (${getAccountTypeLabel(acc.account_type)})`,
    ].filter(Boolean);
    lines.push(`• ${bankParts.join(" | ")}`);
  }
  if (acc.holder_name) {
    lines.push(
      acc.holder_document
        ? `• Titular: ${acc.holder_name} (${acc.holder_document})`
        : `• Titular: ${acc.holder_name}`
    );
  }
  return lines.join("\n");
}

function extractErrMsg(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null) {
    const detail = (
      err as { response?: { data?: { detail?: unknown; message?: unknown } } }
    ).response?.data;
    if (typeof detail?.detail === "string" && detail.detail.trim()) return detail.detail;
    if (typeof detail?.message === "string" && detail.message.trim()) return detail.message;
  }
  return fallback;
}

export const PersonFinancialAccountsSection: React.FC<
  PersonFinancialAccountsSectionProps
> = ({ workspaceId, personId, canEdit = true, onInsertIntoChat, onChanged }) => {
  const [accounts, setAccounts] = useState<PessoasFinancialAccount[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const [formOpen, setFormOpen] = useState<boolean>(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<AccountFormState>(emptyAccountForm);
  const [saving, setSaving] = useState<boolean>(false);

  const loadAccounts = useCallback(async () => {
    if (!workspaceId || !personId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const list = await listPersonFinancialAccounts(workspaceId, personId);
      setAccounts(list);
    } catch (err) {
      setErrorMsg(extractErrMsg(err, "Não foi possível carregar as contas financeiras."));
    } finally {
      setLoading(false);
    }
  }, [workspaceId, personId]);

  useEffect(() => {
    void loadAccounts();
  }, [loadAccounts]);

  const handleOpenNew = () => {
    setEditingId(null);
    setForm({ ...emptyAccountForm(), is_default: accounts.length === 0 });
    setErrorMsg(null);
    setFormOpen(true);
  };

  const handleOpenEdit = (acc: PessoasFinancialAccount) => {
    setEditingId(acc.id);
    setForm(accountToForm(acc));
    setErrorMsg(null);
    setFormOpen(true);
  };

  const handleCancelForm = () => {
    setFormOpen(false);
    setEditingId(null);
    setErrorMsg(null);
  };

  const handleSave = async () => {
    const hasPix = Boolean(form.pix_key.trim());
    const hasBank = Boolean(form.bank_name.trim() && form.account_number.trim());
    if (!hasPix && !hasBank) {
      setErrorMsg("Informe uma Chave PIX ou Banco e Número da Conta.");
      return;
    }

    const payload: PessoasFinancialAccountPayload = {
      label: normalizeUppercaseText(form.label) || null,
      pix_key_type: hasPix ? (form.pix_key_type as PixKeyType) : null,
      pix_key: form.pix_key.trim() || null,
      bank_code: form.bank_code.trim() || null,
      bank_name: normalizeUppercaseText(form.bank_name) || null,
      agency: form.agency.trim() || null,
      account_number: form.account_number.trim() || null,
      account_type: hasBank ? (form.account_type as BankAccountType) : null,
      holder_name: normalizeUppercaseText(form.holder_name) || null,
      holder_document: form.holder_document.trim() || null,
      is_default: form.is_default,
      notes: form.notes.trim() || null,
    };

    setSaving(true);
    setErrorMsg(null);
    try {
      if (editingId) {
        await updatePersonFinancialAccount(workspaceId, personId, editingId, payload);
      } else {
        await createPersonFinancialAccount(workspaceId, personId, payload);
      }
      setFormOpen(false);
      setEditingId(null);
      await loadAccounts();
      onChanged?.();
    } catch (err) {
      setErrorMsg(extractErrMsg(err, "Erro ao salvar dados bancários / chave PIX."));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (accountId: string) => {
    setErrorMsg(null);
    try {
      await deletePersonFinancialAccount(workspaceId, personId, accountId);
      setConfirmDeleteId(null);
      await loadAccounts();
      onChanged?.();
    } catch (err) {
      setErrorMsg(extractErrMsg(err, "Erro ao excluir conta."));
    }
  };

  const handleCopy = async (acc: PessoasFinancialAccount) => {
    const targetText = acc.pix_key || formatFinancialAccountForChat(acc);
    try {
      await navigator.clipboard.writeText(targetText);
      setCopiedId(acc.id);
      window.setTimeout(() => {
        setCopiedId((curr) => (curr === acc.id ? null : curr));
      }, 1800);
    } catch {
      // ignore clipboard errors in headless environments
    }
  };

  return (
    <div className="space-y-3" data-testid="person-financial-accounts-section">
      <div className="flex items-center justify-between gap-2">
        <div className="text-xs text-muted-foreground">
          {accounts.length === 0
            ? "Nenhuma chave PIX ou conta bancária cadastrada."
            : `${accounts.length} registro(s) financeiro(s) vinculado(s)`}
        </div>
        {canEdit && !formOpen && (
          <Button
            type="button"
            size="sm"
            onClick={handleOpenNew}
            data-testid="fin-acc-add-btn"
            className="h-8 gap-1.5 text-xs"
          >
            <IconPlus size={14} />
            <span>Adicionar</span>
          </Button>
        )}
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
        >
          {errorMsg}
        </div>
      )}

      {formOpen && (
        <div
          data-testid="fin-acc-form"
          className="rounded-xl border border-border bg-card p-4 space-y-3 shadow-2xs"
        >
          <div className="flex items-center justify-between border-b border-border pb-2">
            <span className="text-xs font-bold text-foreground">
              {editingId ? "Editar Chave PIX / Conta Bancária" : "Nova Chave PIX / Conta Bancária"}
            </span>
            <button
              type="button"
              onClick={handleCancelForm}
              className="text-muted-foreground hover:text-foreground"
              aria-label="Cancelar edição de conta"
            >
              <IconX size={14} />
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Apelido / Rótulo
              </label>
              <ClearableInput
                uppercase
                value={form.label}
                onChange={(e) => setForm((p) => ({ ...p, label: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, label: "" }))}
                placeholder="Ex: PIX Principal, Itaú Matriz"
              />
            </div>

            <div className="flex items-end pb-1.5">
              <Switch
                checked={form.is_default}
                onCheckedChange={(checked) => setForm((p) => ({ ...p, is_default: checked }))}
                label="Marcar como Principal"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Tipo de Chave PIX
              </label>
              <SearchableSelect
                options={PIX_KEY_TYPE_OPTIONS}
                value={form.pix_key_type}
                onChange={(val) => setForm((p) => ({ ...p, pix_key_type: val || "cpf" }))}
                clearable={false}
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Chave PIX
              </label>
              <ClearableInput
                value={form.pix_key}
                onChange={(e) => setForm((p) => ({ ...p, pix_key: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, pix_key: "" }))}
                placeholder="CPF, CNPJ, E-mail, Telefone ou EVP"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Código do Banco
              </label>
              <ClearableInput
                value={form.bank_code}
                onChange={(e) => setForm((p) => ({ ...p, bank_code: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, bank_code: "" }))}
                placeholder="Ex: 341, 001, 260"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Nome do Banco
              </label>
              <ClearableInput
                uppercase
                value={form.bank_name}
                onChange={(e) => setForm((p) => ({ ...p, bank_name: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, bank_name: "" }))}
                placeholder="Ex: Itaú, Banco do Brasil, Nubank"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Agência
              </label>
              <ClearableInput
                value={form.agency}
                onChange={(e) => setForm((p) => ({ ...p, agency: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, agency: "" }))}
                placeholder="Ex: 0001"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Número da Conta
              </label>
              <ClearableInput
                value={form.account_number}
                onChange={(e) => setForm((p) => ({ ...p, account_number: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, account_number: "" }))}
                placeholder="Ex: 12345-6"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Tipo da Conta
              </label>
              <SearchableSelect
                options={BANK_ACCOUNT_TYPE_OPTIONS}
                value={form.account_type}
                onChange={(val) => setForm((p) => ({ ...p, account_type: val || "checking" }))}
                clearable={false}
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Titular
              </label>
              <ClearableInput
                uppercase
                value={form.holder_name}
                onChange={(e) => setForm((p) => ({ ...p, holder_name: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, holder_name: "" }))}
                placeholder="Nome / Razão Social do titular"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                CPF / CNPJ do Titular
              </label>
              <ClearableInput
                value={form.holder_document}
                onChange={(e) => setForm((p) => ({ ...p, holder_document: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, holder_document: "" }))}
                placeholder="Somente dígitos ou formatado"
              />
            </div>

            <div>
              <label className="block text-xs font-normal text-muted-foreground mb-1">
                Observações
              </label>
              <ClearableInput
                value={form.notes}
                onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
                onClear={() => setForm((p) => ({ ...p, notes: "" }))}
                placeholder="Instruções de pagamento"
              />
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
            <Button type="button" variant="outline" size="sm" onClick={handleCancelForm}>
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={saving}
              onClick={() => void handleSave()}
              data-testid="fin-acc-save-btn"
            >
              <IconCheck size={14} className="mr-1" />
              {saving ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </div>
      )}

      {loading ? (
        <div className="py-6 text-center text-xs text-muted-foreground">
          Carregando contas e chaves PIX...
        </div>
      ) : (
        <div className="space-y-2">
          {accounts.map((acc) => (
            <div
              key={acc.id}
              data-testid={`fin-acc-item-${acc.id}`}
              className="rounded-xl border border-border bg-card p-3 space-y-2 shadow-2xs"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    {acc.pix_key ? (
                      <IconQrcode size={15} className="text-primary shrink-0" />
                    ) : (
                      <IconBuildingBank size={15} className="text-primary shrink-0" />
                    )}
                    <span className="text-xs font-bold text-foreground">
                      {acc.label || acc.bank_name || "Chave PIX"}
                    </span>
                    {acc.is_default && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary">
                        <IconStarFilled size={11} />
                        Principal
                      </span>
                    )}
                  </div>

                  {acc.pix_key && (
                    <div className="text-xs text-foreground font-mono break-all">
                      <span className="text-muted-foreground font-sans">
                        PIX ({getPixKeyTypeLabel(acc.pix_key_type)}):{" "}
                      </span>
                      {acc.pix_key}
                    </div>
                  )}

                  {acc.bank_name && acc.account_number && (
                    <div className="text-xs text-muted-foreground">
                      {acc.bank_code ? `${acc.bank_code} - ${acc.bank_name}` : acc.bank_name}
                      {acc.agency ? ` · Ag ${acc.agency}` : ""}
                      {` · Conta ${acc.account_number} (${getAccountTypeLabel(acc.account_type)})`}
                    </div>
                  )}

                  {(acc.holder_name || acc.holder_document) && (
                    <div className="text-[11px] text-muted-foreground">
                      Titular: {acc.holder_name || "—"}
                      {acc.holder_document ? ` (${acc.holder_document})` : ""}
                    </div>
                  )}
                </div>

                <div className="flex items-center gap-1 shrink-0 flex-wrap justify-end">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void handleCopy(acc)}
                    title="Copiar chave/dados"
                    className="h-7 px-2 text-xs gap-1"
                  >
                    {copiedId === acc.id ? (
                      <IconCheck size={13} className="text-emerald-600" />
                    ) : (
                      <IconCopy size={13} />
                    )}
                    <span>{copiedId === acc.id ? "Copiado" : "Copiar"}</span>
                  </Button>

                  {onInsertIntoChat && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => onInsertIntoChat(formatFinancialAccountForChat(acc))}
                      title="Inserir dados financeiros no campo de mensagem"
                      className="h-7 px-2 text-xs gap-1 text-primary border-primary/30 hover:bg-primary/10"
                    >
                      <IconSend size={13} />
                      <span>Inserir no chat</span>
                    </Button>
                  )}

                  {canEdit && (
                    <>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => handleOpenEdit(acc)}
                        title="Editar"
                        aria-label={`Editar ${acc.label || acc.pix_key || "conta"}`}
                        className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                      >
                        <IconEdit size={14} />
                      </Button>

                      {confirmDeleteId === acc.id ? (
                        <div className="inline-flex items-center gap-1">
                          <Button
                            type="button"
                            variant="destructive"
                            size="sm"
                            onClick={() => void handleDelete(acc.id)}
                            className="h-7 px-2 text-[11px]"
                          >
                            Confirmar
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => setConfirmDeleteId(null)}
                            className="h-7 px-1.5 text-[11px]"
                          >
                            Cancelar
                          </Button>
                        </div>
                      ) : (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => setConfirmDeleteId(acc.id)}
                          title="Excluir"
                          aria-label={`Excluir ${acc.label || acc.pix_key || "conta"}`}
                          className="h-7 w-7 p-0 text-muted-foreground hover:text-destructive"
                        >
                          <IconTrash size={14} />
                        </Button>
                      )}
                    </>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
