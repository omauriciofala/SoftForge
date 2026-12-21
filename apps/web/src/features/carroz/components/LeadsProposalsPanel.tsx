import React, { useState } from "react";
import {
  IconBrandWhatsapp,
  IconCash,
  IconCheck,
  IconExternalLink,
  IconPlus,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { ListingFilters } from "@/components/ui/listing-filters";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  carrozApi,
  formatCurrencyBRL,
  formatVehicleUpper,
  formatWhatsappHref,
  isOlxOrigin,
  type CarrozLead,
  type CarrozLeadStage,
  type CarrozProposal,
  type CarrozProposalStatus,
  type CarrozVehicle,
} from "../carrozApi";

const STAGE_LABELS: Record<CarrozLeadStage, string> = {
  new: "Novo",
  contacted: "Contatado",
  negotiation: "Negociação",
  won: "Ganho",
  lost: "Perdido",
};

const PROPOSAL_STATUS_LABELS: Record<CarrozProposalStatus, string> = {
  pending: "Pendente",
  accepted: "Aceita",
  rejected: "Recusada",
  expired: "Expirada",
};

export interface LeadsPanelProps {
  workspaceId: string;
  leads: CarrozLead[];
  vehicles: CarrozVehicle[];
  onRefresh: () => void;
}

