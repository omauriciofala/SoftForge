import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DevTasksView } from "@/features/dev_tasks/DevTasksView";
import { MembersView } from "@/features/members/MembersView";
import { PersonUserAccessModal } from "@/features/pessoas_todas/components/PersonUserAccessModal";
import type { PessoasPerson } from "@/features/pessoas_todas/pessoasApi";
import { ProjectsView } from "@/features/projects/ProjectsView";
import { StorageView } from "@/features/storage/StorageView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-slugs-1",
  name: "Workspace Slugs",
  slug: "ws-slugs",
  owner_id: "u-owner-1",
  role: "owner" as const,
  created_at: "2026-11-25T00:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: ({ entityType, entityId }: { entityType: string; entityId: string }) => (
    <div data-testid="mock-entity-attachments">
      {entityType}:{entityId}
    </div>
  ),
}));

const FOLDER_SHARED_ID = "11111111-1111-4111-8111-111111111111";
const FOLDER_PERSONAL_ID = "22222222-2222-4222-8222-222222222222";
const FOLDER_CHILD_ID = "44444444-4444-4444-8444-444444444444";
const PERSON_ID = "33333333-3333-4333-8333-333333333333";
const PROJECT_ID = "55555555-5555-4555-8555-555555555555";

const FULL_PERMS = {
  can_view: true,
  can_upload: true,
  can_edit: true,
  can_delete: true,
  can_share: true,
  can_manage_acl: true,
};

function makeFolder(overrides: {
  id: string;
  name: string;
  slug: string;
  scope: "shared" | "personal";
  parent_id?: string | null;
}) {
  return {
    id: overrides.id,
    workspace_id: mockWs.id,
    parent_id: overrides.parent_id ?? null,
    scope: overrides.scope,
    owner_user_id: "u-owner-1",
    owner_name: "Owner",
    name: overrides.name,
    slug: overrides.slug,
    color: "sky",
    description: null,
    acl_rules: {},
    is_trashed: false,
    trashed_at: null,
    subfolders_count: 0,
    files_count: 0,
    total_bytes: 0,
    effective_permissions: FULL_PERMS,
    created_at: "2026-11-25T00:00:00Z",
    updated_at: null,
  };
}

