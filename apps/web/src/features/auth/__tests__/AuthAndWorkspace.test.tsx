import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { WorkspaceProvider, useWorkspaces, type Workspace } from "../../workspaces/WorkspaceContext";
import { AuthProvider, useAuth, type User } from "../AuthContext";
import { AuthForms } from "../AuthForms";
import {
  getFeatureBasePath,
  getRegisteredApps,
  getRegisteredFeatures,
  resolveAppBySlug,
  resolveFeatureBySlug,
} from "../../registry";

const mockUser: User = {
  id: "user-1",
  email: "dev@softforge.com",
  full_name: "Developer",
  is_active: true,
  is_superuser: false,
  created_at: "2026-10-15T00:00:00Z",
};

const mockWorkspaces: Workspace[] = [
  {
    id: "ws-1",
    name: "Workspace Alpha",
    slug: "workspace-alpha",
    owner_id: "user-1",
    role: "owner",
    created_at: "2026-10-15T00:00:00Z",
  },
  {
    id: "ws-2",
    name: "Workspace Beta",
    slug: "workspace-beta",
    owner_id: "user-1",
    role: "admin",
    created_at: "2026-10-15T00:00:00Z",
  },
];

const ProtectedShell: React.FC = () => {
  const { user, isLoading, logout } = useAuth();
  if (isLoading) return <div>Carregando...</div>;
  if (!user) return <AuthForms />;
  return (
    <WorkspaceProvider>
      <WorkspaceConsumer onLogout={logout} />
    </WorkspaceProvider>
  );
};

const WorkspaceConsumer: React.FC<{ onLogout: () => Promise<void> }> = ({ onLogout }) => {
  const { user } = useAuth();
  const { workspaces, activeWorkspace, setActiveWorkspace, createWorkspace } = useWorkspaces();

  return (
    <div>
      <span data-testid="current-user">{user?.email}</span>
      <span data-testid="active-workspace">{activeWorkspace?.name ?? "none"}</span>
      <span data-testid="workspace-count">{workspaces.length}</span>
      {workspaces.map((ws) => (
        <button key={ws.id} onClick={() => setActiveWorkspace(ws)}>
          Trocar para {ws.name}
        </button>
      ))}
      <button onClick={() => createWorkspace("Workspace Gamma")}>Criar Workspace</button>
      <button onClick={onLogout}>Sair</button>
    </div>
  );
};

