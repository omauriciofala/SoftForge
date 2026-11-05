import React, { useState } from "react";
import { IconBuildingStore, IconPlus } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import type { FeatureMetadata } from "@/features/registry";
import { PessoasDirectoryEngine } from "../pessoas_todas/PessoasDirectoryEngine";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_fornecedores",
  appId: "pessoas",
  slug: "fornecedores",
  aliases: ["suppliers", "providers"],
  label: "Fornecedores",
  icon: IconBuildingStore,
  category: "addon",
  order: 30,
  showInSidebar: true,
};

export const PessoasFornecedoresView: React.FC = () => {
  const [createCounter, setCreateCounter] = useState(0);

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Fornecedores & Prestadores"
        subtitle="Fornecedores e parceiros sincronizados com Contas a Pagar."
        actions={
          <Button
            type="button"
            size="sm"
            onClick={() => setCreateCounter((c) => c + 1)}
          >
            <IconPlus size={15} className="mr-1.5" />
            Novo Fornecedor
          </Button>
        }
      />

      <PessoasDirectoryEngine
        presetRole="supplier"
        createTriggerCounter={createCounter}
      />
    </div>
  );
};

export default PessoasFornecedoresView;
