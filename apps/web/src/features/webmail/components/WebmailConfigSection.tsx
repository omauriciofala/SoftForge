import React, { useEffect, useState } from "react";
import {
  IconArrowLeft,
  IconBeach,
  IconCheck,
  IconCopy,
  IconEdit,
  IconMailForward,
  IconMailPlus,
  IconRefresh,
  IconSend,
  IconSignature,
  IconTrash,
  IconUserCheck,
  IconUsersGroup,
  IconWorldWww,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useAuth } from "@/features/auth/AuthContext";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import {
  type WebmailAccountMemberAssignment,
  type WebmailAccountSummary,
  type WebmailAccountType,
  type WebmailDomainRead,
  type WebmailSignatureRead,
  type WebmailSmtpSecurity,
  type WebmailUserSmtpConfigRead,
  webmailApi,
} from "../webmailApi";
import { WebmailRichTextEditor } from "./WebmailRichTextEditor";

export type WebmailConfigTab = "contas" | "dominios" | "smtp" | "assinaturas" | "ferias";

interface WorkspaceMemberOption {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
}

export interface WebmailConfigSectionProps {
  workspaceId: string;
  isWorkspaceAdmin: boolean;
  activeTab: WebmailConfigTab;
  accounts: WebmailAccountSummary[];
  onTabChange: (tab: WebmailConfigTab) => void;
  onBackToInbox: () => void;
  onDataChanged: () => void;
  onNotify: (feedback: { type: "success" | "error"; text: string }) => void;
}

function isoDateToBr(iso: string | null | undefined): string {
  if (!iso) return "";
  const clean = String(iso).trim().slice(0, 10);
  const match = clean.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return clean;
  return `${match[3]}/${match[2]}/${match[1]}`;
}

function brDateToIso(br: string): string | null {
  const clean = (br || "").trim();
  if (!clean) return null;
  const match = clean.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (!match) return null;
  return `${match[3]}-${match[2]}-${match[1]}`;
}

