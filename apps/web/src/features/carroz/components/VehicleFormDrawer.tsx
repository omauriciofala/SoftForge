import React, { useEffect, useState } from "react";
import {
  IconCar,
  IconCheck,
  IconPhotoPlus,
  IconSearch,
  IconStar,
  IconTrash,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  carrozApi,
  formatCurrencyBRL,
  formatVehicleUpper,
  type CarrozVehicle,
  type CarrozVehiclePhoto,
  type CarrozVehicleStatus,
  type CarrozVehicleType,
  type FipeBrandItem,
  type FipeModelItem,
  type FipePriceItem,
  type FipeYearItem,
} from "../carrozApi";

export interface VehicleFormDrawerProps {
  open: boolean;
  workspaceId: string;
  vehicle: CarrozVehicle | null;
  onClose: () => void;
  onSaved: (saved: CarrozVehicle) => void;
}

function parseMoneyInputToCents(raw: string): number {
  const clean = raw.replace(/\./g, "").replace(",", ".").replace(/[^0-9.]/g, "");
  const num = Number.parseFloat(clean);
  if (!Number.isFinite(num) || num < 0) return 0;
  return Math.round(num * 100);
}

function centsToInput(cents: number | null | undefined): string {
  if (!cents) return "";
  return (cents / 100).toFixed(2).replace(".", ",");
}

