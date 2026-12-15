import React, { useState } from "react";
import {
  IconArrowLeft,
  IconBrandWhatsapp,
  IconCar,
  IconCheck,
  IconMapPin,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  carrozApi,
  formatCurrencyBRL,
  formatKm,
  type CarrozPublicVehicleDetailResponse,
} from "../carrozApi";

export interface PublicVehicleDetailProps {
  detail: CarrozPublicVehicleDetailResponse;
  onBackToStore: (storeSlug: string) => void;
  onBackToMarketplace: () => void;
}

export const PublicVehicleDetail: React.FC<PublicVehicleDetailProps> = ({
  detail,
  onBackToStore,
  onBackToMarketplace,
}) => {
  const { vehicle, store, photos, fipe_code, fipe_reference_month, description } = detail;
  const [selectedPhotoIdx, setSelectedPhotoIdx] = useState(0);

  // Formulário de interesse e proposta
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [offeredInput, setOfferedInput] = useState("");
  const [financingRequested, setFinancingRequested] = useState(false);
  const [hasTradeIn, setHasTradeIn] = useState(false);
  const [tradeDesc, setTradeDesc] = useState("");
  const [tradeYear, setTradeYear] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const activePhoto = photos[selectedPhotoIdx] || vehicle.cover_photo_url || null;
  const whatsappDigits = (store.whatsapp || store.phone || "").replace(/\D/g, "");
  const whatsappHref = whatsappDigits
    ? `https://wa.me/${whatsappDigits}?text=${encodeURIComponent(
        `Olá ${store.name}, tenho interesse no ${vehicle.brand} ${vehicle.model} ${vehicle.model_year} (${formatCurrencyBRL(
          vehicle.asking_price_cents
        )}).`
      )}`
    : null;

  const handleSubmitLead = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const cleanOffer = offeredInput.replace(/\./g, "").replace(",", ".").replace(/[^0-9.]/g, "");
      const parsedOffer = Number.parseFloat(cleanOffer);
      const offeredCents =
        Number.isFinite(parsedOffer) && parsedOffer > 0 ? Math.round(parsedOffer * 100) : null;

      await carrozApi.sendPublicLead({
        store_slug: store.slug,
        vehicle_id: vehicle.id,
        name: name.trim(),
        phone: phone.trim(),
        email: email.trim() || null,
        message: message.trim() || null,
        source: "storefront",
        offered_price_cents: offeredCents,
        financing_requested: financingRequested,
        has_trade_in: hasTradeIn,
        trade_in_description: hasTradeIn ? tradeDesc.trim() || null : null,
        trade_in_year: hasTradeIn && tradeYear ? Number.parseInt(tradeYear, 10) || null : null,
      });
      setSent(true);
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.message || "Não foi possível enviar seu contato. Tente novamente."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 pb-4 text-xs">
        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={onBackToMarketplace}
            className="inline-flex items-center gap-1.5 text-neutral-500 hover:text-neutral-950"
          >
            <IconArrowLeft size={14} />
            Marketplace
          </button>
          <span className="text-neutral-300">/</span>
          <button
            type="button"
            onClick={() => onBackToStore(store.slug)}
            className="font-medium text-neutral-950 hover:underline"
          >
            {store.name}
          </button>
        </div>
        <span className="uppercase tracking-[0.14em] text-[11px] text-neutral-500">
          {[store.city, store.state].filter(Boolean).join(" · ")}
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
        {/* Coluna Esquerda (7 cols): Galeria + Ficha Técnica */}
        <div className="lg:col-span-7 space-y-6">
          <div className="border border-neutral-200 bg-neutral-100 aspect-[16/10] overflow-hidden">
            {activePhoto ? (
              <img
                src={activePhoto}
                alt={`${vehicle.brand} ${vehicle.model}`}
                className="h-full w-full object-cover"
              />
            ) : (
              <div className="h-full w-full flex items-center justify-center text-neutral-300">
                <IconCar size={56} stroke={1.1} />
              </div>
            )}
          </div>

          {photos.length > 1 && (
            <div className="grid grid-cols-5 sm:grid-cols-6 gap-2">
              {photos.map((url, idx) => (
                <button
                  key={url}
                  type="button"
                  onClick={() => setSelectedPhotoIdx(idx)}
                  className={`aspect-[4/3] overflow-hidden border ${
                    idx === selectedPhotoIdx ? "border-neutral-950" : "border-neutral-200 opacity-70"
                  }`}
                >
                  <img src={url} alt={`Foto ${idx + 1}`} className="h-full w-full object-cover" />
                </button>
              ))}
            </div>
          )}

          {/* Ficha Técnica */}
          <div className="border-t border-neutral-950 pt-5 space-y-4">
            <h2 className="text-xs font-semibold uppercase tracking-[0.16em] text-neutral-950">
              Especificações
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 border-b border-neutral-200 pb-5 text-xs">
              <div>
                <p className="text-neutral-500">Ano</p>
                <p className="font-medium text-neutral-950 tabular-nums mt-0.5">
                  {vehicle.manufacture_year}/{vehicle.model_year}
                </p>
              </div>
              <div>
                <p className="text-neutral-500">Quilometragem</p>
                <p className="font-medium text-neutral-950 tabular-nums mt-0.5">
                  {formatKm(vehicle.mileage_km)}
                </p>
              </div>
              <div>
                <p className="text-neutral-500">Câmbio</p>
                <p className="font-medium text-neutral-950 mt-0.5">
                  {vehicle.transmission || "-"}
                </p>
              </div>
              <div>
                <p className="text-neutral-500">Combustível</p>
                <p className="font-medium text-neutral-950 mt-0.5">{vehicle.fuel || "-"}</p>
              </div>
              <div>
                <p className="text-neutral-500">Cor</p>
                <p className="font-medium text-neutral-950 mt-0.5">{vehicle.color || "-"}</p>
              </div>
              <div>
                <p className="text-neutral-500">Referência FIPE</p>
                <p className="font-medium text-neutral-950 tabular-nums mt-0.5">
                  {vehicle.fipe_price_cents ? formatCurrencyBRL(vehicle.fipe_price_cents) : "-"}
                </p>
              </div>
            </div>

            {fipe_code && (
              <p className="text-[11px] text-neutral-500 tabular-nums">
                Código FIPE {fipe_code}
                {fipe_reference_month ? ` · ${fipe_reference_month}` : ""}
              </p>
            )}

            {description && (
              <div className="space-y-2 pt-2">
                <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-neutral-950">
                  Descrição
                </h3>
                <p className="text-sm text-neutral-700 leading-relaxed whitespace-pre-line">
                  {description}
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Coluna Direita (5 cols): Preço, WhatsApp e Formulário de Interesse */}
        <div className="lg:col-span-5 space-y-6">
          <div className="border border-neutral-950 p-6 space-y-4 bg-white">
            <div>
              <p className="text-[11px] uppercase tracking-[0.16em] text-neutral-500">
                {vehicle.brand}
              </p>
              <h1 className="text-2xl font-semibold tracking-tight text-neutral-950 mt-1">
                {vehicle.model}
                {vehicle.version ? ` ${vehicle.version}` : ""}
              </h1>
            </div>

            <div className="pt-3 border-t border-neutral-200">
              <p className="text-3xl font-semibold tracking-tight text-neutral-950 tabular-nums">
                {formatCurrencyBRL(vehicle.asking_price_cents)}
              </p>
              {vehicle.fipe_price_cents && (
                <p className="text-xs text-neutral-500 tabular-nums mt-1">
                  Tabela FIPE: {formatCurrencyBRL(vehicle.fipe_price_cents)}
                </p>
              )}
            </div>

            {whatsappHref && (
              <a
                href={whatsappHref}
                target="_blank"
                rel="noopener noreferrer"
                className="w-full h-11 bg-neutral-950 text-white hover:bg-neutral-800 inline-flex items-center justify-center gap-2 text-xs font-semibold uppercase tracking-[0.14em]"
              >
                <IconBrandWhatsapp size={16} />
                <span>WhatsApp</span>
              </a>
            )}

            <div className="pt-3 border-t border-neutral-200 flex items-center justify-between text-xs">
              <div>
                <p className="font-semibold text-neutral-950">{store.name}</p>
                {store.address && (
                  <p className="text-neutral-500 inline-flex items-center gap-1 mt-0.5">
                    <IconMapPin size={12} />
                    <span>{store.address}</span>
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => onBackToStore(store.slug)}
                className="text-xs font-medium underline text-neutral-950"
              >
                Estoque
              </button>
            </div>
          </div>

          <div className="border border-neutral-200 p-6 bg-white">
            <h2 className="text-xs font-semibold uppercase tracking-[0.16em] text-neutral-950 mb-4">
              Proposta
            </h2>

            {sent ? (
              <div className="border border-neutral-950 bg-neutral-50 p-4 space-y-2 text-xs">
                <div className="inline-flex items-center gap-1.5 font-semibold text-neutral-950">
                  <IconCheck size={15} />
                  <span>Contato enviado</span>
                </div>
                <p className="text-neutral-600">
                  A revenda {store.name} recebeu sua mensagem e retornará em breve.
                </p>
              </div>
            ) : (
              <form onSubmit={handleSubmitLead} className="space-y-3">
                {errorMsg && (
                  <div className="border border-neutral-950 bg-neutral-100 px-3 py-2 text-xs">
                    {errorMsg}
                  </div>
                )}
                <div>
                  <label className="block text-xs text-neutral-700 mb-1">Nome</label>
                  <Input
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Seu nome"
                    className="rounded-none border-neutral-300 h-9 text-xs"
                  />
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-neutral-700 mb-1">Telefone</label>
                    <Input
                      required
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      placeholder="(99) 99999-9999"
                      className="rounded-none border-neutral-300 h-9 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-neutral-700 mb-1">E-mail</label>
                    <Input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="Opcional"
                      className="rounded-none border-neutral-300 h-9 text-xs"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs text-neutral-700 mb-1">Oferta (R$)</label>
                  <Input
                    value={offeredInput}
                    onChange={(e) => setOfferedInput(e.target.value)}
                    placeholder="Opcional"
                    className="rounded-none border-neutral-300 h-9 text-xs"
                  />
                </div>
                <div className="flex items-center gap-4 text-xs text-neutral-700 pt-1">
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
                    Troca
                  </label>
                </div>

                {hasTradeIn && (
                  <div className="grid grid-cols-3 gap-2">
                    <Input
                      value={tradeDesc}
                      onChange={(e) => setTradeDesc(e.target.value)}
                      placeholder="Veículo na troca"
                      className="col-span-2 rounded-none border-neutral-300 h-9 text-xs"
                    />
                    <Input
                      type="number"
                      value={tradeYear}
                      onChange={(e) => setTradeYear(e.target.value)}
                      placeholder="Ano"
                      className="rounded-none border-neutral-300 h-9 text-xs"
                    />
                  </div>
                )}

                <div>
                  <label className="block text-xs text-neutral-700 mb-1">Mensagem</label>
                  <textarea
                    rows={3}
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    placeholder="Gostaria de agendar visita ou confirmar disponibilidade."
                    className="w-full border border-neutral-300 bg-white px-3 py-2 text-xs"
                  />
                </div>

                <Button
                  type="submit"
                  disabled={submitting}
                  className="w-full rounded-none bg-neutral-950 text-white hover:bg-neutral-800 h-10 text-xs font-semibold uppercase tracking-[0.14em]"
                >
                  {submitting ? "Enviando..." : "Enviar"}
                </Button>
              </form>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
