import React from "react";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { FEATURE_META } from "./meta";
import { SolicitacoesPrototype } from "./SolicitacoesPrototype";

export { FEATURE_META };

export const DesignPrototypesView: React.FC = () => {
  const { segments } = useRouter();
  const activeProto = (segments[2] || "solicitacoes").toLowerCase();

  if (activeProto !== "solicitacoes") {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Laboratório de Protótipos"
          subtitle="Selecione um protótipo na barra lateral."
        />
      </div>
    );
  }

  return <SolicitacoesPrototype />;
};

export default DesignPrototypesView;
