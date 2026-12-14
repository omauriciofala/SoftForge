import React, { useEffect, useState } from "react";
import { IconBrandWhatsapp, IconCar, IconMapPin, IconSearch } from "@tabler/icons-react";
import { Input } from "@/components/ui/input";
import { updateDocumentFavicon, updateDocumentTitle, useRouter } from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";
import {
  carrozApi,
  type CarrozPublicMarketplaceResponse,
  type CarrozPublicStoreDetailResponse,
  type CarrozPublicVehicleDetailResponse,
} from "./carrozApi";
import { PublicVehicleCard } from "./components/PublicVehicleCard";
import { PublicVehicleDetail } from "./components/PublicVehicleDetail";

export const PublicCarrozPortalPage: React.FC = () => {
  const { segments, navigate } = useRouter();
  const { user } = useAuth();

  const storeSlug = segments[0] || "";
  const vehicleSlug = segments[1] || "";

  // Estado Marketplace (/)
  const [marketplace, setMarketplace] = useState<CarrozPublicMarketplaceResponse | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [brandFilter, setBrandFilter] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [sortOrder, setSortOrder] = useState("recent");

  // Estado Loja (/<slug>) e Detalhe (/<slug>/<veiculo>)
  const [storeDetail, setStoreDetail] = useState<CarrozPublicStoreDetailResponse | null>(null);
  const [vehicleDetail, setVehicleDetail] = useState<CarrozPublicVehicleDetailResponse | null>(null);

  const [loading, setLoading] = useState(false);
  const [notFoundMsg, setNotFoundMsg] = useState<string | null>(null);

  useEffect(() => {
    updateDocumentFavicon(IconCar, "#09090b");
  }, []);

  useEffect(() => {
    let active = true;
    setNotFoundMsg(null);

    if (!storeSlug) {
      updateDocumentTitle("Carroz — Catálogo de Veículos");
      setLoading(true);
      carrozApi
        .getPublicMarketplace({
          q: searchQuery.trim() || undefined,
          brand: brandFilter || undefined,
          state: stateFilter || undefined,
          sort: sortOrder,
        })
        .then((res) => {
          if (active) setMarketplace(res);
        })
        .catch(() => {
          if (active) setMarketplace({ total: 0, page: 1, page_size: 24, items: [], brands: [], states: [] });
        })
        .finally(() => {
          if (active) setLoading(false);
        });
      return () => {
        active = false;
      };
    }

    if (storeSlug && !vehicleSlug) {
      setLoading(true);
      setVehicleDetail(null);
      carrozApi
        .getPublicStore(storeSlug)
        .then((res) => {
          if (active) {
            setStoreDetail(res);
            updateDocumentTitle(`${res.store.name} — Carroz`);
          }
        })
        .catch(() => {
          if (active) {
            setStoreDetail(null);
            setNotFoundMsg("Revenda não encontrada.");
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
      return () => {
        active = false;
      };
    }

    setLoading(true);
    carrozApi
      .getPublicVehicle(storeSlug, vehicleSlug)
      .then((res) => {
        if (active) {
          setVehicleDetail(res);
          updateDocumentTitle(
            `${res.vehicle.brand} ${res.vehicle.model} — ${res.store.name}`
          );
        }
      })
      .catch(() => {
        if (active) {
          setVehicleDetail(null);
          setNotFoundMsg("Veículo não encontrado.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [storeSlug, vehicleSlug, searchQuery, brandFilter, stateFilter, sortOrder]);

  const handleOpenVehicle = (sSlug: string, vSlug: string) => {
    navigate(`/${sSlug}/${vSlug}`);
  };

  return (
    <div className="min-h-screen bg-white text-neutral-950 flex flex-col">
      {/* Cabeçalho Suíço Monocromático */}
      <header className="border-b border-neutral-950 bg-white sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between gap-4">
          <button
            type="button"
            onClick={() => navigate("/")}
            className="inline-flex items-center gap-2.5 text-sm font-semibold tracking-[0.2em] uppercase text-neutral-950"
          >
            <span className="inline-flex h-8 w-8 items-center justify-center bg-neutral-950 text-white">
              <IconCar size={16} stroke={1.8} />
            </span>
            CARROZ
          </button>

          <nav className="flex items-center gap-4 text-xs font-semibold uppercase tracking-[0.12em]">
            {user ? (
              <button
                type="button"
                onClick={() => navigate("/painel")}
                className="bg-neutral-950 text-white px-4 py-2 hover:bg-neutral-800"
              >
                Painel
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => navigate("/entrar")}
                  className="text-neutral-700 hover:text-neutral-950"
                >
                  Entrar
                </button>
                <button
                  type="button"
                  onClick={() => navigate("/criar-conta")}
                  className="bg-neutral-950 text-white px-4 py-2 hover:bg-neutral-800"
                >
                  Anunciar
                </button>
              </>
            )}
          </nav>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-6 py-10">
        {notFoundMsg ? (
          <div className="border border-neutral-950 p-10 text-center space-y-4">
            <p className="text-lg font-semibold">{notFoundMsg}</p>
            <button
              type="button"
              onClick={() => navigate("/")}
              className="bg-neutral-950 text-white px-5 py-2.5 text-xs font-semibold uppercase tracking-[0.14em]"
            >
              Catálogo
            </button>
          </div>
        ) : storeSlug && vehicleSlug ? (
          loading || !vehicleDetail ? (
            <div className="py-16 text-center text-xs uppercase tracking-widest text-neutral-500">
              Carregando veículo...
            </div>
          ) : (
            <PublicVehicleDetail
              detail={vehicleDetail}
              onBackToStore={(s) => navigate(`/${s}`)}
              onBackToMarketplace={() => navigate("/")}
            />
          )
        ) : storeSlug ? (
          loading || !storeDetail ? (
            <div className="py-16 text-center text-xs uppercase tracking-widest text-neutral-500">
              Carregando revenda...
            </div>
          ) : (
            <div className="space-y-8">
              <section className="border-b border-neutral-950 pb-6 grid grid-cols-1 md:grid-cols-12 gap-6 items-end">
                <div className="md:col-span-8 space-y-2">
                  <p className="text-[11px] uppercase tracking-[0.18em] text-neutral-500">
                    Revenda Autorizada
                  </p>
                  <h1 className="text-3xl md:text-4xl font-semibold tracking-tight text-neutral-950">
                    {storeDetail.store.name}
                  </h1>
                  <div className="flex flex-wrap items-center gap-4 text-xs text-neutral-600">
                    {(storeDetail.store.city || storeDetail.store.state) && (
                      <span className="inline-flex items-center gap-1">
                        <IconMapPin size={14} />
                        {[storeDetail.store.city, storeDetail.store.state]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    )}
                    {storeDetail.store.address && <span>{storeDetail.store.address}</span>}
                  </div>
                  {storeDetail.store.description && (
                    <p className="text-sm text-neutral-600 max-w-2xl pt-1">
                      {storeDetail.store.description}
                    </p>
                  )}
                </div>

                <div className="md:col-span-4 flex md:justify-end items-center gap-3">
                  {storeDetail.store.whatsapp && (
                    <a
                      href={`https://wa.me/${storeDetail.store.whatsapp.replace(/\D/g, "")}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="bg-neutral-950 text-white px-5 py-2.5 inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] hover:bg-neutral-800"
                    >
                      <IconBrandWhatsapp size={16} />
                      <span>WhatsApp</span>
                    </a>
                  )}
                </div>
              </section>

              {storeDetail.vehicles.length === 0 ? (
                <div className="border border-neutral-200 p-12 text-center text-xs text-neutral-500 uppercase tracking-widest">
                  Nenhum veículo disponível nesta revenda
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
                  {storeDetail.vehicles.map((veh) => (
                    <PublicVehicleCard
                      key={veh.id}
                      vehicle={veh}
                      showStore={false}
                      onSelect={handleOpenVehicle}
                    />
                  ))}
                </div>
              )}
            </div>
          )
        ) : (
          <div className="space-y-8">
            <section className="border-b border-neutral-950 pb-6 grid grid-cols-1 md:grid-cols-12 gap-4 items-end">
              <div className="md:col-span-7 space-y-1">
                <p className="text-[11px] uppercase tracking-[0.18em] text-neutral-500">
                  Marketplace Automotivo
                </p>
                <h1 className="text-3xl md:text-4xl font-semibold tracking-tight text-neutral-950">
                  Veículos Selecionados
                </h1>
              </div>
              <div className="md:col-span-5 text-left md:text-right text-xs text-neutral-500 tabular-nums">
                {marketplace?.total ?? 0} veículo(s) disponível(is)
              </div>
            </section>

            {/* Barra de Filtros Suíça */}
            <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-3 pb-2">
              <div className="lg:col-span-5 relative">
                <IconSearch
                  size={15}
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-400"
                />
                <Input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Buscar marca, modelo ou revenda..."
                  className="pl-9 rounded-none border-neutral-300 h-10 text-xs focus-visible:ring-neutral-950"
                />
              </div>

              <select
                value={brandFilter}
                onChange={(e) => setBrandFilter(e.target.value)}
                className="lg:col-span-3 h-10 border border-neutral-300 bg-white px-3 text-xs"
              >
                <option value="">Todas as marcas</option>
                {(marketplace?.brands || []).map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>

              <select
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
                className="lg:col-span-2 h-10 border border-neutral-300 bg-white px-3 text-xs"
              >
                <option value="">UF</option>
                {(marketplace?.states || []).map((uf) => (
                  <option key={uf} value={uf}>
                    {uf}
                  </option>
                ))}
              </select>

              <select
                value={sortOrder}
                onChange={(e) => setSortOrder(e.target.value)}
                className="lg:col-span-2 h-10 border border-neutral-300 bg-white px-3 text-xs"
              >
                <option value="recent">Recentes</option>
                <option value="price_asc">Menor preço</option>
                <option value="price_desc">Maior preço</option>
                <option value="mileage_asc">Menor km</option>
              </select>
            </section>

            {loading && !marketplace ? (
              <div className="py-16 text-center text-xs uppercase tracking-widest text-neutral-500">
                Carregando catálogo...
              </div>
            ) : !marketplace || marketplace.items.length === 0 ? (
              <div className="border border-neutral-200 p-12 text-center text-xs text-neutral-500 uppercase tracking-widest">
                Nenhum veículo encontrado para os filtros informados
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
                {marketplace.items.map((veh) => (
                  <PublicVehicleCard
                    key={veh.id}
                    vehicle={veh}
                    onSelect={handleOpenVehicle}
                  />
                ))}
              </div>
            )}
          </div>
        )}
      </main>

      <footer className="border-t border-neutral-200 bg-white mt-16">
        <div className="max-w-7xl mx-auto px-6 py-6 flex flex-wrap items-center justify-between gap-4 text-[11px] uppercase tracking-[0.14em] text-neutral-500">
          <span>CARROZ</span>
          <span>Vitrine para Revendas de Veículos</span>
        </div>
      </footer>
    </div>
  );
};

export default PublicCarrozPortalPage;
