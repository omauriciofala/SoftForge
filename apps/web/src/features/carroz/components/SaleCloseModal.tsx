import React, { useEffect, useState } from "react";
import { IconCash } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  carrozApi,
  formatCurrencyBRL,
  formatVehicleUpper,
  type CarrozPessoaOption,
  type CarrozSale,
  type CarrozVehicle,
} from "../carrozApi";

export interface SaleCloseModalProps {
  open: boolean;
  workspaceId: string;
  vehicle: CarrozVehicle | null;
  initialPriceCents?: number;
  proposalId?: string;
  onClose: () => void;
  onSold: (sale: CarrozSale) => void;
}

function parseMoneyToCents(raw: string): number {
  const clean = raw.replace(/\./g, "").replace(",", ".").replace(/[^0-9.]/g, "");
  const val = Number.parseFloat(clean);
  if (!Number.isFinite(val) || val < 0) return 0;
  return Math.round(val * 100);
}

export const SaleCloseModal: React.FC<SaleCloseModalProps> = ({
  open,
  workspaceId,
  vehicle,
  initialPriceCents,
  proposalId,
  onClose,
  onSold,
}) => {
  const [pessoas, setPessoas] = useState<CarrozPessoaOption[]>([]);
  const [buyerPessoaId, setBuyerPessoaId] = useState("");
  const [buyerName, setBuyerName] = useState("");
  const [buyerPhone, setBuyerPhone] = useState("");
  const [buyerEmail, setBuyerEmail] = useState("");
  const [sellerPessoaId, setSellerPessoaId] = useState("");
  const [salePriceInput, setSalePriceInput] = useState("");
  const [commissionInput, setCommissionInput] = useState("0");
  const [paymentMethod, setPaymentMethod] = useState("pix");
  const [notes, setNotes] = useState("");

  // Veículo na troca
  const [hasTradeIn, setHasTradeIn] = useState(false);
  const [tradeBrand, setTradeBrand] = useState("");
  const [tradeModel, setTradeModel] = useState("");
  const [tradeYear, setTradeYear] = useState(String(new Date().getFullYear()));
  const [tradePlate, setTradePlate] = useState("");
  const [tradeValueInput, setTradeValueInput] = useState("");

  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setBuyerPessoaId("");
    setBuyerName("");
    setBuyerPhone("");
    setBuyerEmail("");
    setSellerPessoaId("");
    const baseCents = initialPriceCents ?? vehicle?.asking_price_cents ?? 0;
    setSalePriceInput(baseCents ? (baseCents / 100).toFixed(2).replace(".", ",") : "");
    setCommissionInput("0");
    setPaymentMethod("pix");
    setNotes("");
    setHasTradeIn(false);
    setTradeBrand("");
    setTradeModel("");
    setTradeYear(String(new Date().getFullYear()));
    setTradePlate("");
    setTradeValueInput("");

    carrozApi
      .listPessoas(workspaceId)
      .then(setPessoas)
      .catch(() => setPessoas([]));
  }, [open, workspaceId, vehicle?.id, initialPriceCents]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vehicle) return;
    setErrorMsg(null);
    setSaving(true);
    try {
      const payload: Record<string, unknown> = {
        buyer_pessoa_id: buyerPessoaId || null,
        buyer_name: buyerPessoaId ? null : buyerName.trim() || null,
        buyer_phone: buyerPessoaId ? null : buyerPhone.trim() || null,
        buyer_email: buyerPessoaId ? null : buyerEmail.trim() || null,
        seller_pessoa_id: sellerPessoaId || null,
        proposal_id: proposalId || null,
        sale_price_cents: parseMoneyToCents(salePriceInput),
        commission_cents: parseMoneyToCents(commissionInput),
        payment_method: paymentMethod,
        notes: notes.trim() || null,
      };

      if (hasTradeIn) {
        const parsedYear = Number.parseInt(tradeYear, 10) || new Date().getFullYear();
        payload.trade_in = {
          brand: formatVehicleUpper(tradeBrand).trim(),
          model: formatVehicleUpper(tradeModel).trim(),
          manufacture_year: parsedYear,
          model_year: parsedYear,
          plate: tradePlate.trim().toUpperCase() || null,
          evaluated_value_cents: parseMoneyToCents(tradeValueInput),
        };
      }

      const sale = await carrozApi.sellVehicle(workspaceId, vehicle.id, payload);
      onSold(sale);
      onClose();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao fechar venda."
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconCash size={18} />}
      title={
        vehicle
          ? `Vender — ${formatVehicleUpper(vehicle.brand)} ${formatVehicleUpper(vehicle.model)}`
          : "Vender"
      }
      subtitle={vehicle ? `Pedido: ${formatCurrencyBRL(vehicle.asking_price_cents)}` : undefined}
      footer={
        <div className="flex justify-end gap-2 w-full">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" form="carroz-sale-form" size="sm" disabled={saving}>
            {saving ? "Confirmando..." : "Confirmar"}
          </Button>
        </div>
      }
    >
      <form id="carroz-sale-form" onSubmit={handleSubmit} className="space-y-4">
        {vehicle?.external_source_id && (
          <div className="rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-xs">
            <p className="font-semibold text-foreground">
              Venda de Intermediação (Vitrine Externa)
            </p>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              Garagem parceira:{" "}
              <strong className="text-foreground">
                {vehicle.external_source_summary?.name || "Vitrine Externa"}
              </strong>{" "}
              — custo de aquisição zerado; informe abaixo a comissão fixa da intermediação.
            </p>
          </div>
        )}

        {errorMsg && (
          <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {errorMsg}
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium mb-1">Comprador cadastrado</label>
            <SearchableSelect
              options={pessoas.map((p) => ({
                value: p.id,
                label: p.name,
                subtitle: p.doc_num || p.ct_whatsapp_phone || undefined,
              }))}
              value={buyerPessoaId}
              onChange={setBuyerPessoaId}
              placeholder="Selecionar pessoa..."
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Vendedor</label>
            <SearchableSelect
              options={pessoas.map((p) => ({
                value: p.id,
                label: p.name,
                subtitle: p.ct_whatsapp_phone || undefined,
              }))}
              value={sellerPessoaId}
              onChange={setSellerPessoaId}
              placeholder="Opcional..."
            />
          </div>
        </div>

        {!buyerPessoaId && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-md border border-border p-3 bg-muted/20">
            <div>
              <label className="block text-xs font-medium mb-1">Nome do comprador</label>
              <Input
                required
                value={buyerName}
                onChange={(e) => setBuyerName(e.target.value)}
                placeholder="Nome completo"
                className="h-9 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Telefone</label>
              <Input
                value={buyerPhone}
                onChange={(e) => setBuyerPhone(e.target.value)}
                placeholder="5599999998888"
                className="h-9 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">E-mail</label>
              <Input
                type="email"
                value={buyerEmail}
                onChange={(e) => setBuyerEmail(e.target.value)}
                placeholder="cliente@email.com"
                className="h-9 text-xs"
              />
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-medium mb-1">Valor final (R$)</label>
            <Input
              required
              value={salePriceInput}
              onChange={(e) => setSalePriceInput(e.target.value)}
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Comissão fixa (R$)</label>
            <Input
              required
              value={commissionInput}
              onChange={(e) => setCommissionInput(e.target.value)}
              placeholder="1500,00"
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Pagamento</label>
            <select
              value={paymentMethod}
              onChange={(e) => setPaymentMethod(e.target.value)}
              className="w-full h-9 rounded-md border border-input bg-background px-2.5 text-xs"
            >
              <option value="pix">PIX</option>
              <option value="financing">Financiamento</option>
              <option value="trade_in_pix">Troca + PIX</option>
              <option value="cash">À vista</option>
            </select>
          </div>
        </div>

        <div className="rounded-lg border border-border p-3.5 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-semibold">Veículo na troca</p>
              <p className="text-[11px] text-muted-foreground">
                Entra automaticamente no estoque em Preparação.
              </p>
            </div>
            <Switch checked={hasTradeIn} onCheckedChange={setHasTradeIn} />
          </div>

          {hasTradeIn && (
            <div className="grid grid-cols-1 sm:grid-cols-5 gap-2.5 pt-1">
              <Input
                required
                value={tradeBrand}
                onChange={(e) => setTradeBrand(formatVehicleUpper(e.target.value))}
                placeholder="MARCA"
                className="h-9 text-xs uppercase"
              />
              <Input
                required
                value={tradeModel}
                onChange={(e) => setTradeModel(formatVehicleUpper(e.target.value))}
                placeholder="MODELO"
                className="h-9 text-xs uppercase"
              />
              <Input
                type="number"
                required
                value={tradeYear}
                onChange={(e) => setTradeYear(e.target.value)}
                placeholder="Ano"
                className="h-9 text-xs"
              />
              <Input
                value={tradePlate}
                onChange={(e) => setTradePlate(e.target.value.toUpperCase())}
                placeholder="Placa"
                className="h-9 text-xs uppercase"
              />
              <Input
                required
                value={tradeValueInput}
                onChange={(e) => setTradeValueInput(e.target.value)}
                placeholder="Avaliação (R$)"
                className="h-9 text-xs"
              />
            </div>
          )}
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Observações</label>
          <Input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Condições acordadas na venda"
            className="h-9 text-xs"
          />
        </div>
      </form>
    </Modal>
  );
};