export const CarrozLeadsPanel: React.FC<LeadsPanelProps> = ({
  workspaceId,
  leads,
  vehicles,
  onRefresh,
}) => {
  const [search, setSearch] = useState("");
  const [stageFilter, setStageFilter] = useState("all");
  const [modalOpen, setModalOpen] = useState(false);

  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [vehicleId, setVehicleId] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);

  const filtered = leads.filter((ld) => {
    if (stageFilter !== "all" && ld.stage !== stageFilter) return false;
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    return (
      ld.name.toLowerCase().includes(q) ||
      ld.phone.toLowerCase().includes(q) ||
      (ld.vehicle_label || "").toLowerCase().includes(q)
    );
  });

  const handleCreateLead = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await carrozApi.createLead(workspaceId, {
        name: name.trim(),
        phone: phone.trim(),
        email: email.trim() || null,
        vehicle_id: vehicleId || null,
        message: message.trim() || null,
        source: "manual",
        link_person: true,
      });
      setModalOpen(false);
      setName("");
      setPhone("");
      setEmail("");
      setVehicleId("");
      setMessage("");
      onRefresh();
    } finally {
      setSaving(false);
    }
  };

  const handleStageChange = async (leadId: string, stage: CarrozLeadStage) => {
    await carrozApi.updateLead(workspaceId, leadId, { stage });
    onRefresh();
  };

  const handleDelete = async (leadId: string) => {
    await carrozApi.deleteLead(workspaceId, leadId);
    onRefresh();
  };

  return (
    <div className="space-y-4">
      <ListingFilters
        tabs={[
          { id: "all", label: "Todos", count: leads.length },
          { id: "new", label: "Novos", count: leads.filter((l) => l.stage === "new").length },
          {
            id: "negotiation",
            label: "Negociação",
            count: leads.filter((l) => l.stage === "negotiation").length,
          },
          { id: "won", label: "Ganhos", count: leads.filter((l) => l.stage === "won").length },
        ]}
        activeTab={stageFilter}
        onTabChange={setStageFilter}
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar lead..."
        tableKey="carroz-leads"
        rightSlot={
          <Button size="sm" className="h-8 gap-1 text-xs" onClick={() => setModalOpen(true)}>
            <IconPlus size={14} />
            <span>Novo</span>
          </Button>
        }
      />

      <DataTableCard tableKey="carroz-leads">
        {filtered.length === 0 ? (
          <EmptyState title="Nenhum lead encontrado" />
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th className="py-2 px-3 font-medium">Interessado</th>
                <th className="py-2 px-3 font-medium">Telefone</th>
                <th className="py-2 px-3 font-medium">Veículo</th>
                <th className="py-2 px-3 font-medium">Origem</th>
                <th className="py-2 px-3 font-medium">Estágio</th>
                <th className="py-2 px-3 w-12" />
              </tr>
            </thead>
            <tbody>
              {filtered.map((lead) => (
                <tr key={lead.id} className="border-b border-border/60 last:border-0">
                  <td className="py-2 px-3 font-medium">{lead.name}</td>
                  <td className="py-2 px-3 tabular-nums">{lead.phone}</td>
                  <td className="py-2 px-3">
                    <div className="uppercase">
                      {lead.vehicle_label ? formatVehicleUpper(lead.vehicle_label) : "-"}
                    </div>
                    {((lead.external_source_summary && !lead.external_source_summary.is_own_stock) ||
                      Boolean(lead.vehicle_external_url) ||
                      Boolean(lead.vehicle_external_seller_contact)) && (() => {
                      const isOlx = isOlxOrigin(
                        lead.vehicle_external_url,
                        lead.external_source_summary,
                        lead.vehicle_external_seller_type
                      );
                      const rawContact = isOlx
                        ? lead.vehicle_external_seller_contact
                        : lead.external_source_summary?.whatsapp ||
                          lead.external_source_summary?.phone;
                      const waHref = formatWhatsappHref(rawContact);
                      const locText = isOlx
                        ? lead.vehicle_external_location
                        : [lead.external_source_summary?.city, lead.external_source_summary?.state]
                            .filter(Boolean)
                            .join(" - ");
                      return (
                        <div className="mt-1 rounded border border-border bg-muted/30 px-2 py-1 text-[11px]">
                          <div className="font-medium text-foreground">
                            {isOlx
                              ? `OLX · Particular${lead.vehicle_external_seller_name ? ` — ${lead.vehicle_external_seller_name}` : ""}`
                              : `Garagem de Origem: ${lead.external_source_summary?.name || "Parceira"}`}
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-muted-foreground mt-0.5">
                            {waHref && rawContact && (
                              <a
                                href={waHref}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-emerald-700 hover:underline font-medium"
                              >
                                <IconBrandWhatsapp size={12} />
                                <span>{rawContact}</span>
                              </a>
                            )}
                            {locText && <span>{locText}</span>}
                            {lead.vehicle_external_url && (
                              <a
                                href={lead.vehicle_external_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-0.5 text-primary hover:underline font-medium"
                              >
                                <span>{isOlx ? "Abrir na OLX" : "Ver anúncio"}</span>
                                <IconExternalLink size={11} />
                              </a>
                            )}
                          </div>
                        </div>
                      );
                    })()}
                  </td>
                  <td className="py-2 px-3 capitalize">{lead.source}</td>
                  <td className="py-2 px-3">
                    <select
                      value={lead.stage}
                      onChange={(e) =>
                        void handleStageChange(lead.id, e.target.value as CarrozLeadStage)
                      }
                      className="h-7 rounded border border-input bg-background px-2 text-xs"
                    >
                      {Object.entries(STAGE_LABELS).map(([k, label]) => (
                        <option key={k} value={k}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="py-2 px-3 text-right">
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconBrandWhatsapp size={14} />}
                        onClick={() => {
                          const digits = lead.phone.replace(/\D/g, "");
                          window.open(`https://wa.me/${digits}`, "_blank", "noopener,noreferrer");
                        }}
                      >
                        WhatsApp
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        variant="danger"
                        onClick={() => void handleDelete(lead.id)}
                      >
                        Excluir
                      </ActionMenuItem>
                    </ActionMenu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </DataTableCard>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Novo Lead"
        footer={
          <div className="flex justify-end gap-2 w-full">
            <Button type="button" variant="outline" size="sm" onClick={() => setModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" form="carroz-lead-form" size="sm" disabled={saving}>
              Salvar
            </Button>
          </div>
        }
      >
        <form id="carroz-lead-form" onSubmit={handleCreateLead} className="space-y-3">
          <div>
            <label className="block text-xs font-medium mb-1">Nome</label>
            <Input required value={name} onChange={(e) => setName(e.target.value)} className="h-9 text-xs" />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Telefone</label>
              <Input required value={phone} onChange={(e) => setPhone(e.target.value)} className="h-9 text-xs" />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">E-mail</label>
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="h-9 text-xs" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Veículo</label>
            <SearchableSelect
              options={vehicles
                .filter((v) => v.status !== "sold")
                .map((v) => ({
                  value: v.id,
                  label: `${formatVehicleUpper(v.brand)} ${formatVehicleUpper(v.model)} ${v.model_year}`,
                  subtitle: formatCurrencyBRL(v.asking_price_cents),
                }))}
              value={vehicleId}
              onChange={setVehicleId}
              placeholder="Selecione um veículo..."
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Mensagem</label>
            <textarea
              rows={2}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
            />
          </div>
        </form>
      </Modal>
    </div>
  );
};

export interface ProposalsPanelProps {
  workspaceId: string;
  proposals: CarrozProposal[];
  vehicles: CarrozVehicle[];
  leads: CarrozLead[];
  onRefresh: () => void;
  onSellFromProposal: (proposal: CarrozProposal) => void;
}

export const CarrozProposalsPanel: React.FC<ProposalsPanelProps> = ({
  workspaceId,
  proposals,
  vehicles,
  leads,
  onRefresh,
  onSellFromProposal,
}) => {
  const [statusFilter, setStatusFilter] = useState("all");
  const [modalOpen, setModalOpen] = useState(false);

  const [vehicleId, setVehicleId] = useState("");
  const [leadId, setLeadId] = useState("");
  const [offeredInput, setOfferedInput] = useState("");
  const [financingRequested, setFinancingRequested] = useState(false);
  const [hasTradeIn, setHasTradeIn] = useState(false);
  const [tradeDesc, setTradeDesc] = useState("");
  const [saving, setSaving] = useState(false);

  const filtered = proposals.filter((pr) =>
    statusFilter === "all" ? true : pr.status === statusFilter
  );

  const handleCreateProposal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vehicleId) return;
    setSaving(true);
    try {
      const clean = offeredInput.replace(/\./g, "").replace(",", ".").replace(/[^0-9.]/g, "");
      const cents = Math.round((Number.parseFloat(clean) || 0) * 100);
      await carrozApi.createProposal(workspaceId, {
        vehicle_id: vehicleId,
        lead_id: leadId || null,
        offered_price_cents: cents,
        financing_requested: financingRequested,
        has_trade_in: hasTradeIn,
        trade_in_description: hasTradeIn ? tradeDesc.trim() || null : null,
      });
      setModalOpen(false);
      setVehicleId("");
      setLeadId("");
      setOfferedInput("");
      setHasTradeIn(false);
      setTradeDesc("");
      onRefresh();
    } finally {
      setSaving(false);
    }
  };

  const handleStatusChange = async (proposalId: string, status: CarrozProposalStatus) => {
    await carrozApi.updateProposal(workspaceId, proposalId, { status });
    onRefresh();
  };

  return (
    <div className="space-y-4">
      <ListingFilters
        tabs={[
          { id: "all", label: "Todas", count: proposals.length },
          {
            id: "pending",
            label: "Pendentes",
            count: proposals.filter((p) => p.status === "pending").length,
          },
          {
            id: "accepted",
            label: "Aceitas",
            count: proposals.filter((p) => p.status === "accepted").length,
          },
        ]}
        activeTab={statusFilter}
        onTabChange={setStatusFilter}
        tableKey="carroz-proposals"
        rightSlot={
          <Button size="sm" className="h-8 gap-1 text-xs" onClick={() => setModalOpen(true)}>
            <IconPlus size={14} />
            <span>Nova</span>
          </Button>
        }
      />

      <DataTableCard tableKey="carroz-proposals">
        {filtered.length === 0 ? (
          <EmptyState title="Nenhuma proposta registrada" />
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th className="py-2 px-3 font-medium">Veículo</th>
                <th className="py-2 px-3 font-medium">Cliente</th>
                <th className="py-2 px-3 font-medium text-right">Oferta</th>
                <th className="py-2 px-3 font-medium">Troca</th>
                <th className="py-2 px-3 font-medium">Status</th>
                <th className="py-2 px-3 w-12" />
              </tr>
            </thead>
            <tbody>
              {filtered.map((pr) => {
                const matchedVeh = vehicles.find((v) => v.id === pr.vehicle_id);
                const ownStock = matchedVeh
                  ? typeof matchedVeh.is_own_stock === "boolean"
                    ? matchedVeh.is_own_stock
                    : !matchedVeh.external_source_id ||
                      Boolean(matchedVeh.external_source_summary?.is_own_stock)
                  : pr.external_source_summary
                    ? Boolean(pr.external_source_summary.is_own_stock)
                    : !isOlxOrigin(
                        pr.vehicle_external_url,
                        pr.external_source_summary,
                        pr.vehicle_external_seller_type
                      ) &&
                      !pr.vehicle_external_url &&
                      !pr.vehicle_external_seller_contact;
                const canSell = ownStock && matchedVeh?.status !== "sold";
                return (
                <tr key={pr.id} className="border-b border-border/60 last:border-0">
                  <td className="py-2 px-3 font-medium">
                    <div className="uppercase">
                      {pr.vehicle_label ? formatVehicleUpper(pr.vehicle_label) : "-"}
                    </div>
                    {((pr.external_source_summary && !pr.external_source_summary.is_own_stock) ||
                      Boolean(pr.vehicle_external_url) ||
                      Boolean(pr.vehicle_external_seller_contact)) && (() => {
                      const isOlx = isOlxOrigin(
                        pr.vehicle_external_url,
                        pr.external_source_summary,
                        pr.vehicle_external_seller_type
                      );
                      const rawContact = isOlx
                        ? pr.vehicle_external_seller_contact
                        : pr.external_source_summary?.whatsapp ||
                          pr.external_source_summary?.phone;
                      const waHref = formatWhatsappHref(rawContact);
                      const locText = isOlx ? pr.vehicle_external_location : null;
                      return (
                        <div className="mt-1 rounded border border-border bg-muted/30 px-2 py-1 text-[11px] font-normal">
                          <span className="font-medium text-foreground">
                            {isOlx
                              ? `OLX · Particular${pr.vehicle_external_seller_name ? ` — ${pr.vehicle_external_seller_name}` : ""}`
                              : `Garagem de Origem: ${pr.external_source_summary?.name || "Parceira"}`}
                          </span>
                          <div className="flex flex-wrap items-center gap-2 text-muted-foreground mt-0.5">
                            {waHref && rawContact && (
                              <a
                                href={waHref}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-emerald-700 hover:underline font-medium"
                              >
                                <IconBrandWhatsapp size={12} />
                                <span>{rawContact}</span>
                              </a>
                            )}
                            {locText && <span>{locText}</span>}
                            {pr.vehicle_external_url && (
                              <a
                                href={pr.vehicle_external_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-0.5 text-primary hover:underline font-medium"
                              >
                                <span>{isOlx ? "Abrir na OLX" : "Ver anúncio"}</span>
                                <IconExternalLink size={11} />
                              </a>
                            )}
                          </div>
                        </div>
                      );
                    })()}
                  </td>
                  <td className="py-2 px-3">{pr.lead_name || "-"}</td>
                  <td className="py-2 px-3 text-right font-semibold tabular-nums">
                    {formatCurrencyBRL(pr.offered_price_cents)}
                  </td>
                  <td className="py-2 px-3">
                    {pr.has_trade_in ? pr.trade_in_description || "Sim" : "Não"}
                  </td>
                  <td className="py-2 px-3">
                    {PROPOSAL_STATUS_LABELS[pr.status] || pr.status}
                  </td>
                  <td className="py-2 px-3 text-right">
                    <ActionMenu>
                      {canSell && (
                        <ActionMenuItem
                          icon={<IconCash size={14} />}
                          onClick={() => onSellFromProposal(pr)}
                        >
                          Vender
                        </ActionMenuItem>
                      )}
                      <ActionMenuItem
                        icon={<IconCheck size={14} />}
                        onClick={() => void handleStatusChange(pr.id, "accepted")}
                      >
                        Aceitar
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconX size={14} />}
                        variant="danger"
                        onClick={() => void handleStatusChange(pr.id, "rejected")}
                      >
                        Recusar
                      </ActionMenuItem>
                    </ActionMenu>
                  </td>
                </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </DataTableCard>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Nova Proposta"
        footer={
          <div className="flex justify-end gap-2 w-full">
            <Button type="button" variant="outline" size="sm" onClick={() => setModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" form="carroz-proposal-form" size="sm" disabled={saving}>
              Salvar
            </Button>
          </div>
        }
      >
        <form id="carroz-proposal-form" onSubmit={handleCreateProposal} className="space-y-3">
          <div>
            <label className="block text-xs font-medium mb-1">Veículo</label>
            <SearchableSelect
              options={vehicles
                .filter((v) => v.status !== "sold")
                .map((v) => ({
                  value: v.id,
                  label: `${formatVehicleUpper(v.brand)} ${formatVehicleUpper(v.model)} ${v.model_year}`,
                }))}
              value={vehicleId}
              onChange={setVehicleId}
              placeholder="Selecione o veículo..."
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Lead</label>
            <SearchableSelect
              options={leads.map((l) => ({
                value: l.id,
                label: l.name,
                subtitle: l.phone,
              }))}
              value={leadId}
              onChange={setLeadId}
              placeholder="Opcional..."
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Valor ofertado (R$)</label>
            <Input
              required
              value={offeredInput}
              onChange={(e) => setOfferedInput(e.target.value)}
              placeholder="110000,00"
              className="h-9 text-xs"
            />
          </div>
          <div className="flex items-center gap-4 text-xs">
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={financingRequested}
                onChange={(e) => setFinancingRequested(e.target.checked)}
              />
              Financiamento
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={hasTradeIn}
                onChange={(e) => setHasTradeIn(e.target.checked)}
              />
              Veículo na troca
            </label>
          </div>
          {hasTradeIn && (
            <div>
              <label className="block text-xs font-medium mb-1">Descrição da troca</label>
              <Input
                value={tradeDesc}
                onChange={(e) => setTradeDesc(e.target.value)}
                placeholder="Ex: Onix LTZ 2020"
                className="h-9 text-xs"
              />
            </div>
          )}
        </form>
      </Modal>
    </div>
  );
};
