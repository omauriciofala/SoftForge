import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAddressBook,
  IconArrowLeft,
  IconBuildingStore,
  IconChevronRight,
  IconIdBadge2,
  IconPlus,
  IconSearch,
  IconShieldCheck,
  IconUserCheck,
  IconUsers,
  IconUsersGroup,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { matchesSearchText } from "@/lib/text";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { getInitials } from "@/components/ui/contact-avatar";
import { useMobileViewport } from "@/features/dashboard/MobileShell";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { PersonAccessDataDialog } from "../components/PersonAccessDataDialog";
import { PersonFormModal } from "../components/PersonFormModal";
import {
  copyTextToClipboard,
  formatPersonCredentialsCopyText,
  formatPhoneBr,
  getPersonRoleLabels,
  matchesNamePhoneOrDoc,
  normalizePersonNameUppercase,
  PERSON_STATUS_LABELS,
  type PessoasBootstrapResponse,
  type PessoasGroup,
  type PessoasPerson,
} from "../pessoasApi";
import { PersonMobileCard, personDocumentsQueryKey } from "./PersonMobileCard";
import { type PessoasMobileSection, usePessoasMobileNavigation } from "./mobileNavigation";

type PresetRole = "customer" | "supplier" | "employee" | "contact";

interface SectionConfig {
  id: PessoasMobileSection;
  label: string;
  icon: typeof IconUsers;
  presetRole?: PresetRole;
  matches?: (person: PessoasPerson) => boolean;
}

/** Na ordem dos quadros. */
const SECTIONS: SectionConfig[] = [
  {
    id: "colaboradores",
    label: "Colaboradores",
    icon: IconIdBadge2,
    presetRole: "employee",
    matches: (p) => p.is_employee && p.status === "active",
  },
  {
    id: "clientes",
    label: "Clientes",
    icon: IconUserCheck,
    presetRole: "customer",
    matches: (p) => p.is_customer,
  },
  {
    id: "fornecedores",
    label: "Fornecedores",
    icon: IconBuildingStore,
    presetRole: "supplier",
    matches: (p) => p.is_supplier,
  },
  {
    id: "contatos",
    label: "Contatos",
    icon: IconAddressBook,
    presetRole: "contact",
    matches: (p) => p.is_contact,
  },
  { id: "todas", label: "Todas as Pessoas", icon: IconUsers, matches: () => true },
  { id: "grupos", label: "Grupos", icon: IconUsersGroup },
];

/** Listas em que a pessoa foi procurada por outro tipo: o toque abre a ficha. */
const CARD_FIRST_SECTIONS: PessoasMobileSection[] = ["clientes", "fornecedores", "contatos"];

const LIST_STEP = 100;
const FEEDBACK_MS = 4000;

const matchesPerson = (person: PessoasPerson, query: string) =>
  matchesNamePhoneOrDoc(person, query) || matchesSearchText(query, person.profile_name);

const SearchField: React.FC<{
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  label: string;
}> = ({ value, onChange, placeholder, label }) => (
  <ClearableInput
    value={value}
    onChange={(e) => onChange(e.target.value)}
    onClear={() => onChange("")}
    leftIcon={<IconSearch size={18} />}
    placeholder={placeholder}
    aria-label={label}
    autoComplete="off"
    enterKeyHint="search"
    className="h-12 pl-10 pr-12 text-base"
    containerClassName="[&>button]:right-0.5 [&>button]:h-11 [&>button]:w-11"
  />
);

const EmptyMessage: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p role="status" className="py-10 text-center text-sm text-muted-foreground">
    {children}
  </p>
);

const ListRow: React.FC<{ title: string; detail: string; onClick: () => void }> = ({
  title,
  detail,
  onClick,
}) => (
  <li>
    <button
      type="button"
      onClick={onClick}
      className="flex min-h-16 w-full items-center gap-3 rounded-xl border border-border bg-card px-3.5 py-2.5 text-left transition-colors active:bg-muted"
    >
      <span
        aria-hidden="true"
        className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary"
      >
        {getInitials(title)}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold text-foreground">{title}</span>
        <span className="block truncate text-sm text-muted-foreground">{detail}</span>
      </span>
      <IconChevronRight size={18} className="shrink-0 text-muted-foreground" />
    </button>
  </li>
);