function formatQuotaGb(bytes: number): string {
  if (!bytes || bytes <= 0) return "Ilimitado";
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${mb.toFixed(0)} MB`;
}

export const WebmailConfigSection: React.FC<WebmailConfigSectionProps> = ({
  workspaceId,
  isWorkspaceAdmin,
  activeTab,
  accounts,
  onTabChange,
  onBackToInbox,
  onDataChanged,
  onNotify,
}) => {
  const { user } = useAuth();
  const [adminAccounts, setAdminAccounts] = useState<WebmailAccountSummary[]>([]);
  const [domains, setDomains] = useState<WebmailDomainRead[]>([]);
  const [signatures, setSignatures] = useState<WebmailSignatureRead[]>([]);
  const [workspaceMembers, setWorkspaceMembers] = useState<WorkspaceMemberOption[]>([]);
  const [syncing, setSyncing] = useState(false);

  // Modal Conta (Criar / Editar)
  const [accountModalOpen, setAccountModalOpen] = useState(false);
  const [editingAccount, setEditingAccount] = useState<WebmailAccountSummary | null>(null);
  const [accDomainId, setAccDomainId] = useState("");
  const [accLocalPart, setAccLocalPart] = useState("");
  const [accDisplayName, setAccDisplayName] = useState("");
  const [accPassword, setAccPassword] = useState("");
  const [accType, setAccType] = useState<WebmailAccountType>("shared");
  const [accOwnerUserId, setAccOwnerUserId] = useState("");
  const [accAliasesText, setAccAliasesText] = useState("");
  const [accQuotaMb, setAccQuotaMb] = useState("2048");
  const [savingAccount, setSavingAccount] = useState(false);

  // Modal Equipe da Caixa
  const [membersModalAccount, setMembersModalAccount] =
    useState<WebmailAccountSummary | null>(null);
  const [memberDrafts, setMemberDrafts] = useState<
    Record<string, WebmailAccountMemberAssignment>
  >({});
  const [savingMembers, setSavingMembers] = useState(false);

  // Modal Domínio & Catch-All
  const [domainModalOpen, setDomainModalOpen] = useState(false);
  const [newDomainName, setNewDomainName] = useState("");
  const [newDomainDesc, setNewDomainDesc] = useState("");
  const [savingDomain, setSavingDomain] = useState(false);
  const [refreshingDomainId, setRefreshingDomainId] = useState<string | null>(null);
  const [catchAllDrafts, setCatchAllDrafts] = useState<Record<string, string>>({});
  const [savingCatchAllDomainId, setSavingCatchAllDomainId] = useState<string | null>(null);

  // Modal Encaminhamento Automático (Sieve)
  const [forwardingAccount, setForwardingAccount] = useState<WebmailAccountSummary | null>(null);
  const [fwdEnabled, setFwdEnabled] = useState(false);
  const [fwdTargetsText, setFwdTargetsText] = useState("");
  const [fwdKeepCopy, setFwdKeepCopy] = useState(true);
  const [fwdSkipSpam, setFwdSkipSpam] = useState(true);
  const [loadingFwd, setLoadingFwd] = useState(false);
  const [savingFwd, setSavingFwd] = useState(false);

  // Assinaturas
  const [sigModalOpen, setSigModalOpen] = useState(false);
  const [editingSig, setEditingSig] = useState<WebmailSignatureRead | null>(null);
  const [sigName, setSigName] = useState("");
  const [sigSenderLabel, setSigSenderLabel] = useState("");
  const [sigAccountId, setSigAccountId] = useState("");
  const [sigIsPersonalOverride, setSigIsPersonalOverride] = useState(false);
  const [sigIsDefault, setSigIsDefault] = useState(true);
  const [sigHtml, setSigHtml] = useState("");
  const [sigText, setSigText] = useState("");
  const [savingSig, setSavingSig] = useState(false);

  // Férias
  const [vacationAccountId, setVacationAccountId] = useState("");
  const [vacEnabled, setVacEnabled] = useState(false);
  const [vacFromBr, setVacFromBr] = useState("");
  const [vacToBr, setVacToBr] = useState("");
  const [vacSubject, setVacSubject] = useState("");
  const [vacHtml, setVacHtml] = useState("");
  const [vacText, setVacText] = useState("");
  const [loadingVac, setLoadingVac] = useState(false);
  const [savingVac, setSavingVac] = useState(false);

  // SMTP Pessoal (Global por user_id com seletor de remetentes autorizados)
  const [smtpConfig, setSmtpConfig] = useState<WebmailUserSmtpConfigRead | null>(null);
  const [smtpFromEmail, setSmtpFromEmail] = useState("");
  const [smtpFromName, setSmtpFromName] = useState("");
  const [smtpHost, setSmtpHost] = useState("");
  const [smtpPort, setSmtpPort] = useState("587");
  const [smtpSecurity, setSmtpSecurity] = useState<WebmailSmtpSecurity>("starttls");
  const [smtpUsername, setSmtpUsername] = useState("");
  const [smtpPassword, setSmtpPassword] = useState("");
  const [smtpEnabled, setSmtpEnabled] = useState(true);
  const [sendTestEmailChecked, setSendTestEmailChecked] = useState(false);
  const [loadingSmtp, setLoadingSmtp] = useState(false);
  const [savingSmtp, setSavingSmtp] = useState(false);
  const [testingSmtp, setTestingSmtp] = useState(false);

  const loadConfigData = async () => {
    try {
      const sigsPromise = webmailApi.listSignatures(workspaceId);
      if (isWorkspaceAdmin) {
        const [doms, accs, mems, sigs] = await Promise.all([
          webmailApi.adminListDomains(workspaceId),
          webmailApi.adminListAccounts(workspaceId),
          AXIOS_INSTANCE.get<WorkspaceMemberOption[]>(
            `/api/v1/workspaces/${workspaceId}/members`
          ).then((r) => (Array.isArray(r.data) ? r.data : [])),
          sigsPromise,
        ]);
        setDomains(doms);
        setCatchAllDrafts(
          Object.fromEntries(doms.map((d) => [d.id, d.catch_all_address || ""]))
        );
        setAdminAccounts(accs);
        setWorkspaceMembers(mems);
        setSignatures(sigs);
      } else {
        const sigs = await sigsPromise;
        setSignatures(sigs);
      }
    } catch {
      // Erros isolados tratados por ação explícita
    }
  };

  useEffect(() => {
    void loadConfigData();
  }, [workspaceId, isWorkspaceAdmin]);

  useEffect(() => {
    if (activeTab !== "smtp" || !workspaceId) return;
    let cancelled = false;
    setLoadingSmtp(true);
    webmailApi
      .getSmtpConfig(workspaceId)
      .then((res) => {
        if (cancelled) return;
        setSmtpConfig(res);
        setSmtpFromEmail(res.from_email || user?.email || "");
        setSmtpFromName(res.from_name || user?.full_name || "");
        setSmtpHost(res.smtp_host || "");
        setSmtpPort(String(res.smtp_port || 587));
        setSmtpSecurity(res.security || "starttls");
        setSmtpUsername(res.smtp_username || user?.email || "");
        setSmtpPassword("");
        setSmtpEnabled(res.is_enabled ?? true);
      })
      .catch(() => {
        // Erros silenciosos tratados no envio
      })
      .finally(() => {
        if (!cancelled) setLoadingSmtp(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, user?.email, user?.full_name, workspaceId]);

  useEffect(() => {
    if (!vacationAccountId && accounts.length > 0) {
      setVacationAccountId(accounts[0].id);
    }
  }, [accounts, vacationAccountId]);

  useEffect(() => {
    if (activeTab !== "ferias" || !vacationAccountId) return;
    let cancelled = false;
    setLoadingVac(true);
    webmailApi
      .getVacation(workspaceId, vacationAccountId)
      .then((res) => {
        if (cancelled) return;
        setVacEnabled(res.is_enabled);
        setVacFromBr(isoDateToBr(res.from_date));
        setVacToBr(isoDateToBr(res.to_date));
        setVacSubject(res.subject || "");
        setVacHtml(res.html_body || res.text_body || "");
        setVacText(res.text_body || "");
      })
      .catch(() => {
        if (!cancelled) {
          setVacEnabled(false);
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingVac(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, vacationAccountId, workspaceId]);

  const handleSyncStalwart = async () => {
    setSyncing(true);
    try {
      const res = await webmailApi.adminSync(workspaceId);
      setDomains(res.domains);
      setAdminAccounts(res.accounts);
      onDataChanged();
      onNotify({
        type: "success",
        text: `Sincronizado com Stalwart: ${res.domains_synced} domínio(s) e ${res.accounts_synced} conta(s).`,
      });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Falha ao sincronizar com o servidor Stalwart.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSyncing(false);
    }
  };

  const openCreateAccountModal = () => {
    setEditingAccount(null);
    setAccDomainId(domains[0]?.id || "");
    setAccLocalPart("");
    setAccDisplayName("");
    setAccPassword("");
    setAccType("shared");
    setAccOwnerUserId("");
    setAccAliasesText("");
    setAccQuotaMb("2048");
    setAccountModalOpen(true);
  };

  const openEditAccountModal = (acc: WebmailAccountSummary) => {
    setEditingAccount(acc);
    setAccDomainId(acc.domain_id || "");
    setAccLocalPart(acc.email_address.split("@")[0] || "");
    setAccDisplayName(acc.display_name);
    setAccPassword("");
    setAccType(acc.account_type);
    setAccOwnerUserId(acc.owner_user_id || "");
    setAccAliasesText((acc.aliases || []).join(", "));
    setAccQuotaMb(acc.quota_bytes > 0 ? String(Math.round(acc.quota_bytes / (1024 * 1024))) : "0");
    setAccountModalOpen(true);
  };

  const handleSubmitAccount = async () => {
    setSavingAccount(true);
    try {
      const aliases = accAliasesText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const quotaMb = Math.max(0, Number(accQuotaMb) || 0);

      if (editingAccount) {
        await webmailApi.adminUpdateAccount(workspaceId, editingAccount.id, {
          display_name: accDisplayName.trim(),
          password: accPassword.trim() || undefined,
          account_type: accType,
          owner_user_id: accType === "personal" ? accOwnerUserId || null : null,
          aliases,
          quota_mb: quotaMb,
        });
        onNotify({ type: "success", text: "Conta de e-mail atualizada." });
      } else {
        await webmailApi.adminCreateAccount(workspaceId, {
          domain_id: accDomainId || undefined,
          local_part: accLocalPart.trim(),
          display_name: accDisplayName.trim(),
          password: accPassword.trim() || undefined,
          account_type: accType,
          owner_user_id: accType === "personal" ? accOwnerUserId || null : null,
          aliases,
          quota_mb: quotaMb,
          member_user_ids: [],
        });
        onNotify({ type: "success", text: "Nova conta provisionada no Stalwart." });
      }
      setAccountModalOpen(false);
      await loadConfigData();
      onDataChanged();
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível gravar a conta no Stalwart.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSavingAccount(false);
    }
  };

  const handleToggleAccountActive = async (acc: WebmailAccountSummary) => {
    try {
      await webmailApi.adminUpdateAccount(workspaceId, acc.id, {
        is_active: !acc.is_active,
      });
      await loadConfigData();
      onDataChanged();
      onNotify({
        type: "success",
        text: `Conta ${acc.email_address} ${acc.is_active ? "desativada" : "ativada"}.`,
      });
    } catch {
      onNotify({ type: "error", text: "Falha ao alterar status da conta." });
    }
  };

  const openMembersModal = (acc: WebmailAccountSummary) => {
    setMembersModalAccount(acc);
    const map: Record<string, WebmailAccountMemberAssignment> = {};
    for (const m of acc.members || []) {
      map[m.user_id] = {
        user_id: m.user_id,
        can_send: m.can_send,
        can_manage: m.can_manage,
      };
    }
    setMemberDrafts(map);
  };

  const handleSaveMembers = async () => {
    if (!membersModalAccount) return;
    setSavingMembers(true);
    try {
      const list = Object.values(memberDrafts);
      await webmailApi.adminReplaceMembers(workspaceId, membersModalAccount.id, list);
      setMembersModalAccount(null);
      await loadConfigData();
      onDataChanged();
      onNotify({ type: "success", text: "Permissões da equipe atualizadas." });
    } catch {
      onNotify({ type: "error", text: "Erro ao atualizar membros da caixa." });
    } finally {
      setSavingMembers(false);
    }
  };

  const handleCreateDomain = async () => {
    if (!newDomainName.trim()) return;
    setSavingDomain(true);
    try {
      await webmailApi.adminCreateDomain(workspaceId, {
        domain_name: newDomainName.trim().toLowerCase(),
        description: newDomainDesc.trim() || undefined,
      });
      setDomainModalOpen(false);
      setNewDomainName("");
      setNewDomainDesc("");
      await loadConfigData();
      onDataChanged();
      onNotify({ type: "success", text: "Domínio provisionado no Stalwart com DKIM." });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao provisionar domínio.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSavingDomain(false);
    }
  };

  const handleRefreshDns = async (domainId: string) => {
    setRefreshingDomainId(domainId);
    try {
      await webmailApi.adminRefreshDomainDns(workspaceId, domainId);
      await loadConfigData();
      onNotify({ type: "success", text: "Registros DNS atualizados do Stalwart." });
    } catch {
      onNotify({ type: "error", text: "Erro ao consultar registros DNS." });
    } finally {
      setRefreshingDomainId(null);
    }
  };

  const handleSaveCatchAll = async (dom: WebmailDomainRead) => {
    setSavingCatchAllDomainId(dom.id);
    try {
      const targetAddr = (catchAllDrafts[dom.id] || "").trim() || null;
      await webmailApi.adminUpdateDomainCatchAll(workspaceId, dom.id, targetAddr);
      await loadConfigData();
      onNotify({
        type: "success",
        text: targetAddr
          ? `Pega-Tudo de ${dom.domain_name} configurado para ${targetAddr}.`
          : `Pega-Tudo de ${dom.domain_name} desativado.`,
      });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao salvar regra Pega-Tudo no Stalwart.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSavingCatchAllDomainId(null);
    }
  };

  const openForwardingModal = async (acc: WebmailAccountSummary) => {
    setForwardingAccount(acc);
    setFwdEnabled(false);
    setFwdTargetsText("");
    setFwdKeepCopy(true);
    setFwdSkipSpam(true);
    setLoadingFwd(true);
    try {
      const rule = await webmailApi.getForwarding(workspaceId, acc.id);
      setFwdEnabled(rule.is_enabled);
      setFwdTargetsText((rule.forward_to || []).join(", "));
      setFwdKeepCopy(rule.keep_copy);
      setFwdSkipSpam(rule.skip_spam);
    } catch {
      onNotify({ type: "error", text: "Não foi possível carregar regra Sieve da caixa." });
    } finally {
      setLoadingFwd(false);
    }
  };

  const handleSaveForwarding = async () => {
    if (!forwardingAccount) return;
    setSavingFwd(true);
    try {
      const forwardTo = fwdTargetsText
        .split(/[,;\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
      await webmailApi.updateForwarding(workspaceId, forwardingAccount.id, {
        is_enabled: fwdEnabled,
        forward_to: forwardTo,
        keep_copy: fwdKeepCopy,
        skip_spam: fwdSkipSpam,
      });
      setForwardingAccount(null);
      onNotify({
        type: "success",
        text: `Encaminhamento Sieve atualizado para ${forwardingAccount.email_address}.`,
      });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao gravar encaminhamento Sieve no Stalwart.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSavingFwd(false);
    }
  };

  const openNewSignatureModal = () => {
    setEditingSig(null);
    setSigName("");
    setSigSenderLabel("");
    setSigAccountId(accounts[0]?.id || "");
    setSigIsPersonalOverride(false);
    setSigIsDefault(true);
    setSigHtml("");
    setSigText("");
    setSigModalOpen(true);
  };

  const openEditSignatureModal = (sig: WebmailSignatureRead) => {
    setEditingSig(sig);
    setSigName(sig.name);
    setSigSenderLabel(sig.sender_label || "");
    setSigAccountId(sig.account_id || "");
    setSigIsPersonalOverride(Boolean(sig.account_id && sig.user_id));
    setSigIsDefault(sig.is_default);
    setSigHtml(sig.html_body);
    setSigText(sig.text_body);
    setSigModalOpen(true);
  };

  const handleSaveSignature = async () => {
    if (!sigName.trim()) return;
    setSavingSig(true);
    try {
      const payload = {
        account_id: sigAccountId || null,
        name: sigName.trim(),
        sender_label: sigSenderLabel.trim() || null,
        html_body: sigHtml,
        text_body: sigText,
        is_default: sigIsDefault,
        user_id: !sigAccountId || sigIsPersonalOverride ? undefined : null,
      };
      if (editingSig) {
        await webmailApi.updateSignature(workspaceId, editingSig.id, payload);
      } else {
        await webmailApi.createSignature(workspaceId, payload);
      }
      setSigModalOpen(false);
      await loadConfigData();
      onDataChanged();
      onNotify({ type: "success", text: "Assinatura gravada." });
    } catch {
      onNotify({ type: "error", text: "Não foi possível gravar a assinatura." });
    } finally {
      setSavingSig(false);
    }
  };

  const handleDeleteSignature = async (sigId: string) => {
    try {
      await webmailApi.deleteSignature(workspaceId, sigId);
      await loadConfigData();
      onDataChanged();
      onNotify({ type: "success", text: "Assinatura removida." });
    } catch {
      onNotify({ type: "error", text: "Sem permissão para remover esta assinatura." });
    }
  };

  const handleSaveVacation = async () => {
    if (!vacationAccountId) return;
    setSavingVac(true);
    try {
      await webmailApi.updateVacation(workspaceId, vacationAccountId, {
        is_enabled: vacEnabled,
        from_date: brDateToIso(vacFromBr),
        to_date: brDateToIso(vacToBr),
        subject: vacSubject.trim() || null,
        html_body: vacHtml,
        text_body: vacText,
      });
      onNotify({ type: "success", text: "Resposta automática de férias atualizada." });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao atualizar resposta de férias no Stalwart.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSavingVac(false);
    }
  };

  const handleSaveSmtpConfig = async () => {
    if (!smtpHost.trim() || !smtpUsername.trim()) {
      onNotify({ type: "error", text: "Informe servidor SMTP e usuário." });
      return;
    }
    setSavingSmtp(true);
    try {
      const saved = await webmailApi.upsertSmtpConfig(workspaceId, {
        from_email: smtpFromEmail.trim() || null,
        from_name: smtpFromName.trim() || null,
        smtp_host: smtpHost.trim(),
        smtp_port: Math.max(1, Math.min(65535, Number(smtpPort) || 587)),
        security: smtpSecurity,
        smtp_username: smtpUsername.trim(),
        smtp_password: smtpPassword.trim() || null,
        is_enabled: smtpEnabled,
      });
      setSmtpConfig(saved);
      setSmtpFromEmail(saved.from_email || smtpFromEmail);
      setSmtpPassword("");
      onDataChanged();
      onNotify({ type: "success", text: "Configuração SMTP Pessoal salva." });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível salvar seu SMTP Pessoal.";
      onNotify({ type: "error", text: msg });
    } finally {
      setSavingSmtp(false);
    }
  };

  const handleTestSmtpConfig = async () => {
    setTestingSmtp(true);
    try {
      const res = await webmailApi.testSmtpConfig(workspaceId, {
        send_test_email: sendTestEmailChecked,
        from_email: smtpFromEmail.trim() || null,
        from_name: smtpFromName.trim() || null,
        smtp_host: smtpHost.trim() || null,
        smtp_port: Math.max(1, Math.min(65535, Number(smtpPort) || 587)),
        security: smtpSecurity,
        smtp_username: smtpUsername.trim() || null,
        smtp_password: smtpPassword.trim() || null,
      });
      onNotify({ type: "success", text: res.message });
      const refreshed = await webmailApi.getSmtpConfig(workspaceId);
      setSmtpConfig(refreshed);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string; detail?: string } } })?.response?.data
          ?.message ||
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Falha ao testar conexão SMTP.";
      onNotify({ type: "error", text: msg });
    } finally {
      setTestingSmtp(false);
    }
  };

  const displayedAccounts = isWorkspaceAdmin ? adminAccounts : accounts;

  return (
    <div className="flex-1 overflow-y-auto px-6 pt-4 pb-8 space-y-5">
      <PageHeader
        title="Configurações de E-mail"
        subtitle="Contas, domínios Stalwart, assinaturas e resposta de férias."
        sliceId="webmail"
        sliceLabel="E-mail Corporativo"
        sliceSlug="inbox"
        actions={
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={onBackToInbox}
              className="h-8 gap-1.5 text-xs"
            >
              <IconArrowLeft size={14} />
              <span>Voltar para Entrada</span>
            </Button>
            {isWorkspaceAdmin && (
              <Button
                size="sm"
                onClick={() => void handleSyncStalwart()}
                disabled={syncing}
                className="h-8 gap-1.5 text-xs"
              >
                <IconRefresh size={14} className={syncing ? "animate-spin" : ""} />
                <span>{syncing ? "Sincronizando..." : "Sincronizar Stalwart"}</span>
              </Button>
            )}
          </div>
        }
      />

      {/* Navegação por sub-aba */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-3">
        {[
          { id: "contas" as const, label: "Contas & Equipe", icon: IconUsersGroup, adminOnly: true },
          { id: "dominios" as const, label: "Domínios & DKIM", icon: IconWorldWww, adminOnly: true },
          { id: "smtp" as const, label: "Saída (SMTP)", icon: IconSend, adminOnly: false },
          { id: "assinaturas" as const, label: "Assinaturas", icon: IconSignature, adminOnly: false },
          { id: "ferias" as const, label: "Férias", icon: IconBeach, adminOnly: false },
        ]
          .filter((tab) => !tab.adminOnly || isWorkspaceAdmin)
          .map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onTabChange(tab.id)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                  active
                    ? "bg-primary text-primary-foreground shadow-2xs"
                    : "bg-muted/50 text-muted-foreground hover:text-foreground hover:bg-muted"
                )}
              >
                <Icon size={14} />
                <span>{tab.label}</span>
              </button>
            );
          })}
      </div>

      {/* ABA 1: CONTAS & EQUIPE */}
      {activeTab === "contas" && isWorkspaceAdmin && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-foreground">
                Caixas Corporativas Provisionadas
              </h2>
              <p className="text-xs text-muted-foreground">
                Gerencie contas pessoais (1:1) e caixas compartilhadas da equipe com troca instantânea sem senha.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <ColumnSelector tableKey="webmail_accounts_table" />
              <Button size="sm" className="h-8 gap-1.5 text-xs" onClick={openCreateAccountModal}>
                <IconMailPlus size={14} />
                <span>Nova Conta</span>
              </Button>
            </div>
          </div>

          <DataTableCard tableKey="webmail_accounts_table">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-muted-foreground">
                  <th className="w-12 px-3 py-2.5 text-center font-semibold">Ações</th>
                  <th className="px-3 py-2.5 font-semibold">Conta / Endereço</th>
                  <th className="px-3 py-2.5 font-semibold">Tipo</th>
                  <th className="px-3 py-2.5 font-semibold">Aliases</th>
                  <th className="px-3 py-2.5 font-semibold">Membros</th>
                  <th className="px-3 py-2.5 font-semibold">Cota</th>
                  <th className="px-3 py-2.5 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {displayedAccounts.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-4 py-8 text-center text-muted-foreground">
                      Nenhuma conta vinculada ainda. Clique em "Sincronizar Stalwart" ou crie uma nova conta.
                    </td>
                  </tr>
                ) : (
                  displayedAccounts.map((acc) => (
                    <tr key={acc.id} className="hover:bg-muted/20">
                      <td className="px-3 py-2 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar Conta"
                            onClick={() => openEditAccountModal(acc)}
                          />
                          <ActionMenuItem
                            icon={<IconUsersGroup size={14} />}
                            label="Equipe & Permissões"
                            onClick={() => openMembersModal(acc)}
                          />
                          <ActionMenuItem
                            icon={<IconMailForward size={14} />}
                            label="Encaminhamento Automático"
                            onClick={() => void openForwardingModal(acc)}
                          />
                          <ActionMenuItem
                            icon={<IconUserCheck size={14} />}
                            label={acc.is_active ? "Desativar Conta" : "Ativar Conta"}
                            onClick={() => void handleToggleAccountActive(acc)}
                          />
                        </ActionMenu>
                      </td>
                      <td className="px-3 py-2">
                        <div className="font-semibold text-foreground">{acc.display_name}</div>
                        <div className="text-[11px] font-mono text-muted-foreground">
                          {acc.email_address}
                        </div>
                      </td>
                      <td className="px-3 py-2">
                        <span className="inline-flex rounded bg-muted px-2 py-0.5 text-[11px] font-medium text-foreground">
                          {acc.account_type === "shared" ? "Equipe" : "Pessoal"}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-muted-foreground">
                        {acc.aliases.length > 0 ? acc.aliases.join(", ") : "—"}
                      </td>
                      <td className="px-3 py-2 text-muted-foreground">
                        {acc.account_type === "shared"
                          ? `${acc.members.length} usuário(s)`
                          : acc.owner_user_id
                          ? "Titular único"
                          : "Sem titular"}
                      </td>
                      <td className="px-3 py-2 text-muted-foreground">
                        {formatQuotaGb(acc.quota_bytes)}
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={cn(
                            "inline-flex rounded px-2 py-0.5 text-[11px] font-medium",
                            acc.is_active
                              ? "bg-emerald-500/10 text-emerald-700"
                              : "bg-muted text-muted-foreground"
                          )}
                        >
                          {acc.is_active ? "Ativa" : "Inativa"}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </DataTableCard>
        </div>
      )}

      {/* ABA 2: DOMÍNIOS & DKIM */}
      {activeTab === "dominios" && isWorkspaceAdmin && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-foreground">
                Domínios & Registros DNS / DKIM
              </h2>
              <p className="text-xs text-muted-foreground">
                Registros MX, SPF, DKIM e DMARC retornados diretamente pelo Stalwart Mail Server.
              </p>
            </div>
            <Button
              size="sm"
              className="h-8 gap-1.5 text-xs"
              onClick={() => setDomainModalOpen(true)}
            >
              <IconWorldWww size={14} />
              <span>Novo Domínio</span>
            </Button>
          </div>

          <div className="space-y-3">
            {domains.length === 0 ? (
              <div className="rounded-lg border border-border bg-card p-6 text-center text-xs text-muted-foreground">
                Nenhum domínio vinculado. Utilize "Sincronizar Stalwart" ou cadastre um domínio.
              </div>
            ) : (
              domains.map((dom) => (
                <div
                  key={dom.id}
                  className="rounded-lg border border-border bg-card p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-bold text-foreground">{dom.domain_name}</h3>
                      {dom.description && (
                        <p className="text-xs text-muted-foreground">{dom.description}</p>
                      )}
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={refreshingDomainId === dom.id}
                      onClick={() => void handleRefreshDns(dom.id)}
                      className="h-7 gap-1 text-xs"
                    >
                      <IconRefresh
                        size={13}
                        className={refreshingDomainId === dom.id ? "animate-spin" : ""}
                      />
                      <span>Atualizar DNS</span>
                    </Button>
                  </div>

                  {/* Pega-Tudo (Catch-All) do domínio */}
                  <div className="rounded-md border border-border bg-muted/20 p-3 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="text-xs font-semibold text-foreground">
                          E-mail Pega-Tudo (Catch-All)
                        </div>
                        <p className="text-[11px] text-muted-foreground">
                          Endereços ainda não criados em {dom.domain_name} serão entregues na caixa escolhida abaixo.
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="flex-1 min-w-[240px]">
                        <SearchableSelect
                          value={catchAllDrafts[dom.id] ?? dom.catch_all_address ?? ""}
                          onChange={(val) =>
                            setCatchAllDrafts((prev) => ({ ...prev, [dom.id]: val }))
                          }
                          options={[
                            {
                              value: "",
                              label: "Desativado (rejeitar endereços inexistentes)",
                            },
                            ...displayedAccounts
                              .filter(
                                (a) =>
                                  a.is_active &&
                                  a.email_address
                                    .toLowerCase()
                                    .endsWith(`@${dom.domain_name.toLowerCase()}`)
                              )
                              .map((a) => ({
                                value: a.email_address,
                                label: `${a.display_name} (${a.email_address})`,
                              })),
                          ]}
                        />
                      </div>
                      <Button
                        size="sm"
                        disabled={savingCatchAllDomainId === dom.id}
                        onClick={() => void handleSaveCatchAll(dom)}
                        className="h-8 gap-1.5 text-xs"
                      >
                        <IconCheck size={14} />
                        <span>
                          {savingCatchAllDomainId === dom.id ? "Gravando..." : "Salvar"}
                        </span>
                      </Button>
                    </div>
                  </div>

                  {dom.dns_records.length > 0 ? (
                    <div className="divide-y divide-border rounded-md border border-border">
                      {dom.dns_records.map((rec, idx) => (
                        <div
                          key={`${rec.record_type}-${idx}`}
                          className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                        >
                          <div className="flex items-center gap-3 min-w-0 flex-1">
                            <span className="inline-flex w-14 shrink-0 justify-center rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-bold text-foreground">
                              {rec.record_type}
                            </span>
                            <span className="font-mono text-muted-foreground shrink-0">
                              {rec.host}
                            </span>
                            <span className="font-mono text-foreground truncate">
                              {rec.value}
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={() => {
                              void navigator.clipboard?.writeText(rec.value);
                              onNotify({ type: "success", text: "Registro copiado." });
                            }}
                            className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline shrink-0"
                          >
                            <IconCopy size={12} />
                            <span>Copiar</span>
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">
                      Clique em "Atualizar DNS" para obter os registros DKIM e MX.
                    </p>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* ABA 3: ASSINATURAS */}
      {activeTab === "assinaturas" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-foreground">
                Assinaturas Corporativas
              </h2>
              <p className="text-xs text-muted-foreground">
                Defina assinaturas padrão por caixa ou sua assinatura pessoal para caixas de equipe.
              </p>
            </div>
            <Button size="sm" className="h-8 gap-1.5 text-xs" onClick={openNewSignatureModal}>
              <IconSignature size={14} />
              <span>Nova Assinatura</span>
            </Button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {signatures.length === 0 ? (
              <div className="col-span-full rounded-lg border border-border bg-card p-6 text-center text-xs text-muted-foreground">
                Nenhuma assinatura cadastrada ainda.
              </div>
            ) : (
              signatures.map((sig) => {
                const targetAcc = accounts.find((a) => a.id === sig.account_id);
                return (
                  <div
                    key={sig.id}
                    className="rounded-lg border border-border bg-card p-4 space-y-2 flex flex-col justify-between"
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold text-foreground">
                            {sig.name}
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            {targetAcc ? targetAcc.email_address : "Todas as minhas contas"} •{" "}
                            {sig.user_id ? "Individual" : "Padrão da conta"}
                            {sig.is_default ? " (Ativa)" : ""}
                          </div>
                        </div>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => openEditSignatureModal(sig)}
                            className="h-7 w-7 inline-flex items-center justify-center rounded border border-border hover:bg-muted text-muted-foreground"
                            title="Editar"
                          >
                            <IconEdit size={13} />
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDeleteSignature(sig.id)}
                            className="h-7 w-7 inline-flex items-center justify-center rounded border border-border hover:bg-destructive/10 text-muted-foreground hover:text-destructive"
                            title="Excluir"
                          >
                            <IconTrash size={13} />
                          </button>
                        </div>
                      </div>
                      <div className="rounded border border-border/70 bg-muted/20 p-2 text-xs text-foreground line-clamp-3">
                        {sig.text_body || sig.sender_label || "(Assinatura HTML)"}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* ABA 4: FÉRIAS / RESPOSTA AUTOMÁTICA */}
      {activeTab === "ferias" && (
        <div className="max-w-3xl space-y-4 rounded-lg border border-border bg-card p-5">
          <div>
            <h2 className="text-sm font-semibold text-foreground">
              Resposta Automática (Férias / Ausência)
            </h2>
            <p className="text-xs text-muted-foreground">
              Sincronizado diretamente com o módulo JMAP VacationResponse do Stalwart.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Conta de E-mail</label>
              <SearchableSelect
                value={vacationAccountId}
                onChange={setVacationAccountId}
                options={accounts.map((a) => ({
                  value: a.id,
                  label: `${a.display_name} (${a.email_address})`,
                }))}
              />
            </div>

            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2 mt-5">
              <span className="text-xs font-medium text-foreground">
                Ativar resposta automática
              </span>
              <Switch
                checked={vacEnabled}
                onCheckedChange={setVacEnabled}
                aria-label="Ativar resposta automática"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Data Inicial</label>
              <MaskedInput
                mask="date"
                value={vacFromBr}
                onValueChange={(v) => setVacFromBr(v)}
                disabled={loadingVac}
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Data Final</label>
              <MaskedInput
                mask="date"
                value={vacToBr}
                onValueChange={(v) => setVacToBr(v)}
                disabled={loadingVac}
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">Assunto da Resposta</label>
            <ClearableInput
              value={vacSubject}
              onChange={(e) => setVacSubject(e.target.value)}
              onClear={() => setVacSubject("")}
              placeholder="Ex.: Ausência temporária"
              disabled={loadingVac}
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">Mensagem Automática</label>
            <WebmailRichTextEditor
              value={vacHtml}
              onChange={(html, text) => {
                setVacHtml(html);
                setVacText(text);
              }}
              minHeightClass="min-h-[140px]"
              disabled={loadingVac}
            />
          </div>

          <div className="flex justify-end pt-2">
            <Button
              size="sm"
              disabled={savingVac || loadingVac || !vacationAccountId}
              onClick={() => void handleSaveVacation()}
              className="h-8 gap-1.5 text-xs"
            >
              <IconCheck size={14} />
              <span>{savingVac ? "Gravando..." : "Salvar"}</span>
            </Button>
          </div>
        </div>
      )}

      {/* ABA: SAÍDA (SMTP PESSOAL) */}
      {activeTab === "smtp" && (
        <div className="max-w-2xl rounded-lg border border-border bg-card p-5 space-y-4">
          <div className="flex items-start justify-between gap-4 flex-wrap">
            <div>
              <h2 className="text-sm font-semibold text-foreground">
                Saída Pessoal (SMTP do Usuário)
              </h2>
              <p className="text-xs text-muted-foreground">
                Configuração pessoal global reutilizada em todos os seus Workspaces. As mensagens enviadas gravam cópia em Enviados do Stalwart.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-foreground">Ativo</span>
              <Switch
                checked={smtpEnabled}
                onCheckedChange={setSmtpEnabled}
                disabled={loadingSmtp}
                aria-label="Ativar SMTP Pessoal"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="space-y-1">
              <label htmlFor="smtp-from-email" className="font-medium text-foreground">
                {(smtpConfig?.allowed_from_emails?.length || 0) > 1
                  ? "E-mail Remetente (De)"
                  : "E-mail Remetente (Travado)"}
              </label>
              {(smtpConfig?.allowed_from_emails?.length || 0) > 1 ? (
                <select
                  id="smtp-from-email"
                  value={smtpFromEmail || smtpConfig?.from_email || user?.email || ""}
                  disabled={loadingSmtp}
                  onChange={(e) => {
                    const nextFrom = e.target.value;
                    const prevFrom = smtpFromEmail || smtpConfig?.from_email || "";
                    setSmtpFromEmail(nextFrom);
                    if (!smtpUsername.trim() || smtpUsername.trim().toLowerCase() === prevFrom.toLowerCase()) {
                      setSmtpUsername(nextFrom);
                    }
                  }}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs font-mono text-foreground shadow-2xs focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                >
                  {(smtpConfig?.allowed_from_emails || []).map((emailOpt) => (
                    <option key={emailOpt} value={emailOpt}>
                      {emailOpt}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  id="smtp-from-email"
                  type="email"
                  readOnly
                  disabled
                  value={smtpFromEmail || smtpConfig?.from_email || user?.email || ""}
                  className="flex h-9 w-full rounded-md border border-input bg-muted/50 px-3 py-1 text-xs font-mono text-muted-foreground cursor-not-allowed"
                />
              )}
            </div>

            <div className="space-y-1">
              <label htmlFor="smtp-from-name" className="font-medium text-foreground">
                Nome de Exibição
              </label>
              <ClearableInput
                id="smtp-from-name"
                value={smtpFromName}
                onChange={(e) => setSmtpFromName(e.target.value)}
                onClear={() => setSmtpFromName("")}
                placeholder="Seu nome completo"
                disabled={loadingSmtp}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div className="space-y-1 md:col-span-2">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="smtp-host" className="font-medium text-foreground">
                  Servidor SMTP (Host)
                </label>
                {smtpConfig?.local_smtp_preset && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={loadingSmtp}
                    onClick={() => {
                      const preset = smtpConfig.local_smtp_preset;
                      if (!preset) return;
                      setSmtpFromEmail(preset.from_email);
                      setSmtpHost(preset.smtp_host);
                      setSmtpPort(String(preset.smtp_port || 465));
                      setSmtpSecurity(preset.security || "ssl");
                      setSmtpUsername(preset.smtp_username || preset.from_email);
                    }}
                    className="h-6 px-2 text-[11px]"
                  >
                    Usar servidor local (Stalwart)
                  </Button>
                )}
              </div>
              <ClearableInput
                id="smtp-host"
                value={smtpHost}
                onChange={(e) => setSmtpHost(e.target.value)}
                onClear={() => setSmtpHost("")}
                placeholder="smtp.seu-dominio.com"
                disabled={loadingSmtp}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="smtp-port" className="font-medium text-foreground">
                Porta
              </label>
              <ClearableInput
                id="smtp-port"
                value={smtpPort}
                onChange={(e) => setSmtpPort(e.target.value)}
                onClear={() => setSmtpPort("587")}
                placeholder="587"
                disabled={loadingSmtp}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div className="space-y-1">
              <label htmlFor="smtp-security" className="font-medium text-foreground">
                Segurança
              </label>
              <SearchableSelect
                value={smtpSecurity}
                onChange={(val) =>
                  setSmtpSecurity((val as WebmailSmtpSecurity) || "starttls")
                }
                options={[
                  { value: "starttls", label: "STARTTLS (587)" },
                  { value: "ssl", label: "SSL/TLS (465)" },
                  { value: "none", label: "Sem criptografia (25)" },
                ]}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="smtp-username" className="font-medium text-foreground">
                Usuário SMTP
              </label>
              <ClearableInput
                id="smtp-username"
                value={smtpUsername}
                onChange={(e) => setSmtpUsername(e.target.value)}
                onClear={() => setSmtpUsername("")}
                placeholder={user?.email || "usuario@dominio.com"}
                disabled={loadingSmtp}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="smtp-password" className="font-medium text-foreground">
                Senha SMTP
              </label>
              <input
                id="smtp-password"
                type="password"
                value={smtpPassword}
                onChange={(e) => setSmtpPassword(e.target.value)}
                placeholder={
                  smtpConfig?.has_password
                    ? "•••••••• (vazio mantém a atual)"
                    : "Informe a senha ou App Password"
                }
                disabled={loadingSmtp}
                className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs shadow-2xs placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer select-none">
            <input
              type="checkbox"
              checked={sendTestEmailChecked}
              onChange={(e) => setSendTestEmailChecked(e.target.checked)}
              className="h-4 w-4 rounded border-input"
            />
            <span>
              Enviar e-mail de teste para {smtpFromEmail || smtpConfig?.from_email || user?.email}
            </span>
          </label>

          {smtpConfig?.last_tested_at && (
            <div className="rounded-md border border-border bg-muted/20 px-3 py-2 text-[11px] text-muted-foreground">
              Último teste:{" "}
              <strong className="text-foreground">
                {smtpConfig.last_test_status === "success" ? "Sucesso" : "Falha"}
              </strong>{" "}
              em {new Date(smtpConfig.last_tested_at).toLocaleString("pt-BR")}
              {smtpConfig.last_test_error ? ` — ${smtpConfig.last_test_error}` : ""}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={testingSmtp || loadingSmtp}
              onClick={() => void handleTestSmtpConfig()}
              className="h-8 gap-1.5 text-xs"
            >
              <IconSend size={14} />
              <span>{testingSmtp ? "Testando..." : "Testar Conexão"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={savingSmtp || loadingSmtp}
              onClick={() => void handleSaveSmtpConfig()}
              className="h-8 gap-1.5 text-xs"
            >
              <IconCheck size={14} />
              <span>{savingSmtp ? "Salvando..." : "Salvar"}</span>
            </Button>
          </div>
        </div>
      )}

      {/* MODAL: CRIAR / EDITAR CONTA */}
      <Modal
        open={accountModalOpen}
        onClose={() => setAccountModalOpen(false)}
        title={editingAccount ? "Editar Conta de E-mail" : "Provisionar Conta no Stalwart"}
        size="md"
        footer={
          <div className="flex justify-end gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setAccountModalOpen(false)}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              size="sm"
              disabled={savingAccount}
              onClick={() => void handleSubmitAccount()}
              className="h-8 text-xs"
            >
              {savingAccount ? "Gravando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3 text-xs">
          {!editingAccount && (
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="font-medium text-foreground">Parte Local (Usuário)</label>
                <ClearableInput
                  value={accLocalPart}
                  onChange={(e) => setAccLocalPart(e.target.value)}
                  onClear={() => setAccLocalPart("")}
                  placeholder="comercial"
                />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-foreground">Domínio</label>
                <SearchableSelect
                  value={accDomainId}
                  onChange={setAccDomainId}
                  options={domains.map((d) => ({ value: d.id, label: d.domain_name }))}
                />
              </div>
            </div>
          )}

          <div className="space-y-1">
            <label className="font-medium text-foreground">Nome de Exibição</label>
            <ClearableInput
              value={accDisplayName}
              onChange={(e) => setAccDisplayName(e.target.value)}
              onClear={() => setAccDisplayName("")}
              placeholder="Comercial Rede Pronta"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="font-medium text-foreground">Tipo da Caixa</label>
              <SearchableSelect
                value={accType}
                onChange={(v) => setAccType((v as WebmailAccountType) || "shared")}
                options={[
                  { value: "shared", label: "Equipe (Compartilhada)" },
                  { value: "personal", label: "Pessoal (1:1)" },
                ]}
              />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-foreground">Cota (MB, 0 = ilimitada)</label>
              <ClearableInput
                value={accQuotaMb}
                onChange={(e) => setAccQuotaMb(e.target.value)}
                onClear={() => setAccQuotaMb("0")}
              />
            </div>
          </div>

          {accType === "personal" && (
            <div className="space-y-1">
              <label className="font-medium text-foreground">Titular no Workspace</label>
              <SearchableSelect
                value={accOwnerUserId}
                onChange={setAccOwnerUserId}
                options={workspaceMembers.map((m) => ({
                  value: m.user_id,
                  label: `${m.full_name} (${m.email})`,
                }))}
                clearable
              />
            </div>
          )}

          <div className="space-y-1">
            <label className="font-medium text-foreground">
              Aliases (separados por vírgula)
            </label>
            <ClearableInput
              value={accAliasesText}
              onChange={(e) => setAccAliasesText(e.target.value)}
              onClear={() => setAccAliasesText("")}
              placeholder="vendas@uai21.com, atendimento@uai21.com"
            />
          </div>

          <div className="space-y-1">
            <label className="font-medium text-foreground">
              {editingAccount ? "Nova Senha IMAP/SMTP (opcional)" : "Senha Inicial IMAP/SMTP"}
            </label>
            <input
              type="password"
              value={accPassword}
              onChange={(e) => setAccPassword(e.target.value)}
              placeholder={editingAccount ? "Deixe em branco para manter" : "Mínimo 8 caracteres"}
              className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs shadow-2xs"
            />
          </div>
        </div>
      </Modal>

      {/* MODAL: EQUIPE DA CONTA COMPARTILHADA */}
      <Modal
        open={Boolean(membersModalAccount)}
        onClose={() => setMembersModalAccount(null)}
        title={`Equipe — ${membersModalAccount?.email_address || ""}`}
        size="md"
        footer={
          <div className="flex justify-end gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setMembersModalAccount(null)}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              size="sm"
              disabled={savingMembers}
              onClick={() => void handleSaveMembers()}
              className="h-8 text-xs"
            >
              {savingMembers ? "Gravando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-2 text-xs">
          {workspaceMembers.map((wm) => {
            const entry = memberDrafts[wm.user_id];
            const hasAccess = Boolean(entry);
            return (
              <div
                key={wm.user_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="font-semibold text-foreground">{wm.full_name}</div>
                  <div className="text-[11px] text-muted-foreground">{wm.email}</div>
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  <label className="flex items-center gap-1.5">
                    <Switch
                      checked={hasAccess}
                      onCheckedChange={(checked) => {
                        setMemberDrafts((prev) => {
                          const next = { ...prev };
                          if (checked) {
                            next[wm.user_id] = {
                              user_id: wm.user_id,
                              can_send: true,
                              can_manage: false,
                            };
                          } else {
                            delete next[wm.user_id];
                          }
                          return next;
                        });
                      }}
                    />
                    <span>Acesso</span>
                  </label>
                  {entry && (
                    <>
                      <label className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={entry.can_send}
                          onChange={(e) =>
                            setMemberDrafts((prev) => ({
                              ...prev,
                              [wm.user_id]: { ...entry, can_send: e.target.checked },
                            }))
                          }
                        />
                        <span>Enviar</span>
                      </label>
                      <label className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={entry.can_manage}
                          onChange={(e) =>
                            setMemberDrafts((prev) => ({
                              ...prev,
                              [wm.user_id]: { ...entry, can_manage: e.target.checked },
                            }))
                          }
                        />
                        <span>Gerenciar</span>
                      </label>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </Modal>

      {/* MODAL: NOVO DOMÍNIO */}
      <Modal
        open={domainModalOpen}
        onClose={() => setDomainModalOpen(false)}
        title="Provisionar Domínio no Stalwart"
        size="sm"
        footer={
          <div className="flex justify-end gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setDomainModalOpen(false)}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              size="sm"
              disabled={savingDomain}
              onClick={() => void handleCreateDomain()}
              className="h-8 text-xs"
            >
              {savingDomain ? "Provisionando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3 text-xs">
          <div className="space-y-1">
            <label className="font-medium text-foreground">Nome do Domínio</label>
            <ClearableInput
              value={newDomainName}
              onChange={(e) => setNewDomainName(e.target.value)}
              onClear={() => setNewDomainName("")}
              placeholder="empresa.com.br"
            />
          </div>
          <div className="space-y-1">
            <label className="font-medium text-foreground">Descrição</label>
            <ClearableInput
              value={newDomainDesc}
              onChange={(e) => setNewDomainDesc(e.target.value)}
              onClear={() => setNewDomainDesc("")}
              placeholder="Domínio corporativo principal"
            />
          </div>
        </div>
      </Modal>

      {/* MODAL: ASSINATURA */}
      <Modal
        open={sigModalOpen}
        onClose={() => setSigModalOpen(false)}
        title={editingSig ? "Editar Assinatura" : "Nova Assinatura"}
        size="lg"
        footer={
          <div className="flex justify-end gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setSigModalOpen(false)}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              size="sm"
              disabled={savingSig}
              onClick={() => void handleSaveSignature()}
              className="h-8 text-xs"
            >
              {savingSig ? "Gravando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="font-medium text-foreground">Nome da Assinatura</label>
              <ClearableInput
                value={sigName}
                onChange={(e) => setSigName(e.target.value)}
                onClear={() => setSigName("")}
                placeholder="Assinatura Comercial"
              />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-foreground">
                Nome Remetente Exibido (opcional)
              </label>
              <ClearableInput
                value={sigSenderLabel}
                onChange={(e) => setSigSenderLabel(e.target.value)}
                onClear={() => setSigSenderLabel("")}
                placeholder="Mauricio • Rede Pronta"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="font-medium text-foreground">Conta Vinculada</label>
              <SearchableSelect
                value={sigAccountId}
                onChange={setSigAccountId}
                options={accounts.map((a) => ({
                  value: a.id,
                  label: `${a.display_name} (${a.email_address})`,
                }))}
                clearable
                placeholder="Global do usuário (todas)"
              />
            </div>
            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2 mt-4">
              <span>Assinatura individual minha nesta conta</span>
              <Switch
                checked={sigIsPersonalOverride}
                onCheckedChange={setSigIsPersonalOverride}
              />
            </div>
          </div>

          <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
            <span>Definir como assinatura padrão</span>
            <Switch checked={sigIsDefault} onCheckedChange={setSigIsDefault} />
          </div>

          <WebmailRichTextEditor
            value={sigHtml}
            onChange={(html, text) => {
              setSigHtml(html);
              setSigText(text);
            }}
            minHeightClass="min-h-[160px]"
          />
        </div>
      </Modal>

      {/* MODAL: ENCAMINHAMENTO AUTOMÁTICO (SIEVE) */}
      <Modal
        open={Boolean(forwardingAccount)}
        onClose={() => setForwardingAccount(null)}
        title={`Encaminhamento Automático — ${forwardingAccount?.email_address || ""}`}
        size="md"
        footer={
          <div className="flex justify-end gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setForwardingAccount(null)}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              size="sm"
              disabled={savingFwd || loadingFwd}
              onClick={() => void handleSaveForwarding()}
              className="h-8 text-xs"
            >
              {savingFwd ? "Gravando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3 text-xs">
          <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
            <div>
              <div className="font-medium text-foreground">
                Ativar encaminhamento automático
              </div>
              <div className="text-[11px] text-muted-foreground">
                Executa script JMAP Sieve diretamente no Stalwart ao receber novas mensagens.
              </div>
            </div>
            <Switch
              checked={fwdEnabled}
              onCheckedChange={setFwdEnabled}
              disabled={loadingFwd}
              aria-label="Ativar encaminhamento automático"
            />
          </div>

          <div className="space-y-1">
            <label className="font-medium text-foreground">
              Destinos de encaminhamento (separados por vírgula)
            </label>
            <ClearableInput
              value={fwdTargetsText}
              onChange={(e) => setFwdTargetsText(e.target.value)}
              onClear={() => setFwdTargetsText("")}
              placeholder="mauricio@redepronta.com"
              disabled={loadingFwd}
            />
          </div>

          <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
            <span>Manter cópia na caixa local</span>
            <Switch
              checked={fwdKeepCopy}
              onCheckedChange={setFwdKeepCopy}
              disabled={loadingFwd}
              aria-label="Manter cópia na caixa local"
            />
          </div>

          <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
            <span>Ignorar mensagens classificadas como Spam</span>
            <Switch
              checked={fwdSkipSpam}
              onCheckedChange={setFwdSkipSpam}
              disabled={loadingFwd}
              aria-label="Ignorar mensagens classificadas como Spam"
            />
          </div>
        </div>
      </Modal>
    </div>
  );
};
