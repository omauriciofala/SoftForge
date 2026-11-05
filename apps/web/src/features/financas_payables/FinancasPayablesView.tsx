import React from "react";
import { IconArrowUpRight } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import type { FeatureMetadata } from "@/features/registry";
import { FinancasEntriesWorkspace } from "./FinancasEntriesShared";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_payables",
  appId: "financas",
  slug: "contas-a-pagar",
  aliases: ["payables", "pagar", "despesas"],
  label: "Contas a Pagar",
  icon: IconArrowUpRight,
  category: "addon",
  order: 30,
  showInSidebar: true,
};

export const FinancasPayablesView: React.FC = () => {
  return (
    <FinancasEntriesWorkspace
      entryType="payable"
      renderHeader={(actions) => (
        <ListingHeader
          title="Contas a Pagar"
          subtitle="Gestão de compromissos, fornecedores, recorrências e baixas."
          actions={actions}
        />
      )}
    />
  );
};

export default FinancasPayablesView;
