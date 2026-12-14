import { IconBuildingStore, IconCar } from "@tabler/icons-react";
import type {
  AuxiliaryPageRouteLink,
  SliceSettingsContribution,
} from "@/features/settings-registry";

const CARROZ_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "carroz-painel",
    title: "Estoque & Vendas",
    description: "Gerencie veículos, Tabela FIPE, custos, leads e fechamentos",
    href: "/carroz/painel",
    icon: IconCar,
  },
  {
    id: "carroz-loja",
    title: "Configurações da Revenda",
    description: "Endereço público, WhatsApp e exibição no marketplace",
    href: "/carroz/painel",
    icon: IconBuildingStore,
  },
];

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["carroz"],
  auxiliaryRoutes: CARROZ_AUXILIARY_ROUTES,
  paramPresets: [
    {
      key: "marketplace_auto_publish",
      label: "Publicação automática no marketplace",
      description: "Exibe veículos disponíveis automaticamente na vitrine pública Carroz",
      type: "boolean",
      defaultValue: true,
    },
  ],
  renderTopBlocks: () => (
    <div className="rounded-md border border-border bg-muted/20 px-3 py-2 text-xs text-muted-foreground">
      Configurações operacionais da revenda e vitrine Carroz.
    </div>
  ),
};

export default SLICE_SETTINGS;
