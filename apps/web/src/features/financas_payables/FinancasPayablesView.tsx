import React from "react";
import { ListingHeader } from "@/components/ui/page-header";
import { FinancasEntriesWorkspace } from "./FinancasEntriesShared";

export { FEATURE_META } from "./meta";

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
