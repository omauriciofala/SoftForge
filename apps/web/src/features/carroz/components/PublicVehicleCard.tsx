import React from "react";
import { IconCar } from "@tabler/icons-react";
import { formatCurrencyBRL, formatKm, type CarrozPublicVehicleCard } from "../carrozApi";

export interface PublicVehicleCardProps {
  vehicle: CarrozPublicVehicleCard;
  onSelect: (storeSlug: string, vehicleSlug: string) => void;
  showStore?: boolean;
}

export const PublicVehicleCard: React.FC<PublicVehicleCardProps> = ({
  vehicle,
  onSelect,
  showStore = true,
}) => {
  const locationLabel = [vehicle.store_city, vehicle.store_state].filter(Boolean).join(" · ");

  return (
    <article
      onClick={() => onSelect(vehicle.store_slug, vehicle.slug)}
      className="group cursor-pointer border border-neutral-200 bg-white transition-colors hover:border-neutral-950 flex flex-col"
    >
      <div className="aspect-[16/10] w-full bg-neutral-100 overflow-hidden border-b border-neutral-200">
        {vehicle.cover_photo_url ? (
          <img
            src={vehicle.cover_photo_url}
            alt={`${vehicle.brand} ${vehicle.model}`}
            loading="lazy"
            className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
          />
        ) : (
          <div className="h-full w-full flex items-center justify-center text-neutral-300">
            <IconCar size={40} stroke={1.2} />
          </div>
        )}
      </div>

      <div className="p-4 flex-1 flex flex-col justify-between space-y-4">
        <div className="space-y-1">
          <div className="flex items-baseline justify-between gap-2 text-[11px] uppercase tracking-[0.14em] text-neutral-500">
            <span>{vehicle.brand}</span>
            <span className="tabular-nums">
              {vehicle.manufacture_year}/{vehicle.model_year}
            </span>
          </div>
          <h3 className="text-base font-semibold tracking-tight text-neutral-950 leading-snug">
            {vehicle.model}
            {vehicle.version ? (
              <span className="font-normal text-neutral-600"> {vehicle.version}</span>
            ) : null}
          </h3>
          <p className="text-xs text-neutral-500 tabular-nums">
            {[formatKm(vehicle.mileage_km), vehicle.transmission, vehicle.fuel]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>

        <div className="pt-3 border-t border-neutral-200 flex items-end justify-between gap-2">
          <div>
            <p className="text-lg font-semibold tracking-tight text-neutral-950 tabular-nums">
              {formatCurrencyBRL(vehicle.asking_price_cents)}
            </p>
            {vehicle.fipe_price_cents ? (
              <p className="text-[11px] text-neutral-500 tabular-nums">
                FIPE {formatCurrencyBRL(vehicle.fipe_price_cents)}
              </p>
            ) : null}
          </div>

          {showStore && (
            <div className="text-right min-w-0">
              <p className="text-xs font-medium text-neutral-900 truncate">{vehicle.store_name}</p>
              {locationLabel && (
                <p className="text-[11px] text-neutral-500 truncate">{locationLabel}</p>
              )}
            </div>
          )}
        </div>
      </div>
    </article>
  );
};
