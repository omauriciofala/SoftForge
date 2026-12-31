import React, { useState } from "react";
import { IconPlus } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { PessoasDirectoryEngine } from "../pessoas_todas/PessoasDirectoryEngine";
import { PessoasMobile } from "../pessoas_todas/mobile/PessoasMobile";

export { FEATURE_META } from "./meta";

const PessoasFornecedoresViewDesktop: React.FC = () => {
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

export const PessoasFornecedoresView: React.FC = () =>
  useIsMobile() ? <PessoasMobile section="fornecedores" /> : <PessoasFornecedoresViewDesktop />;

export default PessoasFornecedoresView;
