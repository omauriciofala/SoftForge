import React, { useState } from "react";
import { IconPlus } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { PessoasDirectoryEngine } from "../pessoas_todas/PessoasDirectoryEngine";
import { ColaboradoresMobileList } from "./ColaboradoresMobileList";

export { FEATURE_META } from "./meta";

export const PessoasColaboradoresView: React.FC = () => {
  const isMobile = useIsMobile();
  const [createCounter, setCreateCounter] = useState(0);

  if (isMobile) return <ColaboradoresMobileList />;

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Colaboradores & Equipe Técnica"
        subtitle="Funcionários, engenheiros, técnicos de campo e motoristas."
        actions={
          <Button
            type="button"
            size="sm"
            onClick={() => setCreateCounter((c) => c + 1)}
          >
            <IconPlus size={15} className="mr-1.5" />
            Novo Colaborador
          </Button>
        }
      />

      <PessoasDirectoryEngine
        presetRole="employee"
        createTriggerCounter={createCounter}
      />
    </div>
  );
};

export default PessoasColaboradoresView;
