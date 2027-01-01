import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/core/i18n";
import { RouterProvider } from "@/core/router";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { AGENTICO_MODULES } from "@/features/workspaces/accessScope";
import { MembersView } from "../MembersView";

const mockWorkspace = {
  id: "ws-1",
  name: "Prime Motors",
  slug: "prime-motors",
  owner_id: "user-owner",
  role: "owner" as "owner" | "admin" | "member" | "viewer",
  created_at: "2026-12-14T10:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
    isLoading: false,
    hasInitialized: true,
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
    refreshWorkspaces: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
    isLoading: false,
    hasInitialized: true,
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
    refreshWorkspaces: vi.fn(),
  }),
}));

vi.mock("@/features/pessoas_todas/components/PersonFormModal", () => ({
  PersonFormModal: () => null,
}));

function renderMembers(initialPath = "/pes/usuarios/membros") {
  window.history.replaceState({}, "", initialPath);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <I18nProvider>
        <RouterProvider>
          <MembersView />
        </RouterProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}

describe("MembersView — Escopo de Acesso (allowed_modules)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockWorkspace.role = "owner";
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/members")) {
        return {
          data: [
            {
              id: "mem-owner",
              user_id: "user-owner",
              email: "dono@empresa.com",
              full_name: "Dono Geral",
              role: "owner",
              allowed_modules: ["carroz"],
              created_at: "2026-12-14T10:00:00Z",
            },
            {
              id: "mem-carroz",
              user_id: "user-carroz",
              email: "vendedor@carroz.dev",
              full_name: "Vendedor Carroz",
              role: "member",
              custom_role_key: "member",
              allowed_modules: ["carroz"],
              created_at: "2026-12-15T10:00:00Z",
            },
            {
              id: "mem-full",
              user_id: "user-full",
              email: "gestor@empresa.com",
              full_name: "Gestor Completo",
              role: "admin",
              custom_role_key: "admin",
              allowed_modules: null,
              created_at: "2026-12-15T10:00:00Z",
            },
          ],
        } as any;
      }
      if (url.endsWith("/invites")) return { data: [] } as any;
      if (url.endsWith("/roles")) {
        return {
          data: [
            {
              id: "role-owner",
              workspace_id: "ws-1",
              role_key: "owner",
              name: "Owner",
              base_role: "owner",
              is_system: true,
              permissions: {},
              members_count: 1,
              created_at: "2026-12-14T10:00:00Z",
              updated_at: "2026-12-14T10:00:00Z",
            },
            {
              id: "role-admin",
              workspace_id: "ws-1",
              role_key: "admin",
              name: "Admin",
              base_role: "admin",
              is_system: true,
              permissions: {},
              members_count: 1,
              created_at: "2026-12-14T10:00:00Z",
              updated_at: "2026-12-14T10:00:00Z",
            },
            {
              id: "role-member",
              workspace_id: "ws-1",
              role_key: "member",
              name: "Member",
              base_role: "member",
              is_system: true,
              permissions: {},
              members_count: 1,
              created_at: "2026-12-14T10:00:00Z",
              updated_at: "2026-12-14T10:00:00Z",
            },
          ],
        } as any;
      }
      if (url.endsWith("/pessoas/list")) return { data: [] } as any;
      throw new Error(`Unexpected GET ${url}`);
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe escopo de acesso na tabela e envia allowed_modules=['carroz'] ao provisionar novo usuário", async () => {
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "mem-new",
        user_id: "user-new",
        email: "novo@carroz.dev",
        full_name: "Novo Carroz",
        role: "member",
        allowed_modules: ["carroz"],
        user_created: true,
        created_at: "2026-12-16T10:00:00Z",
      },
    } as any);

    renderMembers("/pes/usuarios/membros");

    await waitFor(() => {
      expect(screen.getByText("Vendedor Carroz")).toBeInTheDocument();
    });

    expect(screen.getAllByText("SoftForge Completo")).toHaveLength(2);
    expect(screen.getByText("Apenas Carroz")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Novo Usuário/i }));

    fireEvent.change(screen.getByPlaceholderText("Nome completo do colaborador ou usuário"), {
      target: { value: "Novo Carroz" },
    });
    fireEvent.change(screen.getByPlaceholderText("usuario@empresa.com"), {
      target: { value: "novo@carroz.dev" },
    });

    const scopeSelect = screen.getByLabelText("Escopo de Acesso");
    fireEvent.change(scopeSelect, { target: { value: "carroz" } });

    fireEvent.click(screen.getByRole("button", { name: /Criar Usuário Agora/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/members",
        expect.objectContaining({
          email: "novo@carroz.dev",
          role: "member",
          allowed_modules: ["carroz"],
        })
      );
    });
  });

  it("permite alternar escopo de acesso ao editar papel de membro não-owner", async () => {
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({ data: {} } as any);

    renderMembers("/pes/usuarios/membros");

    await waitFor(() => {
      expect(screen.getByText("Gestor Completo")).toBeInTheDocument();
    });

    const actionMenuBtn = screen.getByTitle("Ações para Gestor Completo");
    fireEvent.click(actionMenuBtn);

    const editItem = await screen.findByRole("button", { name: /Alterar Papel \/ Cargo/i });
    fireEvent.click(editItem);

    const editScopeSelect = screen.getByLabelText("Escopo de Acesso");
    expect(editScopeSelect).toHaveValue("full");
    fireEvent.change(editScopeSelect, { target: { value: "carroz" } });

    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/members/user-full",
        expect.objectContaining({
          role: "admin",
          custom_role_key: "admin",
          allowed_modules: ["carroz"],
        })
      );
    });
  });

  it.each(["viewer", "member"] as const)("esconde de %s as ações que exigem admin", async (role) => {
    mockWorkspace.role = role;
    renderMembers("/pes/usuarios/membros");
    await screen.findByText("Gestor Completo");

    expect(screen.queryByRole("button", { name: "Novo Usuário" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Ações para Gestor Completo"));
    expect(await screen.findByRole("button", { name: "Copiar E-mail" })).toBeInTheDocument();
    for (const name of [/Alterar Papel/, /Redefinir Senha/, /Revogar Acesso/]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
  });

  it("mantém as ações para admin", async () => {
    mockWorkspace.role = "admin";
    renderMembers("/pes/usuarios/membros");
    await screen.findByText("Gestor Completo");
    expect(screen.getByRole("button", { name: "Novo Usuário" })).toBeInTheDocument();
  });

  it("grava só os módulos do Agêntico ao escolher Apenas Agêntico", async () => {
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({ data: {} } as any);
    renderMembers("/pes/usuarios/membros");
    await screen.findByText("Gestor Completo");
    fireEvent.click(screen.getByTitle("Ações para Gestor Completo"));
    fireEvent.click(await screen.findByRole("button", { name: /Alterar Papel/ }));
    fireEvent.change(screen.getByLabelText("Escopo de Acesso"), { target: { value: "agentico" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/members/user-full",
        expect.objectContaining({ role: "admin", allowed_modules: AGENTICO_MODULES })
      );
    });
  });

  describe("no celular", () => {
    const desktopWidth = window.innerWidth;
    beforeEach(() => {
      window.innerWidth = 390;
    });
    afterEach(() => {
      window.innerWidth = desktopWidth;
    });

    it("troca a tabela por cartões e mantém a edição de acesso", async () => {
      renderMembers("/pes/usuarios/membros");
      await screen.findByText("Gestor Completo");
      expect(screen.queryByRole("table")).not.toBeInTheDocument();
      expect(screen.getByRole("list", { name: "Usuários" }).children).toHaveLength(3);
      fireEvent.click(screen.getByTitle("Ações para Vendedor Carroz"));
      fireEvent.click(await screen.findByRole("button", { name: /Alterar Papel/ }));
      expect(screen.getByLabelText("Escopo de Acesso")).toHaveValue("carroz");
    });

    it("só revoga o acesso depois da confirmação", async () => {
      const deleteSpy = vi.spyOn(AXIOS_INSTANCE, "delete").mockResolvedValue({ data: {} } as any);
      const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
      renderMembers("/pes/usuarios/membros");
      await screen.findByText("Gestor Completo");
      const revoke = async () => {
        fireEvent.click(screen.getByTitle("Ações para Gestor Completo"));
        fireEvent.click(await screen.findByRole("button", { name: /Revogar Acesso/ }));
      };
      await revoke();
      expect(confirmSpy).toHaveBeenCalled();
      expect(deleteSpy).not.toHaveBeenCalled();
      confirmSpy.mockReturnValue(true);
      await revoke();
      await waitFor(() =>
        expect(deleteSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/members/user-full")
      );
    });
  });
});