describe("Auth, Route Guard & Workspace Switching", () => {
  it("redireciona para tela de login e limpa token quando /auth/me falha na inicialização", async () => {
    localStorage.setItem("softforge_access_token", "stale-token");
    vi.spyOn(AXIOS_INSTANCE, "get").mockRejectedValueOnce(new Error("Unauthorized"));

    render(
      <AuthProvider>
        <ProtectedShell />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Acessar Rede Pronta/i)).toBeInTheDocument();
    });
    expect(localStorage.getItem("softforge_access_token")).toBeNull();
  });

  it("realiza login via formulário, persiste JWT e carrega workspaces no contexto protegido", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url === "/api/v1/auth/me") {
        const token = localStorage.getItem("softforge_access_token");
        if (!token) throw new Error("No token");
        return { data: mockUser } as any;
      }
      if (url === "/api/v1/workspaces") {
        return { data: mockWorkspaces } as any;
      }
      throw new Error(`Unexpected GET ${url}`);
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => {
      if (url === "/api/v1/auth/login") {
        return { data: { access_token: "fresh-jwt-token" } } as any;
      }
      if (url === "/api/v1/auth/logout") {
        return { data: { ok: true } } as any;
      }
      throw new Error(`Unexpected POST ${url}`);
    });

    render(
      <AuthProvider>
        <ProtectedShell />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Acessar Rede Pronta/i)).toBeInTheDocument();
    });

    await user.type(screen.getByPlaceholderText("dev@softforge.com"), "dev@softforge.com");
    await user.type(screen.getByPlaceholderText("Mínimo 8 caracteres"), "Password123!");
    await user.click(screen.getByRole("button", { name: /Entrar na Plataforma/i }));

    await waitFor(() => {
      expect(screen.getByTestId("current-user")).toHaveTextContent("dev@softforge.com");
      expect(screen.getByTestId("active-workspace")).toHaveTextContent("Workspace Alpha");
    });
    expect(localStorage.getItem("softforge_access_token")).toBe("fresh-jwt-token");

    // Alterna para o segundo workspace
    await user.click(screen.getByRole("button", { name: "Trocar para Workspace Beta" }));
    expect(screen.getByTestId("active-workspace")).toHaveTextContent("Workspace Beta");

    // Faz logout e verifica retorno ao guard de autenticação
    await user.click(screen.getByRole("button", { name: "Sair" }));
    await waitFor(() => {
      expect(screen.getByText(/Acessar Rede Pronta/i)).toBeInTheDocument();
    });
    expect(localStorage.getItem("softforge_access_token")).toBeNull();
  });

  it("exibe mensagem de erro da API e limpa token quando as credenciais são inválidas", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockRejectedValueOnce(new Error("Unauthenticated"));
    vi.spyOn(AXIOS_INSTANCE, "post").mockRejectedValueOnce({
      response: { data: { message: "Credenciais inválidas." } },
    });

    render(
      <AuthProvider>
        <ProtectedShell />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Acessar Rede Pronta/i)).toBeInTheDocument();
    });

    await user.type(screen.getByPlaceholderText("dev@softforge.com"), "dev@softforge.com");
    await user.type(screen.getByPlaceholderText("Mínimo 8 caracteres"), "WrongPass123!");
    await user.click(screen.getByRole("button", { name: /Entrar na Plataforma/i }));

    await waitFor(() => {
      expect(screen.getByText("Credenciais inválidas.")).toBeInTheDocument();
    });
    expect(localStorage.getItem("softforge_access_token")).toBeNull();
  });

  it("cria novo workspace e o define imediatamente como workspace ativo", async () => {
    const user = userEvent.setup();
    localStorage.setItem("softforge_access_token", "valid-jwt");

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url === "/api/v1/auth/me") return { data: mockUser } as any;
      if (url === "/api/v1/workspaces") return { data: mockWorkspaces } as any;
      throw new Error(`Unexpected GET ${url}`);
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        id: "ws-3",
        name: "Workspace Gamma",
        slug: "workspace-gamma",
        owner_id: "user-1",
        role: "owner",
        created_at: "2026-10-15T00:00:00Z",
      },
    } as any);

    render(
      <AuthProvider>
        <ProtectedShell />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("active-workspace")).toHaveTextContent("Workspace Alpha");
    });

    await user.click(screen.getByRole("button", { name: "Criar Workspace" }));

    await waitFor(() => {
      expect(screen.getByTestId("active-workspace")).toHaveTextContent("Workspace Gamma");
      expect(screen.getByTestId("workspace-count")).toHaveTextContent("3");
    });
  });

  it("separa corretamente Apps macro (SoftForge Core vs Conversa) e rotas curtas /<app>/<slice>", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const coreApp = resolveAppBySlug("core", apps);
    const conversaApp = resolveAppBySlug("crm", apps);
    const conversaByLegacyAlias = resolveAppBySlug("conversa", apps);

    expect(coreApp).toBeDefined();
    expect(coreApp?.label).toBe("SoftForge");
    expect(coreApp?.features.every((f) => f.appId === "core")).toBe(true);

    if (conversaApp) {
      expect(conversaByLegacyAlias?.id).toBe("conversa");
      expect(conversaApp.label).toBe("Conversa");
      expect(conversaApp.features.every((f) => f.appId === "conversa")).toBe(true);
    }

    // O slice whatsapp ('Canais' + subsidebar) pertence ao App Conversa em /crm/wpp e mantém alias 'canais' (/canais/* e /crm/canais/* -> /crm/wpp/*)
    const waFeature = resolveFeatureBySlug("wpp", features, "conversa");
    if (waFeature) {
      const waByCanais = resolveFeatureBySlug("canais", features);
      const waByCrmCanais = resolveFeatureBySlug("canais", features, "conversa");
      expect(waByCanais?.id).toBe("whatsapp");
      expect(waByCrmCanais?.id).toBe("whatsapp");
      expect(waFeature.appId).toBe("conversa");
      expect(waFeature.slug).toBe("wpp");
      expect(waFeature.label).toBe("Canais");
      expect(waFeature.order).toBe(90);
      expect(waFeature.subNav?.[0]?.items.length).toBeGreaterThanOrEqual(6);
      expect(getFeatureBasePath(waFeature)).toBe("/crm/wpp");
    }
  });

  it("exibe skeleton neutro no /login sem cache local e aplica a cor configurada em --primary, --ring e --accent-foreground", async () => {
    localStorage.removeItem("softforge_public_branding_cache_v1");
    let resolveBranding!: (value: any) => void;
    const fetchSpy = vi.spyOn(window, "fetch").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveBranding = resolve;
        }) as any
    );

    const { unmount } = render(
      <AuthProvider>
        <AuthForms />
      </AuthProvider>
    );

    // Enquanto /public-branding não retorna e não há cache, exibe o skeleton neutro (sem flash azul)
    expect(screen.getByTestId("login-branding-skeleton")).toBeInTheDocument();

    resolveBranding({
      ok: true,
      json: async () => ({
        trade_name: "Rede Pronta",
        legal_name: "Rede Pronta",
        primary_color: "#ea580c",
        border_radius: "4px",
        login_headline: "Gestão Integrada",
        login_subtitle: "Acesse sua conta corporativa.",
        allow_public_register: false,
        show_docs_link: false,
      }),
    });

    await waitFor(() => {
      expect(screen.queryByTestId("login-branding-skeleton")).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Entrar na Plataforma/i })).toHaveStyle({
        backgroundColor: "#ea580c",
      });
    });

    const rootStyle = document.documentElement.style;
    expect(rootStyle.getPropertyValue("--sf-color-primary")).toBe("#ea580c");
    expect(rootStyle.getPropertyValue("--primary")).toBeTruthy();
    expect(rootStyle.getPropertyValue("--ring")).toBe(rootStyle.getPropertyValue("--primary"));
    expect(rootStyle.getPropertyValue("--accent-foreground")).toBe(
      rootStyle.getPropertyValue("--primary")
    );

    unmount();

    // No 2º acesso (com cache em localStorage), renderiza direto na cor configurada sem exibir skeleton
    render(
      <AuthProvider>
        <AuthForms />
      </AuthProvider>
    );
    expect(screen.queryByTestId("login-branding-skeleton")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Entrar na Plataforma/i })).toHaveStyle({
      backgroundColor: "#ea580c",
    });

    fetchSpy.mockRestore();
  });
});
