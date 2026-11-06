import React from "react";
import { IconArrowDownLeft } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import type { FeatureMetadata } from "@/features/registry";
import { FinancasEntriesWorkspace } from "../financas_payables/FinancasEntriesShared";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_receivables",
  appId: "financas",
  slug: "contas-a-receber",
  aliases: ["receivables", "receber", "receitas"],
  label: "Contas a Receber",
  icon: IconArrowDownLeft,
  category: "addon",
  order: 40,
  showInSidebar: true,
};

export const FinancasReceivablesView: React.FC = () => {
  return (
    <FinancasEntriesWorkspace
      entryType="receivable"
      renderHeader={(actions) => (
        <ListingHeader
          title="Contas a Receber"
          subtitle="Gestão de recebíveis, clientes, parcelamentos e liquidações."
          actions={actions}
        />
      )}
    />
  );
};

export default FinancasReceivablesView;