describe("URLs amigáveis com slugs do Core (Arquivos, Projetos/Tarefas e Pessoas/Membros)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
  });

  it("emite /arq/rede/<slug>, normaliza ?folder=<uuid> e /arq/meus/<uuid> com replace e preserva UUID em mutações", async () => {
    let sharedFolder = makeFolder({
      id: FOLDER_SHARED_ID,
      name: "Contratos Ativos",
      slug: "contratos-ativos",
      scope: "shared",
    });
    const personalFolder = makeFolder({
      id: FOLDER_PERSONAL_ID,
      name: "Meus Boletos",
      slug: "meus-boletos",
      scope: "personal",
    });
    const childFolder = makeFolder({
      id: FOLDER_CHILD_ID,
      name: "Subpasta Financeira",
      slug: "subpasta-financeira",
      scope: "shared",
      parent_id: FOLDER_SHARED_ID,
    });
    let createdSubfolder: ReturnType<typeof makeFolder> | null = null;

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string, config?: unknown) => {
      if (url.includes("/storage/explorer")) {
        const params = ((config as { params?: Record<string, string> } | undefined)?.params) || {};
        const reqRef = params.folder_id || "";
        const reqScope = params.scope || "shared";

        let currentFolder = null;
        if (
          reqRef === sharedFolder.id ||
          reqRef === sharedFolder.slug
        ) {
          currentFolder = sharedFolder;
        } else if (
          reqRef === personalFolder.id ||
          reqRef === personalFolder.slug
        ) {
          currentFolder = personalFolder;
        } else if (
          reqRef === childFolder.id ||
          reqRef === childFolder.slug
        ) {
          currentFolder = childFolder;
        } else if (
          createdSubfolder &&
          (reqRef === createdSubfolder.id || reqRef === createdSubfolder.slug)
        ) {
          currentFolder = createdSubfolder;
        }

        const allFolders = createdSubfolder
          ? [sharedFolder, childFolder, createdSubfolder, personalFolder]
          : [sharedFolder, childFolder, personalFolder];

        const tree = allFolders.map((fl) => ({
          id: fl.id,
          parent_id: fl.parent_id,
          scope: fl.scope,
          name: fl.name,
          slug: fl.slug,
          color: fl.color,
          description: null,
          acl_rules: {},
          effective_permissions: FULL_PERMS,
          files_count: 0,
          subfolders_count: fl.id === sharedFolder.id ? (createdSubfolder ? 2 : 1) : 0,
        }));

        const breadcrumbs = currentFolder
          ? currentFolder.parent_id === sharedFolder.id
            ? [
                { id: sharedFolder.id, name: sharedFolder.name, slug: sharedFolder.slug, scope: "shared" },
                { id: currentFolder.id, name: currentFolder.name, slug: currentFolder.slug, scope: currentFolder.scope },
              ]
            : [{ id: currentFolder.id, name: currentFolder.name, slug: currentFolder.slug, scope: currentFolder.scope }]
          : [];

        return {
          data: {
            scope: currentFolder?.scope || reqScope,
            current_folder: currentFolder,
            breadcrumbs,
            effective_permissions: FULL_PERMS,
            folder_tree: tree,
            folders:
              currentFolder?.id === sharedFolder.id
                ? createdSubfolder
                  ? [childFolder, createdSubfolder]
                  : [childFolder]
                : [],
            files: [],
            module_buckets: [],
            stats: {
              personal_bytes: 0,
              shared_bytes: 0,
              module_bytes: 0,
              trash_bytes: 0,
              personal_files_count: 0,
              shared_files_count: 0,
              module_files_count: 0,
              trash_files_count: 0,
              personal_folders_count: 1,
              shared_folders_count: createdSubfolder ? 3 : 2,
              total_files: 0,
              total_folders: allFolders.length,
              active_shares: 0,
            },
          },
        } as never;
      }
      if (url.includes("/pessoas/list")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockImplementation(async () => {
      sharedFolder = {
        ...sharedFolder,
        name: "Acordos 2026",
        slug: "acordos-2026",
      };
      return { data: sharedFolder } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async () => {
      createdSubfolder = makeFolder({
        id: "66666666-6666-4666-8666-666666666666",
        name: "Nova Subpasta",
        slug: "nova-subpasta",
        scope: "shared",
        parent_id: FOLDER_SHARED_ID,
      });
      return { data: createdSubfolder } as never;
    });

    // 1. Legado ?folder=<uuid> redireciona com replaceState para /arq/rede/<slug>
    window.history.replaceState(null, "", `/arq/rede?folder=${FOLDER_SHARED_ID}`);
    const { unmount } = render(
      <RouterProvider>
        <StorageView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/arq/rede/contratos-ativos");
      expect(window.location.search).toBe("");
    });

    // 2. Criar subpasta dentro da pasta ativa envia parent_id como UUID resolvido
    const newSubfolderBtn = await screen.findByTitle("Criar Subpasta na pasta selecionada");
    fireEvent.click(newSubfolderBtn);
    const nameInput = screen.getByPlaceholderText(/Ex: Contratos 2026/i);
    fireEvent.change(nameInput, { target: { value: "Nova Subpasta" } });
    fireEvent.click(screen.getByRole("button", { name: /^Criar$/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/folders`,
        expect.objectContaining({
          name: "Nova Subpasta",
          parent_id: FOLDER_SHARED_ID,
          scope: "shared",
        })
      );
      expect(window.location.pathname).toBe("/arq/rede/nova-subpasta");
    });

    // 3. Volta para Contratos Ativos via breadcrumb e renomeia pasta -> URL sincroniza para /arq/rede/acordos-2026
    const parentButtons = await screen.findAllByRole("button", { name: "Contratos Ativos" });
    fireEvent.click(parentButtons[parentButtons.length - 1]);
    await waitFor(() => {
      expect(window.location.pathname).toBe("/arq/rede/contratos-ativos");
    });

    // Abre modal de edição pela ação Editar na árvore lateral
    const actionMenus = await screen.findAllByRole("button", { name: "Ações do registro" });
    fireEvent.click(actionMenus[0]);
    const menuContent = await screen.findByTestId("action-menu-content");
    fireEvent.click(within(menuContent).getByText("Editar"));

    const renameInput = screen.getByPlaceholderText(/Ex: Contratos 2026/i);
    fireEvent.change(renameInput, { target: { value: "Acordos 2026" } });
    fireEvent.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/folders/${FOLDER_SHARED_ID}`,
        expect.objectContaining({ name: "Acordos 2026" })
      );
      expect(window.location.pathname).toBe("/arq/rede/acordos-2026");
    });

    // 4. Legado /arq/meus/<uuid> também redireciona com replace para /arq/meus/<slug>
    unmount();
    window.localStorage.clear();
    window.history.replaceState(null, "", `/arq/meus/${FOLDER_PERSONAL_ID}`);
    render(
      <RouterProvider>
        <StorageView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/arq/meus/meus-boletos");
      expect(getSpy).toHaveBeenCalled();
    });
  });

  it("emite ?project=<slug> em ProjectsView e normaliza ?project=<uuid> em DevTasksView", async () => {
    const proj = {
      id: PROJECT_ID,
      workspace_id: mockWs.id,
      name: "Portal RedePronta",
      slug: "portal-redepronta",
      kind: "product" as const,
      status: "active" as const,
      description: null,
      domain: "portal.redepronta.com",
      dev_path: "/var/www/dev-portal.redepronta.com",
      prod_path: null,
      git_repo_url: null,
      stack: null,
      obsidian_path: null,
      is_archived: false,
      created_at: "2026-11-25T00:00:00Z",
      updated_at: null,
      tasks_count: 3,
      dev_tasks_count: 3,
      dev_tasks_open_count: 1,
      dev_tasks_by_stage: {},
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/projects")) {
        return { data: { items: [proj], total: 1, limit: 100, offset: 0 } } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [], total: 0 } } as never;
      }
      return { data: [] } as never;
    });

    window.history.replaceState(null, "", "/ia/projetos");
    const { unmount } = render(
      <RouterProvider>
        <ProjectsView />
      </RouterProvider>
    );

    const openTasksLink = await screen.findByRole("button", { name: /1 abertas \/ 3/i });
    fireEvent.click(openTasksLink);

    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/tarefas/todas");
      expect(window.location.search).toBe("?project=portal-redepronta");
    });

    unmount();

    // Legado ?project=<uuid> em DevTasksView é substituído por ?project=<slug>
    window.history.replaceState(null, "", `/ia/tarefas/todas?project=${PROJECT_ID}`);
    render(
      <RouterProvider>
        <DevTasksView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/ia/tarefas/todas");
      expect(window.location.search).toBe("?project=portal-redepronta");
    });
  });

  it("emite ?person=<slug> em PersonUserAccessModal e normaliza ?personId=<uuid> em MembersView", async () => {
    const personRecord: PessoasPerson = {
      id: PERSON_ID,
      workspace_id: mockWs.id,
      code: 105,
      name: "João Silva",
      slug: "joao-silva",
      profile_name: "João Silva",
      doc_num: null,
      person_type: "PF",
      status: "active",
      register_date: "2026-11-25",
      pf_rg: null,
      pf_birth_date: null,
      pf_gender: null,
      mother_name: null,
      father_name: null,
      place_of_birth: null,
      education_level: null,
      marital_status: null,
      pj_state_number: null,
      pj_city_number: null,
      pj_foundation_date: null,
      pj_cnae: null,
      ct_main_email: "joao@softforge.dev",
      ct_website_url: null,
      ct_mobile_phone: null,
      ct_whatsapp_phone: null,
      ct_landline_phone: null,
      addr_postcode: null,
      addr_street: null,
      addr_number: null,
      addr_complement: null,
      addr_neighborhood: null,
      addr_city: null,
      addr_state: null,
      addr_ibge_code: null,
      is_customer: false,
      is_supplier: false,
      is_employee: true,
      is_outsourced: false,
      is_seller: false,
      is_driver: false,
      is_carrier: false,
      is_requester: false,
      is_user: true,
      is_contact: false,
      notes: null,
      is_trashed: false,
      deleted_at: null,
      deleted_by_name: null,
      created_at: "2026-11-25T00:00:00Z",
      updated_at: "2026-11-25T00:00:00Z",
      groups: [],
      group_ids: [],
      user_id: "u-joao-1",
      user_email: "joao@softforge.dev",
      workspace_role: "member",
      custom_role_key: "member",
      workspace_role_label: "Member",
      access_suspended: false,
      whatsapp_contact_id: null,
      whatsapp_contact_name: null,
      financas_party_id: null,
      financial_entries_count: 0,
      documents_count: 0,
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/pessoas/list")) {
        return { data: [personRecord] } as never;
      }
      if (url.includes("/members")) {
        return { data: [] } as never;
      }
      if (url.includes("/roles")) {
        return { data: [] } as never;
      }
      if (url.includes("/invites")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    window.history.replaceState(null, "", "/pes/todas");
    const { unmount } = render(
      <RouterProvider>
        <PersonUserAccessModal
          open
          workspaceId={mockWs.id}
          person={personRecord}
          onClose={vi.fn()}
        />
      </RouterProvider>
    );

    const openMembersBtn = screen.getByRole("button", { name: /Abrir em Pessoas › Usuários/i });
    fireEvent.click(openMembersBtn);

    await waitFor(() => {
      expect(window.location.pathname).toBe("/pes/usuarios/membros");
      expect(window.location.search).toBe("?person=joao-silva");
    });

    unmount();

    // Legado ?personId=<uuid> em MembersView normaliza para ?person=<slug>
    window.history.replaceState(null, "", `/pes/usuarios/membros?personId=${PERSON_ID}`);
    render(
      <RouterProvider>
        <MembersView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/pes/usuarios/membros");
      expect(window.location.search).toBe("?person=joao-silva");
    });
  });
});
