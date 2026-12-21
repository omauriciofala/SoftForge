import {
  IconBuildingBank,
  IconBuildingSkyscraper,
  IconCalendarEvent,
  IconCar,
  IconMapPin,
} from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "brasilapi",
  appId: "toolbox",
  slug: "br",
  aliases: ["brasilapi", "brasil-api", "dados-publicos", "receita"],
  label: "BrasilAPI",
  icon: IconMapPin,
  category: "core",
  order: 10,
  showInSidebar: true,
  sidebarSection: "Consultas",
  subNavSearchPlaceholder: "Filtrar consulta BrasilAPI...",
  subNav: [
    {
      id: "consultas",
      label: "Consultas Públicas",
      items: [
        {
          id: "cnpj",
          title: "Consulta CNPJ",
          summary: "Receita Federal, CNAE, Simples/MEI e Quadro Societário",
          icon: IconBuildingSkyscraper,
        },
        {
          id: "cep-ddd",
          title: "CEP v2 & DDD",
          summary: "Endereços, coordenadas GPS e municípios por DDD",
          icon: IconMapPin,
        },
        {
          id: "feriados",
          title: "Feriados Nacionais",
          summary: "Calendário oficial de feriados nacionais por ano",
          icon: IconCalendarEvent,
        },
        {
          id: "bancos-ibge",
          title: "Bancos & IBGE",
          summary: "Instituições COMPE/ISPB, PIX e municípios por UF",
          icon: IconBuildingBank,
        },
        {
          id: "fipe",
          title: "Tabela FIPE",
          summary: "Marcas, modelos, anos e preços de referência",
          icon: IconCar,
        },
      ],
    },
  ],
};
