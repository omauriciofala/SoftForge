import React, { useState } from "react";
import { IconLink, IconPlus } from "@tabler/icons-react";
import { ListingHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { PessoasDirectoryEngine } from "./PessoasDirectoryEngine";
import { PessoasMobile } from "./mobile/PessoasMobile";

export { FEATURE_META } from "./meta";

const PessoasTodasViewDesktop: React.FC = () => {
  const [createCounter, setCreateCounter] = useState(0);
  const [inviteCounter, setInviteCounter] = useState(0);

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Todas as Pessoas"
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setInviteCounter((c) => c + 1)}
            >
              <IconLink size={15} className="mr-1.5" />
              Auto-Cadastro
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => setCreateCounter((c) => c + 1)}
            >
              <IconPlus size={15} className="mr-1.5" />
              Nova Pessoa
            </Button>
          </div>
        }
      />

      <PessoasDirectoryEngine
        createTriggerCounter={createCounter}
        inviteTriggerCounter={inviteCounter}
      />
    </div>
  );
};

export const PessoasTodasView: React.FC = () =>
  useIsMobile() ? <PessoasMobile section="todas" /> : <PessoasTodasViewDesktop />;

export default PessoasTodasView;
