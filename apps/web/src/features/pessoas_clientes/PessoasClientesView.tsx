import React, { useState } from "react";
import { IconLink, IconPlus } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { PessoasDirectoryEngine } from "../pessoas_todas/PessoasDirectoryEngine";
import { PessoasMobile } from "../pessoas_todas/mobile/PessoasMobile";

export { FEATURE_META } from "./meta";

const PessoasClientesViewDesktop: React.FC = () => {
  const [createCounter, setCreateCounter] = useState(0);
  const [inviteCounter, setInviteCounter] = useState(0);

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Clientes"
        subtitle="Carteira de clientes PF/PJ sincronizada com Finanças e Conversa."
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setInviteCounter((c) => c + 1)}
            >
              <IconLink size={15} className="mr-1.5" />
              Link de Auto-Cadastro
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => setCreateCounter((c) => c + 1)}
            >
              <IconPlus size={15} className="mr-1.5" />
              Novo Cliente
            </Button>
          </div>
        }
      />

      <PessoasDirectoryEngine
        presetRole="customer"
        createTriggerCounter={createCounter}
        inviteTriggerCounter={inviteCounter}
      />
    </div>
  );
};

export const PessoasClientesView: React.FC = () =>
  useIsMobile() ? <PessoasMobile section="clientes" /> : <PessoasClientesViewDesktop />;

export default PessoasClientesView;