const PeopleList: React.FC<{
  label: string;
  persons: PessoasPerson[];
  showRoles?: boolean;
  onSelect: (person: PessoasPerson) => void;
}> = ({ label, persons, showRoles, onSelect }) => {
  const [limit, setLimit] = useState(LIST_STEP);
  if (persons.length === 0) return <EmptyMessage>Nenhuma pessoa encontrada.</EmptyMessage>;
  return (
    <>
      <ul aria-label={label} className="space-y-2">
        {persons.slice(0, limit).map((person) => (
          <ListRow
            key={person.id}
            title={normalizePersonNameUppercase(person.name)}
            detail={[
              person.status !== "active" && PERSON_STATUS_LABELS[person.status],
              showRoles && getPersonRoleLabels(person).join(", "),
              formatPhoneBr(
                person.ct_whatsapp_phone || person.ct_mobile_phone || person.ct_landline_phone
              ) || "Sem telefone",
            ]
              .filter(Boolean)
              .join(" · ")}
            onClick={() => onSelect(person)}
          />
        ))}
      </ul>
      {persons.length > limit && (
        <Button
          type="button"
          variant="outline"
          onClick={() => setLimit((current) => current + LIST_STEP)}
          className="h-12 w-full"
        >
          Mostrar mais ({persons.length - limit})
        </Button>
      )}
    </>
  );
};

/** Lista com busca própria: uma categoria, um grupo ou todas as pessoas. */
const SearchablePeople: React.FC<{
  label: string;
  persons: PessoasPerson[];
  showRoles?: boolean;
  onSelect: (person: PessoasPerson) => void;
}> = ({ label, persons, showRoles, onSelect }) => {
  const [search, setSearch] = useState("");
  const visible = useMemo(() => persons.filter((p) => matchesPerson(p, search)), [persons, search]);
  return (
    <>
      <SearchField
        value={search}
        onChange={setSearch}
        placeholder="Nome, telefone ou CPF"
        label={`Buscar em ${label}`}
      />
      <PeopleList
        key={search}
        label={label}
        persons={visible}
        showRoles={showRoles}
        onSelect={onSelect}
      />
    </>
  );
};

const Hub: React.FC<{
  persons: PessoasPerson[];
  groupsCount: number;
  onOpenSection: (section: PessoasMobileSection) => void;
  onSelect: (person: PessoasPerson) => void;
  onOpenUsers?: () => void;
}> = ({ persons, groupsCount, onOpenSection, onSelect, onOpenUsers }) => {
  const [search, setSearch] = useState("");
  const query = search.trim();
  const results = useMemo(
    () => (query ? persons.filter((p) => matchesPerson(p, query)) : []),
    [persons, query]
  );
  return (
    <>
      <SearchField
        value={search}
        onChange={setSearch}
        placeholder="Buscar qualquer pessoa"
        label="Buscar qualquer pessoa"
      />
      {query ? (
        <PeopleList
          key={query}
          label="Resultados"
          persons={results}
          showRoles
          onSelect={onSelect}
        />
      ) : (
        <nav aria-label="Pessoas" className="grid grid-cols-2 gap-3">
          {SECTIONS.map(({ id, label, icon: Icon, matches }) => (
            <button
              key={id}
              type="button"
              onClick={() => onOpenSection(id)}
              className="flex min-h-32 flex-col items-center justify-center gap-2 rounded-2xl border border-border bg-card p-3 text-center transition-transform active:scale-[0.98]"
            >
              <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <Icon size={24} stroke={1.8} />
              </span>
              <span className="text-sm font-semibold leading-tight text-foreground">{label}</span>
              <span className="text-sm text-muted-foreground">
                {matches ? persons.filter(matches).length : groupsCount}
              </span>
            </button>
          ))}
          {onOpenUsers && (
            <button
              type="button"
              onClick={onOpenUsers}
              className="col-span-2 flex min-h-14 items-center justify-center gap-2 rounded-2xl border border-border bg-card p-3 text-sm font-semibold text-foreground transition-transform active:scale-[0.98]"
            >
              <IconShieldCheck size={20} stroke={1.8} className="text-primary" />
              Usuários e acesso
            </button>
          )}
        </nav>
      )}
    </>
  );
};

