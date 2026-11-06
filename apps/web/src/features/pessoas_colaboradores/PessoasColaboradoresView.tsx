import React, { useState } from "react";
import { IconIdBadge2, IconPlus } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import type { FeatureMetadata } from "@/features/registry";
import { PessoasDirectoryEngine } from "../pessoas_todas/PessoasDirectoryEngine";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_colaboradores",
  appId: "pessoas",
  slug: "colaboradores",
  aliases: ["employees", "workers", "funcionarios", "equipe-interna"],
  label: "Colaboradores",
  icon: IconIdBadge2,
  category: "addon",
  order: 40,
  showInSidebar: true,
};

export const PessoasColaboradoresView: React.FC = () => {
  const [createCounter, setCreateCounter] = useState(0);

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
