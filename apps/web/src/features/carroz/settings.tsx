import { IconBuildingStore, IconCar, IconCopy, IconExternalLink } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import type {
  AuxiliaryPageRouteLink,
  SliceSettingsContribution,
} from "@/features/settings-registry";
import { getCarrozStorefrontUrl } from "./carrozApi";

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
  renderTopBlocks: (ctx) => {
    const storefrontUrl = getCarrozStorefrontUrl();
    return (
      <div className="space-y-2 rounded-md border border-border bg-muted/20 p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-xs font-semibold text-foreground">Vitrine / Marketplace Carroz</p>
            <p className="mt-0.5 break-all font-mono text-[11px] text-muted-foreground">
              {storefrontUrl}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <a
            href={storefrontUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
          >
            <IconExternalLink size={14} />
            <span>Abrir</span>
          </a>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => void ctx.copyToClipboard(storefrontUrl, "Link do Carroz")}
          >
            <IconCopy size={14} className="mr-1.5" />
            <span>Copiar link</span>
          </Button>
        </div>
      </div>
    );
  },
};

export default SLICE_SETTINGS;
