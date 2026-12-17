import React, { useEffect, useState } from "react";
import { IconCoins, IconPlus, IconTrash } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import {
  carrozApi,
  formatCurrencyBRL,
  formatVehicleUpper,
  type CarrozCostCategory,
  type CarrozVehicle,
  type CarrozVehicleCostsSummary,
} from "../carrozApi";

export interface VehicleCostsPanelProps {
  open: boolean;
  workspaceId: string;
  vehicle: CarrozVehicle | null;
  onClose: () => void;
  onChanged: () => void;
}

const CATEGORY_LABELS: Record<CarrozCostCategory, string> = {
  acquisition: "Aquisição",
  preparation: "Preparação",
  documentation: "Documentação",
  other: "Outros",
};

function parseAmountToCents(raw: string): number {
  const clean = raw.replace(/\./g, "").replace(",", ".").replace(/[^0-9.]/g, "");
  const val = Number.parseFloat(clean);
  if (!Number.isFinite(val) || val < 0) return 0;
  return Math.round(val * 100);
}

export const VehicleCostsPanel: React.FC<VehicleCostsPanelProps> = ({
  open,
  workspaceId,
  vehicle,
  onClose,
  onChanged,
}) => {
  const [summary, setSummary] = useState<CarrozVehicleCostsSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [category, setCategory] = useState<CarrozCostCategory>("preparation");
  const [description, setDescription] = useState("");
  const [amountInput, setAmountInput] = useState("");
  const [saving, setSaving] = useState(false);

  const loadCosts = async () => {
    if (!vehicle) return;
    setLoading(true);
    try {
      const data = await carrozApi.listVehicleCosts(workspaceId, vehicle.id);
      setSummary(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && vehicle) {
      void loadCosts();
    }
  }, [open, vehicle?.id]);

  const handleAddCost = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vehicle || !description.trim()) return;
    setSaving(true);
    try {
      await carrozApi.addVehicleCost(workspaceId, vehicle.id, {
        category,
        description: description.trim(),
        amount_cents: parseAmountToCents(amountInput),
      });
      setDescription("");
      setAmountInput("");
      await loadCosts();
      onChanged();
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteCost = async (costId: string) => {
    if (!vehicle) return;
    await carrozApi.deleteVehicleCost(workspaceId, vehicle.id, costId);
    await loadCosts();
    onChanged();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconCoins size={18} />}
      title={
        vehicle
          ? `Custos — ${formatVehicleUpper(vehicle.brand)} ${formatVehicleUpper(vehicle.model)}`
          : "Custos"
      }
      subtitle="Despesas operacionais e margem líquida"
      footer={
        <div className="flex justify-end w-full">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Fechar
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        {summary && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="rounded-md border border-border p-3">
              <p className="text-[11px] text-muted-foreground">Aquisição</p>
              <p className="text-sm font-semibold tabular-nums">
                {formatCurrencyBRL(summary.acquisition_cost_cents)}
              </p>
            </div>
            <div className="rounded-md border border-border p-3">
              <p className="text-[11px] text-muted-foreground">Despesas</p>
              <p className="text-sm font-semibold tabular-nums">
                {formatCurrencyBRL(summary.preparation_costs_cents)}
              </p>
            </div>
            <div className="rounded-md border border-border p-3">
              <p className="text-[11px] text-muted-foreground">Custo Total</p>
              <p className="text-sm font-semibold tabular-nums">
                {formatCurrencyBRL(summary.total_cost_cents)}
              </p>
            </div>
            <div className="rounded-md border border-border p-3">
              <p className="text-[11px] text-muted-foreground">Margem</p>
              <p
                className={`text-sm font-semibold tabular-nums ${
                  summary.estimated_net_margin_cents >= 0 ? "text-emerald-600" : "text-destructive"
                }`}
              >
                {formatCurrencyBRL(summary.estimated_net_margin_cents)}
              </p>
            </div>
          </div>
        )}

        <form onSubmit={handleAddCost} className="grid grid-cols-1 sm:grid-cols-12 gap-2">
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as CarrozCostCategory)}
            className="sm:col-span-3 h-9 rounded-md border border-input bg-background px-2.5 text-xs"
          >
            <option value="preparation">Preparação</option>
            <option value="documentation">Documentação</option>
            <option value="acquisition">Aquisição</option>
            <option value="other">Outros</option>
          </select>
          <Input
            required
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Descrição do gasto"
            className="sm:col-span-5 h-9 text-xs"
          />
          <Input
            required
            value={amountInput}
            onChange={(e) => setAmountInput(e.target.value)}
            placeholder="Valor (R$)"
            className="sm:col-span-2 h-9 text-xs"
          />
          <Button type="submit" size="sm" disabled={saving} className="sm:col-span-2 h-9 gap-1 text-xs">
            <IconPlus size={14} />
            <span>Adicionar</span>
          </Button>
        </form>

        <DataTableCard tableKey="carroz-vehicle-costs">
          {loading ? (
            <div className="p-6 text-center text-xs text-muted-foreground">Carregando...</div>
          ) : !summary || summary.items.length === 0 ? (
            <EmptyState
              title="Nenhum custo lançado"
              description="Adicione despesas de preparação ou documentação acima."
            />
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted-foreground">
                  <th className="py-2 px-3 font-medium">Categoria</th>
                  <th className="py-2 px-3 font-medium">Descrição</th>
                  <th className="py-2 px-3 font-medium">Data</th>
                  <th className="py-2 px-3 font-medium text-right">Valor</th>
                  <th className="py-2 px-3 w-10" />
                </tr>
              </thead>
              <tbody>
                {summary.items.map((item) => (
                  <tr key={item.id} className="border-b border-border/60 last:border-0">
                    <td className="py-2 px-3">{CATEGORY_LABELS[item.category] || item.category}</td>
                    <td className="py-2 px-3">{item.description}</td>
                    <td className="py-2 px-3 tabular-nums">{item.incurred_at}</td>
                    <td className="py-2 px-3 text-right font-medium tabular-nums">
                      {formatCurrencyBRL(item.amount_cents)}
                    </td>
                    <td className="py-2 px-3 text-right">
                      <button
                        type="button"
                        onClick={() => void handleDeleteCost(item.id)}
                        className="text-muted-foreground hover:text-destructive"
                        title="Excluir"
                      >
                        <IconTrash size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </DataTableCard>
      </div>
    </Modal>
  );
};
