import React, { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { IconChevronRight, IconSearch } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { getInitials } from "@/components/ui/contact-avatar";
import { useRegisterShellDrawer } from "@/components/ui/shell-drawer-context";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { PersonAccessDataDialog } from "../pessoas_todas/components/PersonAccessDataDialog";
import {
  formatPhoneBr,
  listActiveEmployees,
  matchesNamePhoneOrDoc,
  normalizePersonNameUppercase,
  type PessoasPerson,
} from "../pessoas_todas/pessoasApi";

/** Colaboradores no celular: buscar, tocar no nome e enviar os dados de acesso. */
export const ColaboradoresMobileList: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id ?? "";
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<PessoasPerson | null>(null);

  useRegisterShellDrawer({ hidden: true });

  const employeesQuery = useQuery({
    queryKey: ["pessoas", "colaboradores-ativos", workspaceId],
    queryFn: () => listActiveEmployees(workspaceId),
    enabled: Boolean(workspaceId),
    // Documentos pessoais: sempre atuais e fora da memória ao sair da tela.
    staleTime: 0,
    gcTime: 0,
  });

  const visible = useMemo(
    () => (employeesQuery.data ?? []).filter((p) => matchesNamePhoneOrDoc(p, search)),
    [employeesQuery.data, search]
  );

  return (
    <div className="space-y-3">
      <ClearableInput
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        onClear={() => setSearch("")}
        leftIcon={<IconSearch size={18} />}
        placeholder="Nome, telefone ou CPF"
        aria-label="Buscar colaborador"
        autoComplete="off"
        enterKeyHint="search"
        className="h-12 pl-10 pr-12 text-base"
        containerClassName="[&>button]:right-0.5 [&>button]:h-11 [&>button]:w-11"
      />

      {employeesQuery.isPending ? (
        <p role="status" className="py-10 text-center text-sm text-muted-foreground">
          Carregando...
        </p>
      ) : employeesQuery.isError && !employeesQuery.data ? (
        <div role="alert" className="space-y-3 py-10 text-center text-sm text-muted-foreground">
          <p>Não foi possível carregar os colaboradores.</p>
          <Button
            type="button"
            variant="outline"
            onClick={() => void employeesQuery.refetch()}
            className="h-11"
          >
            Tentar
          </Button>
        </div>
      ) : visible.length === 0 ? (
        <p role="status" className="py-10 text-center text-sm text-muted-foreground">
          Nenhum colaborador encontrado.
        </p>
      ) : (
        <ul aria-label="Colaboradores" className="space-y-2">
          {visible.map((person) => {
            const name = normalizePersonNameUppercase(person.name);
            const phone = formatPhoneBr(
              person.ct_whatsapp_phone || person.ct_mobile_phone || person.ct_landline_phone
            );
            return (
              <li key={person.id}>
                <button
                  type="button"
                  onClick={() => setSelected(person)}
                  className="flex min-h-16 w-full items-center gap-3 rounded-xl border border-border bg-card px-3.5 py-2.5 text-left transition-colors active:bg-muted"
                >
                  <span
                    aria-hidden="true"
                    className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary"
                  >
                    {getInitials(name)}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-foreground">
                      {name}
                    </span>
                    <span className="block text-sm text-muted-foreground">
                      {phone || "Sem telefone"}
                    </span>
                  </span>
                  <IconChevronRight size={18} className="shrink-0 text-muted-foreground" />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      <PersonAccessDataDialog person={selected} onClose={() => setSelected(null)} />
    </div>
  );
};

export default ColaboradoresMobileList;