const GroupsList: React.FC<{
  groups: PessoasGroup[];
  persons: PessoasPerson[];
  onOpen: (group: PessoasGroup) => void;
}> = ({ groups, persons, onOpen }) => {
  const [search, setSearch] = useState("");
  const visible = groups.filter((g) => matchesSearchText(search, g.name, g.description));
  return (
    <>
      <SearchField
        value={search}
        onChange={setSearch}
        placeholder="Nome do grupo"
        label="Buscar em Grupos"
      />
      {visible.length === 0 ? (
        <EmptyMessage>Nenhum grupo encontrado.</EmptyMessage>
      ) : (
        <ul aria-label="Grupos" className="space-y-2">
          {visible.map((group) => {
            const count = persons.filter((p) => p.group_ids?.includes(group.id)).length;
            return (
              <ListRow
                key={group.id}
                title={group.name}
                detail={count === 1 ? "1 pessoa" : `${count} pessoas`}
                onClick={() => onOpen(group)}
              />
            );
          })}
        </ul>
      )}
    </>
  );
};

/** Cadastro ou edição. Guarda a pessoa da abertura, para uma atualização não apagar o que se digita. */
const MobilePersonForm: React.FC<{
  workspaceId: string;
  person: PessoasPerson | null;
  presetRole?: PresetRole;
  bootstrap: PessoasBootstrapResponse;
  onClose: () => void;
  onSaved: (person: PessoasPerson) => void;
  onDocumentsChanged: () => void;
}> = ({ workspaceId, person, presetRole, bootstrap, onClose, onSaved, onDocumentsChanged }) => {
  const [initialPerson] = useState(person);
  const savedRef = useRef(false);
  return (
    <PersonFormModal
      open
      mobile
      workspaceId={workspaceId}
      person={initialPerson}
      presetRole={presetRole}
      groups={bootstrap.groups}
      educationLevels={bootstrap.education_levels}
      maritalStatuses={bootstrap.marital_statuses}
      onClose={() => {
        // Ao salvar, o formulário chama onClose e, em seguida, onSaved: só um deles navega.
        queueMicrotask(() => {
          if (!savedRef.current) onClose();
        });
      }}
      onSaved={(saved) => {
        savedRef.current = true;
        onSaved(saved);
      }}
      onUserAccessChanged={onDocumentsChanged}
    />
  );
};

/**
 * Pessoas no celular: quadros, listas, ficha, copiar dados e cadastro.
 * Usa os endereços do computador; a tela aberta fica nos parâmetros do endereço.
 */
