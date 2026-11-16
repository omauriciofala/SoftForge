import React from "react";
import { ListingHeader } from "@/components/ui/page-header";
import { FinancasEntriesWorkspace } from "../financas_payables/FinancasEntriesShared";

export { FEATURE_META } from "./meta";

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