export const VehicleFormDrawer: React.FC<VehicleFormDrawerProps> = ({
  open,
  workspaceId,
  vehicle,
  onClose,
  onSaved,
}) => {
  const isEditing = Boolean(vehicle?.id);

  const [status, setStatus] = useState<CarrozVehicleStatus>("preparation");
  const [vehicleType, setVehicleType] = useState<CarrozVehicleType>("carros");
  const [brand, setBrand] = useState("");
  const [model, setModel] = useState("");
  const [version, setVersion] = useState("");
  const [manufactureYear, setManufactureYear] = useState(String(new Date().getFullYear()));
  const [modelYear, setModelYear] = useState(String(new Date().getFullYear()));
  const [color, setColor] = useState("");
  const [fuel, setFuel] = useState("");
  const [transmission, setTransmission] = useState("");
  const [mileageKm, setMileageKm] = useState("0");
  const [plate, setPlate] = useState("");
  const [renavam, setRenavam] = useState("");
  const [chassis, setChassis] = useState("");
  const [fipeCode, setFipeCode] = useState("");
  const [fipePriceCents, setFipePriceCents] = useState<number | null>(null);
  const [fipeRefMonth, setFipeRefMonth] = useState("");
  const [askingPriceInput, setAskingPriceInput] = useState("");
  const [acquisitionCostInput, setAcquisitionCostInput] = useState("");
  const [description, setDescription] = useState("");

  // Consulta FIPE
  const [fipeBrands, setFipeBrands] = useState<FipeBrandItem[]>([]);
  const [selectedBrandCode, setSelectedBrandCode] = useState("");
  const [fipeModels, setFipeModels] = useState<FipeModelItem[]>([]);
  const [selectedModelCode, setSelectedModelCode] = useState("");
  const [fipeYears, setFipeYears] = useState<FipeYearItem[]>([]);
  const [selectedYearCode, setSelectedYearCode] = useState("");
  const [fipePrices, setFipePrices] = useState<FipePriceItem[]>([]);
  const [fipeLoading, setFipeLoading] = useState(false);

  // Fotos
  const [photos, setPhotos] = useState(vehicle?.photos || []);
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [uploadingPhoto, setUploadingPhoto] = useState(false);

  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setPendingFiles([]);
    setFipePrices([]);
    if (vehicle) {
      setStatus(vehicle.status);
      setVehicleType(vehicle.vehicle_type);
      setBrand(formatVehicleUpper(vehicle.brand));
      setModel(formatVehicleUpper(vehicle.model));
      setVersion(formatVehicleUpper(vehicle.version));
      setManufactureYear(String(vehicle.manufacture_year));
      setModelYear(String(vehicle.model_year));
      setColor(vehicle.color || "");
      setFuel(vehicle.fuel || "");
      setTransmission(vehicle.transmission || "");
      setMileageKm(String(vehicle.mileage_km));
      setPlate(vehicle.plate || "");
      setRenavam(vehicle.renavam || "");
      setChassis(vehicle.chassis || "");
      setFipeCode(vehicle.fipe_code || "");
      setFipePriceCents(vehicle.fipe_price_cents ?? null);
      setFipeRefMonth(vehicle.fipe_reference_month || "");
      setAskingPriceInput(centsToInput(vehicle.asking_price_cents));
      setAcquisitionCostInput(centsToInput(vehicle.acquisition_cost_cents));
      setDescription(vehicle.description || "");
      setPhotos(vehicle.photos || []);
    } else {
      const y = String(new Date().getFullYear());
      setStatus("preparation");
      setVehicleType("carros");
      setBrand("");
      setModel("");
      setVersion("");
      setManufactureYear(y);
      setModelYear(y);
      setColor("");
      setFuel("");
      setTransmission("");
      setMileageKm("0");
      setPlate("");
      setRenavam("");
      setChassis("");
      setFipeCode("");
      setFipePriceCents(null);
      setFipeRefMonth("");
      setAskingPriceInput("");
      setAcquisitionCostInput("");
      setDescription("");
      setPhotos([]);
    }
  }, [open, vehicle]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setSelectedBrandCode("");
    setFipeModels([]);
    setSelectedModelCode("");
    setFipeYears([]);
    setSelectedYearCode("");
    carrozApi
      .getFipeBrands(vehicleType)
      .then((data) => {
        if (active) setFipeBrands(data);
      })
      .catch(() => {
        if (active) setFipeBrands([]);
      });
    return () => {
      active = false;
    };
  }, [open, vehicleType]);

  useEffect(() => {
    if (!selectedBrandCode) {
      setFipeModels([]);
      setSelectedModelCode("");
      setFipeYears([]);
      setSelectedYearCode("");
      return;
    }
    let active = true;
    setFipeLoading(true);
    setSelectedModelCode("");
    setFipeYears([]);
    setSelectedYearCode("");
    carrozApi
      .getFipeModels(vehicleType, selectedBrandCode)
      .then((data) => {
        if (active) setFipeModels(data);
      })
      .catch(() => {
        if (active) setFipeModels([]);
      })
      .finally(() => {
        if (active) setFipeLoading(false);
      });
    return () => {
      active = false;
    };
  }, [vehicleType, selectedBrandCode]);

  useEffect(() => {
    if (!selectedBrandCode || !selectedModelCode) {
      setFipeYears([]);
      setSelectedYearCode("");
      return;
    }
    let active = true;
    setFipeLoading(true);
    setSelectedYearCode("");
    carrozApi
      .getFipeYears(vehicleType, selectedBrandCode, selectedModelCode)
      .then((data) => {
        if (active) setFipeYears(data);
      })
      .catch(() => {
        if (active) setFipeYears([]);
      })
      .finally(() => {
        if (active) setFipeLoading(false);
      });
    return () => {
      active = false;
    };
  }, [vehicleType, selectedBrandCode, selectedModelCode]);

  const handleSelectFipeYear = async (yearCode: string) => {
    setSelectedYearCode(yearCode);
    if (!selectedBrandCode || !selectedModelCode || !yearCode) return;
    setFipeLoading(true);
    setErrorMsg(null);
    try {
      const detail = await carrozApi.getFipeDetails(
        vehicleType,
        selectedBrandCode,
        selectedModelCode,
        yearCode
      );
      setBrand(formatVehicleUpper(detail.marca));
      setModel(formatVehicleUpper(detail.modelo));
      if (detail.ano_modelo) {
        setModelYear(String(detail.ano_modelo));
        setManufactureYear((prev) =>
          !prev || prev === String(new Date().getFullYear()) ? String(detail.ano_modelo) : prev
        );
      }
      if (detail.combustivel) setFuel(detail.combustivel);
      if (detail.codigo_fipe) setFipeCode(detail.codigo_fipe);
      if (detail.price_cents) setFipePriceCents(detail.price_cents);
      if (detail.mes_referencia) setFipeRefMonth(detail.mes_referencia);
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.message || "Não foi possível consultar os detalhes FIPE do ano selecionado."
      );
    } finally {
      setFipeLoading(false);
    }
  };

  const handleLookupFipeCode = async () => {
    const code = fipeCode.trim();
    if (!code) return;
    setFipeLoading(true);
    setErrorMsg(null);
    try {
      const items = await carrozApi.getFipePrice(code);
      setFipePrices(items);
      if (items.length > 0) {
        const first = items[0];
        if (!brand.trim()) setBrand(formatVehicleUpper(first.marca));
        if (!model.trim()) setModel(formatVehicleUpper(first.modelo));
        if (first.price_cents) setFipePriceCents(first.price_cents);
        if (first.mes_referencia) setFipeRefMonth(first.mes_referencia);
        if (first.combustivel && !fuel.trim()) setFuel(first.combustivel);
      }
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.message || "Não foi possível consultar o código FIPE informado."
      );
    } finally {
      setFipeLoading(false);
    }
  };

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const list = Array.from(files);
    if (!vehicle?.id) {
      setPendingFiles((prev) => [...prev, ...list]);
      return;
    }
    setUploadingPhoto(true);
    setErrorMsg(null);
    try {
      const uploaded: CarrozVehiclePhoto[] = [];
      for (const file of list) {
        const photo = await carrozApi.uploadVehiclePhoto(
          workspaceId,
          vehicle.id,
          file,
          photos.length === 0 && uploaded.length === 0
        );
        uploaded.push(photo);
      }
      setPhotos((prev) => [...prev, ...uploaded]);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.message || "Falha ao enviar fotos do veículo.");
    } finally {
      setUploadingPhoto(false);
    }
  };

  const handleSetCover = async (photoId: string) => {
    if (!vehicle?.id) return;
    const updated = await carrozApi.updateVehiclePhoto(workspaceId, vehicle.id, photoId, {
      is_cover: true,
    });
    setPhotos((prev) => prev.map((p) => ({ ...p, is_cover: p.id === updated.id })));
  };

  const handleDeletePhoto = async (photoId: string) => {
    if (!vehicle?.id) return;
    await carrozApi.deleteVehiclePhoto(workspaceId, vehicle.id, photoId);
    setPhotos((prev) => prev.filter((p) => p.id !== photoId));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSaving(true);
    try {
      const payload = {
        status,
        vehicle_type: vehicleType,
        brand: formatVehicleUpper(brand).trim(),
        model: formatVehicleUpper(model).trim(),
        version: formatVehicleUpper(version).trim() || null,
        manufacture_year: Number.parseInt(manufactureYear, 10) || new Date().getFullYear(),
        model_year: Number.parseInt(modelYear, 10) || new Date().getFullYear(),
        color: color.trim() || null,
        fuel: fuel.trim() || null,
        transmission: transmission.trim() || null,
        mileage_km: Number.parseInt(mileageKm, 10) || 0,
        plate: plate.trim().toUpperCase() || null,
        renavam: renavam.trim() || null,
        chassis: chassis.trim().toUpperCase() || null,
        fipe_code: fipeCode.trim() || null,
        fipe_price_cents: fipePriceCents,
        fipe_reference_month: fipeRefMonth.trim() || null,
        asking_price_cents: parseMoneyInputToCents(askingPriceInput),
        acquisition_cost_cents: parseMoneyInputToCents(acquisitionCostInput),
        description: description.trim() || null,
      };

      let saved = isEditing && vehicle
        ? await carrozApi.updateVehicle(workspaceId, vehicle.id, payload)
        : await carrozApi.createVehicle(workspaceId, payload);

      if (!isEditing && pendingFiles.length > 0) {
        for (let idx = 0; idx < pendingFiles.length; idx += 1) {
          await carrozApi.uploadVehiclePhoto(workspaceId, saved.id, pendingFiles[idx], idx === 0);
        }
        const refreshed = await carrozApi.listVehicles(workspaceId);
        const found = refreshed.find((v) => v.id === saved.id);
        if (found) saved = found;
      }

      onSaved(saved);
      onClose();
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao salvar veículo."
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="xl"
      icon={<IconCar size={18} />}
      title={
        isEditing && vehicle
          ? `Editar ${formatVehicleUpper(vehicle.brand)} ${formatVehicleUpper(vehicle.model)}`
          : "Novo Veículo"
      }
      subtitle="Estoque, referência Tabela FIPE e galeria"
      footer={
        <div className="flex items-center justify-end gap-2 w-full">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" form="carroz-vehicle-form" size="sm" disabled={saving}>
            {saving ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <form id="carroz-vehicle-form" onSubmit={handleSubmit} className="space-y-5">
        {errorMsg && (
          <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {errorMsg}
          </div>
        )}

        {/* Consulta FIPE */}
        <div className="rounded-lg border border-border p-3.5 space-y-3 bg-muted/20">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-foreground">Consulta Tabela FIPE</span>
            {fipePriceCents !== null && (
              <span className="text-xs font-semibold text-primary">
                FIPE: {formatCurrencyBRL(fipePriceCents)}
                {fipeRefMonth ? ` (${fipeRefMonth})` : ""}
              </span>
            )}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-5 gap-2.5">
            <select
              value={vehicleType}
              onChange={(e) => setVehicleType(e.target.value as CarrozVehicleType)}
              className="h-9 rounded-md border border-input bg-background px-2.5 text-xs"
            >
              <option value="carros">Carros</option>
              <option value="motos">Motos</option>
              <option value="caminhoes">Caminhões</option>
            </select>
            <SearchableSelect
              options={fipeBrands.map((b) => ({ value: b.valor, label: formatVehicleUpper(b.nome) }))}
              value={selectedBrandCode}
              onChange={(val) => {
                setSelectedBrandCode(val);
                const found = fipeBrands.find((b) => b.valor === val);
                if (found) setBrand(formatVehicleUpper(found.nome));
              }}
              placeholder="Marca FIPE..."
            />
            <SearchableSelect
              options={fipeModels.map((m) => ({
                value: m.valor || m.modelo,
                label: formatVehicleUpper(m.modelo),
              }))}
              value={selectedModelCode}
              onChange={(val) => {
                const found = fipeModels.find((m) => (m.valor || m.modelo) === val);
                if (found) setModel(formatVehicleUpper(found.modelo));
                setSelectedModelCode(found?.valor ? found.valor : "");
              }}
              placeholder={fipeLoading ? "Carregando..." : "Modelo FIPE..."}
            />
            <SearchableSelect
              options={fipeYears.map((y) => ({ value: y.valor, label: y.nome }))}
              value={selectedYearCode}
              onChange={(val) => {
                void handleSelectFipeYear(val);
              }}
              placeholder={selectedModelCode ? "Ano FIPE..." : "Selecione modelo..."}
            />
            <div className="flex gap-1.5">
              <Input
                value={fipeCode}
                onChange={(e) => setFipeCode(e.target.value)}
                placeholder="Código FIPE"
                className="h-9 text-xs"
              />
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleLookupFipeCode}
                disabled={fipeLoading || !fipeCode.trim()}
                className="h-9 px-2.5 shrink-0"
                title="Consultar preço"
              >
                <IconSearch size={14} />
              </Button>
            </div>
          </div>

          {fipePrices.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {fipePrices.map((fp) => (
                <button
                  key={`${fp.ano_modelo}-${fp.combustivel}`}
                  type="button"
                  onClick={() => {
                    setBrand(formatVehicleUpper(fp.marca));
                    setModel(formatVehicleUpper(fp.modelo));
                    setModelYear(String(fp.ano_modelo));
                    setFuel(fp.combustivel);
                    setFipeCode(fp.codigo_fipe);
                    setFipeRefMonth(fp.mes_referencia);
                    if (fp.price_cents) setFipePriceCents(fp.price_cents);
                  }}
                  className="rounded border border-border bg-background px-2.5 py-1 text-[11px] hover:border-primary"
                >
                  {fp.ano_modelo} · {fp.combustivel} · {fp.valor}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Dados Principais */}
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
          <div>
            <label className="block text-xs font-medium mb-1">Marca</label>
            <Input
              required
              value={brand}
              onChange={(e) => setBrand(formatVehicleUpper(e.target.value))}
              placeholder="TOYOTA"
              className="h-9 text-xs uppercase"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Modelo</label>
            <Input
              required
              value={model}
              onChange={(e) => setModel(formatVehicleUpper(e.target.value))}
              placeholder="COROLLA"
              className="h-9 text-xs uppercase"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Versão</label>
            <Input
              value={version}
              onChange={(e) => setVersion(formatVehicleUpper(e.target.value))}
              placeholder="XEI 2.0 FLEX"
              className="h-9 text-xs uppercase"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Status</label>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value as CarrozVehicleStatus)}
              disabled={vehicle?.status === "sold"}
              className="w-full h-9 rounded-md border border-input bg-background px-2.5 text-xs"
            >
              <option value="preparation">Preparação</option>
              <option value="available">Disponível</option>
              <option value="reserved">Reservado</option>
              {vehicle?.status === "sold" && <option value="sold">Vendido</option>}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3">
          <div>
            <label className="block text-xs font-medium mb-1">Fabricação</label>
            <Input
              type="number"
              required
              value={manufactureYear}
              onChange={(e) => setManufactureYear(e.target.value)}
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Modelo</label>
            <Input
              type="number"
              required
              value={modelYear}
              onChange={(e) => setModelYear(e.target.value)}
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Km</label>
            <Input
              type="number"
              min={0}
              value={mileageKm}
              onChange={(e) => setMileageKm(e.target.value)}
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Cor</label>
            <Input
              value={color}
              onChange={(e) => setColor(e.target.value)}
              placeholder="Preto"
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Combustível</label>
            <Input
              value={fuel}
              onChange={(e) => setFuel(e.target.value)}
              placeholder="Flex"
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Câmbio</label>
            <Input
              value={transmission}
              onChange={(e) => setTransmission(e.target.value)}
              placeholder="Automático"
              className="h-9 text-xs"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-5 gap-3">
          <div>
            <label className="block text-xs font-medium mb-1">Placa</label>
            <Input
              value={plate}
              onChange={(e) => setPlate(e.target.value.toUpperCase())}
              placeholder="ABC1D23"
              className="h-9 text-xs uppercase"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Renavam</label>
            <Input
              value={renavam}
              onChange={(e) => setRenavam(e.target.value)}
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Chassi</label>
            <Input
              value={chassis}
              onChange={(e) => setChassis(e.target.value.toUpperCase())}
              className="h-9 text-xs uppercase"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Aquisição (R$)</label>
            <Input
              value={acquisitionCostInput}
              onChange={(e) => setAcquisitionCostInput(e.target.value)}
              placeholder="95000,00"
              className="h-9 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Venda (R$)</label>
            <Input
              required
              value={askingPriceInput}
              onChange={(e) => setAskingPriceInput(e.target.value)}
              placeholder="112000,00"
              className="h-9 text-xs"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Observações</label>
          <textarea
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Diferenciais, revisões e histórico do veículo..."
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
          />
        </div>

        {/* Galeria de Fotos */}
        <div className="rounded-lg border border-border p-3.5 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold">Galeria</span>
            <label className="inline-flex items-center gap-1.5 cursor-pointer rounded-md border border-input bg-background px-2.5 py-1.5 text-xs font-medium hover:bg-muted">
              <IconPhotoPlus size={14} />
              <span>{uploadingPhoto ? "Enviando..." : "Adicionar"}</span>
              <input
                type="file"
                accept="image/*"
                multiple
                className="hidden"
                onChange={(e) => void handleUploadFiles(e.target.files)}
              />
            </label>
          </div>

          {photos.length > 0 && (
            <div className="grid grid-cols-3 sm:grid-cols-5 gap-2.5">
              {photos.map((photo) => (
                <div
                  key={photo.id}
                  className="relative group rounded-md border border-border overflow-hidden bg-muted aspect-[4/3]"
                >
                  <img
                    src={photo.url || photo.public_url || undefined}
                    alt="Foto do veículo"
                    className="h-full w-full object-cover"
                  />
                  <div className="absolute inset-x-0 bottom-0 bg-black/65 px-1.5 py-1 flex items-center justify-between text-white">
                    <button
                      type="button"
                      onClick={() => void handleSetCover(photo.id)}
                      className={`inline-flex items-center gap-1 text-[10px] ${
                        photo.is_cover ? "text-amber-300 font-semibold" : "text-white/80 hover:text-white"
                      }`}
                    >
                      {photo.is_cover ? <IconCheck size={12} /> : <IconStar size={12} />}
                      <span>{photo.is_cover ? "Capa" : "Definir"}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeletePhoto(photo.id)}
                      className="text-white/80 hover:text-red-300"
                      title="Remover"
                    >
                      <IconTrash size={12} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {pendingFiles.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {pendingFiles.length} foto(s) pronta(s) para envio ao salvar.
            </p>
          )}
        </div>
      </form>
    </Modal>
  );
};