export const PessoasMobile: React.FC<{ section: PessoasMobileSection }> = ({ section }) => {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id ?? "";
  // A API exige `member` para gravar; quem só consulta não vê cadastrar nem editar.
  const canEdit = Boolean(activeWorkspace) && activeWorkspace?.role !== "viewer";
  const canManageUsers = activeWorkspace?.role === "owner" || activeWorkspace?.role === "admin";
  const { navigate } = useRouter();
  const queryClient = useQueryClient();
  const { location, open, goBack } = usePessoasMobileNavigation(section);
  const { setMobileFullscreen } = useMobileViewport();
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );
  const rootRef = useRef<HTMLDivElement>(null);
  const listScrollRef = useRef(0);

  // O cabeçalho desta tela, com Voltar, ocupa o lugar do cabeçalho padrão.
  useLayoutEffect(() => {
    setMobileFullscreen(true);
    return () => setMobileFullscreen(false);
  }, [setMobileFullscreen]);

  useEffect(() => {
    if (feedback?.type !== "success") return;
    const timer = window.setTimeout(() => setFeedback(null), FEEDBACK_MS);
    return () => window.clearTimeout(timer);
  }, [feedback]);

  const queryKey = ["pessoas", "celular", workspaceId];
  const query = useQuery({
    queryKey,
    queryFn: async () => {
      const res = await AXIOS_INSTANCE.get<PessoasBootstrapResponse>(
        `/api/v1/workspaces/${workspaceId}/pessoas/bootstrap`
      );
      return res.data;
    },
    enabled: Boolean(workspaceId),
    // Documentos pessoais: conferidos a cada tela e fora da memória logo após sair do app.
    staleTime: 0,
    gcTime: 60_000,
  });

  const data = query.data;
  const persons = useMemo(() => data?.persons ?? [], [data]);
  const findPerson = (id?: string) => (id ? persons.find((p) => p.id === id) : undefined);

  const config = SECTIONS.find((s) => s.id === section)!;
  const isHub = section === "todas" && !location.lista;
  const group = location.grupo ? data?.groups.find((g) => g.id === location.grupo) : undefined;
  const isGroupsIndex = section === "grupos" && !location.grupo;
  const cardPerson = findPerson(location.pessoa);
  const accessPerson = findPerson(location.dados);
  const isCardOpen = Boolean(location.pessoa);

  const listed = useMemo(() => {
    if (section === "grupos") {
      return persons.filter((p) => location.grupo && p.group_ids?.includes(location.grupo));
    }
    return config.matches ? persons.filter(config.matches) : [];
  }, [persons, section, config, location.grupo]);

  // A lista continua montada atrás da ficha: ao voltar, a busca e a posição são as mesmas.
  const scroller = () => rootRef.current?.closest("main") ?? null;
  useLayoutEffect(() => {
    const el = scroller();
    if (el) el.scrollTop = isCardOpen ? 0 : listScrollRef.current;
  }, [isCardOpen]);

  const rememberScroll = () => {
    if (!isCardOpen) listScrollRef.current = scroller()?.scrollTop ?? 0;
  };

  const place = { lista: location.lista, grupo: location.grupo };

  const handleSelect = (person: PessoasPerson) => {
    rememberScroll();
    const opensAccessData =
      person.is_employee && person.status === "active" && !CARD_FIRST_SECTIONS.includes(section);
    open(opensAccessData ? { ...place, dados: person.id } : { ...place, pessoa: person.id });
  };

  const handleCopyContact = async (person: PessoasPerson) => {
    const ok = await copyTextToClipboard(formatPersonCredentialsCopyText(person, "contact"));
    setFeedback(
      ok
        ? { type: "success", text: "Dados copiados." }
        : { type: "error", text: "Não foi possível copiar os dados." }
    );
  };

  const getCopyAction = (person: PessoasPerson): (() => void) | undefined => {
    if (person.is_contact && (section === "contatos" || !person.is_employee)) {
      return () => void handleCopyContact(person);
    }
    return person.is_employee
      ? () => open({ ...place, pessoa: person.id, dados: person.id })
      : undefined;
  };

  const handleSaved = (saved: PessoasPerson) => {
    const isNew = location.form === "novo";
    queryClient.setQueryData<PessoasBootstrapResponse>(queryKey, (current) =>
      current
        ? {
            ...current,
            persons: isNew
              ? [...current.persons, saved]
              : current.persons.map((p) => (p.id === saved.id ? saved : p)),
          }
        : current
    );
    void queryClient.invalidateQueries({ queryKey });
    setFeedback({ type: "success", text: isNew ? "Pessoa cadastrada." : "Cadastro atualizado." });
    if (isNew) open({ ...place, pessoa: saved.id }, { replace: true });
    else goBack();
  };

  const title = isCardOpen
    ? "Cadastro"
    : isHub
      ? "Pessoas"
      : section === "grupos" && location.grupo
        ? group?.name || "Grupo"
        : config.label;
  const canCreateHere = canEdit && Boolean(data) && !isCardOpen && !isHub && section !== "grupos";
  const isFormOpen =
    canEdit && (location.form === "novo" || (location.form === "editar" && Boolean(cardPerson)));

  let content: React.ReactNode;
  if (!data) {
    content = query.isError ? (
      <div role="alert" className="space-y-3 py-10 text-center text-sm text-muted-foreground">
        <p>Não foi possível carregar as pessoas.</p>
        <Button
          type="button"
          variant="outline"
          onClick={() => void query.refetch()}
          className="h-11"
        >
          Tentar
        </Button>
      </div>
    ) : (
      <EmptyMessage>Carregando...</EmptyMessage>
    );
  } else {
    content = (
      <>
        <div hidden={isCardOpen} className={isCardOpen ? undefined : "space-y-3"}>
          {isHub ? (
            <Hub
              persons={persons}
              groupsCount={data.groups.length}
              onOpenSection={(target) =>
                open(target === "todas" ? { lista: "1" } : {}, { section: target })
              }
              onSelect={handleSelect}
              onOpenUsers={canManageUsers ? () => navigate("/pes/usuarios") : undefined}
            />
          ) : isGroupsIndex ? (
            <GroupsList
              groups={data.groups}
              persons={persons}
              onOpen={(target) => open({ grupo: target.id })}
            />
          ) : (
            <SearchablePeople
              key={location.grupo ?? section}
              label={title === "Cadastro" ? config.label : title}
              persons={listed}
              showRoles={section === "todas" || section === "grupos"}
              onSelect={handleSelect}
            />
          )}
        </div>
        {isCardOpen &&
          (cardPerson ? (
            <PersonMobileCard
              workspaceId={workspaceId}
              person={cardPerson}
              onCopy={getCopyAction(cardPerson)}
              onEdit={
                canEdit
                  ? () => open({ ...place, pessoa: cardPerson.id, form: "editar" })
                  : undefined
              }
            />
          ) : (
            <EmptyMessage>Esta pessoa não está mais no cadastro.</EmptyMessage>
          ))}
      </>
    );
  }

  return (
    <div ref={rootRef} data-testid="pessoas-mobile" className="-mx-4 -mt-3">
      <header className="pt-safe sticky top-0 z-10 border-b border-border bg-card">
        <div className="flex min-h-14 items-center gap-1 px-1.5">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={goBack}
            aria-label="Voltar"
            className="h-11 w-11 shrink-0 p-0"
          >
            <IconArrowLeft size={20} />
          </Button>
          <h1 className="min-w-0 flex-1 truncate text-base font-bold text-foreground">{title}</h1>
          {canCreateHere && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                rememberScroll();
                open({ ...place, form: "novo" });
              }}
              aria-label="Cadastrar"
              className="h-11 w-11 shrink-0 p-0"
            >
              <IconPlus size={22} />
            </Button>
          )}
        </div>
      </header>

      <div className="space-y-3 px-4 py-3">
        {feedback && (
          <p
            role={feedback.type === "error" ? "alert" : "status"}
            className={`rounded-lg border px-3.5 py-2.5 text-sm ${
              feedback.type === "success"
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "border-destructive/40 bg-destructive/10 text-destructive"
            }`}
          >
            {feedback.text}
          </p>
        )}
        {content}
      </div>

      <PersonAccessDataDialog
        person={accessPerson ?? null}
        onClose={goBack}
        onOpenPerson={
          accessPerson && !isCardOpen
            ? () => open({ ...place, pessoa: accessPerson.id }, { replace: true })
            : undefined
        }
      />

      {data && isFormOpen && (
        <MobilePersonForm
          key={location.form === "novo" ? "novo" : cardPerson?.id}
          workspaceId={workspaceId}
          person={location.form === "novo" ? null : (cardPerson ?? null)}
          presetRole={config.presetRole}
          bootstrap={data}
          onClose={goBack}
          onSaved={handleSaved}
          onDocumentsChanged={() => {
            void queryClient.invalidateQueries({ queryKey });
            if (cardPerson) {
              void queryClient.invalidateQueries({
                queryKey: personDocumentsQueryKey(workspaceId, cardPerson.id),
              });
            }
          }}
        />
      )}
    </div>
  );
};

export default PessoasMobile;
