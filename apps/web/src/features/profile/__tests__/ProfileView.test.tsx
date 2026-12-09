import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppLauncher } from "@/components/ui/app-launcher";
import { writeSessionAppTabs } from "@/core/router";
import { BillingView } from "@/features/billing/BillingView";
import { FEATURE_META } from "@/features/profile/meta";
import type { ProfileFeedPost } from "@/features/profile/profileApi";
import { ProfileView } from "@/features/profile/ProfileView";
import { getRegisteredApps, getRegisteredFeatures } from "@/features/registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockNavigate = vi.fn();
let mockPathname = "/conta/perfil";
let mockSegments = ["conta", "perfil"];

const authUserMock = {
  id: "user-owner-1",
  email: "owner@softforge.local",
  full_name: "Maurício Owner",
  avatar_url: null as string | null,
  bio: "Arquiteto SoftForge",
  job_title: "CTO",
  department: "Engenharia",
  preferred_font_scale: "",
  is_active: true,
  is_superuser: false,
  created_at: "2026-11-20T12:00:00Z",
};

const mockWorkspaceState = {
  id: "ws-1",
  name: "Workspace Teste",
  slug: "teste",
  owner_id: "user-owner-1",
  role: "owner" as "owner" | "admin" | "member" | "viewer",
  created_at: "2026-11-20T12:00:00Z",
};

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/auth/AuthContext")>();
  return {
    ...actual,
    useAuth: () => ({
      user: authUserMock,
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn().mockResolvedValue(undefined),
      updateUser: vi.fn(),
    }),
    useOptionalAuth: () => ({
      user: authUserMock,
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn().mockResolvedValue(undefined),
      updateUser: vi.fn(),
    }),
  };
});

vi.mock("@/features/workspaces/WorkspaceContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/workspaces/WorkspaceContext")>();
  return {
    ...actual,
    useWorkspaces: () => ({
      workspaces: [mockWorkspaceState],
      activeWorkspace: mockWorkspaceState,
      isLoading: false,
      hasInitialized: true,
      setActiveWorkspace: vi.fn(),
      createWorkspace: vi.fn(),
      refreshWorkspaces: vi.fn().mockResolvedValue(undefined),
    }),
    useOptionalWorkspaces: () => ({
      workspaces: [mockWorkspaceState],
      activeWorkspace: mockWorkspaceState,
      isLoading: false,
      hasInitialized: true,
      setActiveWorkspace: vi.fn(),
      createWorkspace: vi.fn(),
      refreshWorkspaces: vi.fn().mockResolvedValue(undefined),
    }),
  };
});

vi.mock("@/core/theme", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/theme")>();
  return {
    ...actual,
    useTheme: () => ({
      activeTheme: null,
      systemThemes: [],
      isLoading: false,
      isThemeReady: true,
      refreshTheme: vi.fn().mockResolvedValue(undefined),
      updateTheme: vi.fn().mockResolvedValue(undefined),
    }),
  };
});

vi.mock("@/core/router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/router")>();
  return {
    ...actual,
    useRouter: () => ({
      pathname: mockPathname,
      search: "",
      hash: "",
      segments: mockSegments,
      navigate: mockNavigate,
    }),
  };
});

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("App Minha Conta (/conta/*) — Perfil, Meu Feed, Endereço, Segurança & Pagamentos", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    mockNavigate.mockReset();
    mockPathname = "/conta/perfil";
    mockSegments = ["conta", "perfil"];
    mockWorkspaceState.role = "owner";
  });

  afterEach(() => {
    cleanup();
  });

  it("registra App Minha Conta oculto da grade 9-pontos (showInLauncher=false), pesquisável via Ctrl+K e migra abas legadas /perfil* e /pix", () => {
    expect(FEATURE_META.appId).toBe("conta");
    expect(FEATURE_META.showInSidebar).toBe(true);
    expect(FEATURE_META.sidebarSection).toBe("Identidade");
    expect(FEATURE_META.subNav).toBeUndefined();

    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);
    const contaApp = apps.find((a) => a.id === "conta");
    expect(contaApp).toBeDefined();
    expect(contaApp?.showInLauncher).toBe(false);
    expect(contaApp?.defaultPath).toBe("/conta/perfil");

    render(
      <AppLauncher
        apps={apps}
        features={features}
        activeAppId="core"
        onNavigate={mockNavigate}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Menu de Aplicativos" }));
    expect(screen.queryByRole("link", { name: /Minha Conta/i })).toBeNull();

    const searchInput = screen.getByLabelText("Pesquisar aplicativo");
    fireEvent.change(searchInput, { target: { value: "Meu Feed" } });
    expect(screen.getByRole("link", { name: /Meu Feed/i }).getAttribute("href")).toBe(
      "/conta/feed"
    );

    fireEvent.change(searchInput, { target: { value: "Empresa" } });
    expect(screen.getByRole("link", { name: /Perfil/i }).getAttribute("href")).toBe(
      "/conta/perfil"
    );

    expect(
      writeSessionAppTabs([{ app_id: "core", last_path: "/perfil" }], false)
    ).toEqual([{ app_id: "conta", last_path: "/conta/perfil" }]);
    expect(
      writeSessionAppTabs([{ app_id: "core", last_path: "/perfil/endereco" }], false)
    ).toEqual([{ app_id: "conta", last_path: "/conta/endereco" }]);
    expect(
      writeSessionAppTabs([{ app_id: "core", last_path: "/pix" }], false)
    ).toEqual([{ app_id: "conta", last_path: "/conta/pagamentos" }]);
    expect(
      writeSessionAppTabs([{ app_id: "core", last_path: "/empresa" }], false)
    ).toEqual([{ app_id: "conta", last_path: "/conta/perfil" }]);
  });

  it("abre Perfil por padrão em /conta/perfil sem SliceSettingsDrawer, sem space-y-6 na raiz e salva cargo/departamento/bio", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url === "/api/v1/workspaces/ws-1/tenant-profile") {
        return {
          data: {
            trade_name: "Workspace Teste",
            legal_name: "Workspace Teste Ltda",
            cnpj: null,
            logo_url: null,
            login_headline: "",
            login_subtitle: "",
            login_bg_url: null,
            support_email: null,
            support_phone: null,
            website_url: null,
            allow_public_register: false,
            show_docs_link: false,
          },
        } as never;
      }
      return { data: {} } as never;
    });
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: {
        ...authUserMock,
        job_title: "Principal Engineer",
        department: "Arquitetura",
        bio: "Construindo apps modulares.",
      },
    } as never);

    const { container } = render(<ProfileView />);

    expect(screen.getByText("Dados Pessoais & Foto de Perfil")).toBeTruthy();
    expect(screen.getByText("Empresa")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Alterar Senha" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();

    const rootEl = container.firstElementChild;
    expect(rootEl?.className || "").not.toContain("space-y-6");

    fireEvent.change(screen.getByLabelText("Cargo / Função"), {
      target: { value: "Principal Engineer" },
    });
    fireEvent.change(screen.getByLabelText("Departamento / Área"), {
      target: { value: "Arquitetura" },
    });
    fireEvent.change(screen.getByLabelText("Bio / Sobre Você"), {
      target: { value: "Construindo apps modulares." },
    });
    const personalForm = screen.getByLabelText("Cargo / Função").closest("form")!;
    fireEvent.click(within(personalForm).getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/auth/me",
        expect.objectContaining({
          job_title: "Principal Engineer",
          department: "Arquitetura",
          bio: "Construindo apps modulares.",
        })
      );
    });
  });

  it("renderiza /conta/feed híbrido, valida bloqueio SVG, publica post, alterna curtida, comenta e filtra fonte", async () => {
    mockPathname = "/conta/feed";
    mockSegments = ["conta", "feed"];

    let posts: ProfileFeedPost[] = [
      {
        id: "post-1",
        workspace_id: "ws-1",
        author: {
          id: "user-owner-1",
          full_name: "Maurício Owner",
          email: "owner@softforge.local",
          avatar_url: null,
          job_title: "CTO",
          department: "Engenharia",
          bio: "Arquiteto SoftForge",
        },
        content: "Kickoff do App Minha Conta concluído!",
        visibility: "workspace" as const,
        attachments: [],
        likes_count: 0,
        liked_by_me: false,
        comments_count: 0,
        comments: [],
        can_edit: true,
        can_delete: true,
        created_at: "2026-11-23T15:00:00Z",
        updated_at: "2026-11-23T15:00:00Z",
      },
    ];

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string, config?: any) => {
      if (url.includes("/profile/feed")) {
        const source = config?.params?.source || "all";
        const items = [
          ...(source !== "activity"
            ? posts.map((p) => ({
                kind: "post",
                id: `post:${p.id}`,
                created_at: p.created_at,
                post: p,
                activity: null,
              }))
            : []),
          ...(source !== "posts"
            ? [
                {
                  kind: "activity",
                  id: "activity:act-1",
                  created_at: "2026-11-23T14:00:00Z",
                  post: null,
                  activity: {
                    id: "act-1",
                    action: "auth.profile_update",
                    action_label: "Atualizou dados do perfil",
                    resource_type: "user",
                    resource_id: "user-owner-1",
                    created_at: "2026-11-23T14:00:00Z",
                  },
                },
              ]
            : []),
        ];
        return {
          data: {
            items,
            total: items.length,
            total_posts: posts.length,
            total_activities: 1,
            page: 1,
            page_size: 20,
            target_user: posts[0].author,
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, body?: any) => {
      if (url.endsWith("/profile/feed/posts")) {
        const created = {
          ...posts[0],
          id: "post-2",
          content: body.content,
          visibility: body.visibility,
        };
        posts = [created, ...posts];
        return { data: created } as never;
      }
      if (url.endsWith("/like")) {
        posts = posts.map((p) =>
          p.id === "post-1" ? { ...p, liked_by_me: true, likes_count: 1 } : p
        );
        return { data: { post_id: "post-1", liked: true, likes_count: 1 } } as never;
      }
      if (url.endsWith("/comments")) {
        const cmt = {
          id: "cmt-1",
          post_id: "post-1",
          content: body.content,
          author: posts[0].author,
          can_delete: true,
          created_at: "2026-11-23T15:10:00Z",
          updated_at: "2026-11-23T15:10:00Z",
        };
        posts = posts.map((p) =>
          p.id === "post-1"
            ? { ...p, comments_count: p.comments_count + 1, comments: [cmt] }
            : p
        );
        return { data: cmt } as never;
      }
      return { data: {} } as never;
    });

    renderWithQuery(<ProfileView />);

    expect(await screen.findByText("Kickoff do App Minha Conta concluído!")).toBeInTheDocument();
    expect(screen.getByText("Atualizou dados do perfil")).toBeInTheDocument();

    // Valida bloqueio client-side de SVG
    const fileInput = screen.getByLabelText("Selecionar imagem ou documento para o Meu Feed");
    const svgFile = new File(["<svg></svg>"], "malicious.svg", { type: "image/svg+xml" });
    fireEvent.change(fileInput, { target: { files: [svgFile] } });
    expect(await screen.findByText(/Arquivos SVG não são permitidos/i)).toBeInTheDocument();

    // Publica novo post
    fireEvent.change(screen.getByLabelText("Compartilhar atualização no workspace"), {
      target: { value: "Nova atualização para a Intranet!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Publicar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/profile/feed/posts",
        expect.objectContaining({
          content: "Nova atualização para a Intranet!",
          visibility: "workspace",
        })
      );
    });
    expect(await screen.findByText("Nova atualização para a Intranet!")).toBeInTheDocument();

    // Curtir e comentar
    const likeButtons = screen.getAllByRole("button", { name: /^Curtir/i });
    fireEvent.click(likeButtons[likeButtons.length - 1]);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/profile/feed/posts/post-1/like"
      );
    });

    const commentInputs = screen.getAllByPlaceholderText("Escreva um comentário...");
    fireEvent.change(commentInputs[commentInputs.length - 1], {
      target: { value: "Excelente marco!" },
    });
    const commentButtons = screen.getAllByRole("button", { name: "Comentar" });
    fireEvent.click(commentButtons[commentButtons.length - 1]);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/profile/feed/posts/post-1/comments",
        { content: "Excelente marco!" }
      );
    });

    // Filtra para somente Atividades do sistema
    fireEvent.click(screen.getByRole("tab", { name: "Atividades do sistema" }));
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/profile/feed",
        expect.objectContaining({ params: expect.objectContaining({ source: "activity" }) })
      );
    });
  });

  it("renderiza /conta/endereco com busca CEP BrasilAPI, salvamento em Pessoas e link condicional Abrir em Pessoas", async () => {
    mockPathname = "/conta/endereco";
    mockSegments = ["conta", "endereco"];

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/pessoas/me/address")) {
        return {
          data: {
            person_id: "person-1",
            person_code: 101,
            person_name: "Maurício Owner",
            workspace_id: "ws-1",
            can_open_in_pessoas: true,
            addr_postcode: "",
            addr_street: "",
            addr_number: "",
            addr_complement: "",
            addr_neighborhood: "",
            addr_city: "",
            addr_state: "",
            addr_ibge_code: null,
          },
        } as never;
      }
      if (url.includes("/brasilapi/cep/30140071")) {
        return {
          data: {
            cep: "30140-071",
            street: "Avenida Brasil",
            neighborhood: "Funcionários",
            city: "Belo Horizonte",
            state: "MG",
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: {
        person_id: "person-1",
        person_code: 101,
        person_name: "Maurício Owner",
        workspace_id: "ws-1",
        can_open_in_pessoas: true,
        addr_postcode: "30140-071",
        addr_street: "Avenida Brasil",
        addr_number: "1000",
        addr_complement: "Sala 12",
        addr_neighborhood: "Funcionários",
        addr_city: "Belo Horizonte",
        addr_state: "MG",
        addr_ibge_code: null,
      },
    } as never);

    render(<ProfileView />);

    expect(await screen.findByText("#101 — Maurício Owner")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Abrir em Pessoas/i })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("CEP"), { target: { value: "30140071" } });
    fireEvent.click(screen.getByRole("button", { name: /Buscar CEP/i }));

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith("/api/v1/brasilapi/cep/30140071");
      expect((screen.getByLabelText("Logradouro") as HTMLInputElement).value).toBe(
        "Avenida Brasil"
      );
      expect((screen.getByLabelText("Cidade") as HTMLInputElement).value).toBe("Belo Horizonte");
      expect((screen.getByLabelText("UF") as HTMLInputElement).value).toBe("MG");
    });

    fireEvent.change(screen.getByLabelText("Número"), { target: { value: "1000" } });
    fireEvent.change(screen.getByLabelText("Complemento"), { target: { value: "Sala 12" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/pessoas/me/address",
        expect.objectContaining({
          addr_postcode: "30140-071",
          addr_street: "Avenida Brasil",
          addr_number: "1000",
          addr_city: "Belo Horizonte",
          addr_state: "MG",
        })
      );
    });

    // Quando can_open_in_pessoas=false (ex.: Viewer sem acesso à listagem Pessoas), oculta o link
    cleanup();
    getSpy.mockImplementationOnce(async () => ({
      data: {
        person_id: "person-2",
        person_code: 102,
        person_name: "Convidado Viewer",
        workspace_id: "ws-1",
        can_open_in_pessoas: false,
        addr_postcode: null,
        addr_street: null,
        addr_number: null,
        addr_complement: null,
        addr_neighborhood: null,
        addr_city: null,
        addr_state: null,
        addr_ibge_code: null,
      },
    }) as never);

    render(<ProfileView />);
    expect(await screen.findByText("#102 — Convidado Viewer")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Abrir em Pessoas/i })).toBeNull();
  });

  it("renderiza /conta/seguranca com Alterar Senha, resumo OAuth/sessões e ação Encerrar outras sessões", async () => {
    mockPathname = "/conta/seguranca";
    mockSegments = ["conta", "seguranca"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        email: "owner@softforge.local",
        has_password: true,
        oauth_providers: ["google"],
        oauth_accounts: [
          {
            provider: "google",
            provider_email: "owner.pessoal@gmail.com",
          },
        ],
        google_oauth_configured: true,
        active_sessions_count: 3,
      },
    } as never);

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        revoked_count: 2,
        active_sessions_count: 1,
        message: "2 outra(s) sessão(ões) encerrada(s) com sucesso.",
      },
    } as never);

    const deleteSpy = vi.spyOn(AXIOS_INSTANCE, "delete").mockResolvedValue({
      data: {
        email: "owner@softforge.local",
        has_password: true,
        oauth_providers: [],
        oauth_accounts: [],
        google_oauth_configured: true,
        active_sessions_count: 3,
      },
    } as never);

    render(<ProfileView />);

    expect(screen.getByRole("heading", { name: "Alterar Senha" })).toBeInTheDocument();
    expect(await screen.findByText("Google")).toBeInTheDocument();
    expect(screen.getByText("owner.pessoal@gmail.com")).toBeInTheDocument();
    expect(screen.getByTestId("profile-active-sessions-count").textContent).toBe("3");

    const revokeBtn = screen.getByRole("button", { name: /Encerrar outras sessões/i });
    expect(revokeBtn).not.toBeDisabled();
    fireEvent.click(revokeBtn);

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/auth/me/sessions/revoke-others",
        expect.any(Object)
      );
      expect(screen.getByTestId("profile-active-sessions-count").textContent).toBe("1");
      expect(
        screen.getByText("2 outra(s) sessão(ões) encerrada(s) com sucesso.")
      ).toBeInTheDocument();
    });

    const unlinkBtn = screen.getByRole("button", { name: /Desvincular conta Google/i });
    fireEvent.click(unlinkBtn);
    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith("/api/v1/auth/me/oauth/google");
      expect(screen.getByText("Conta Google desvinculada com sucesso.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Vincular conta Google/i })).toBeInTheDocument();
    });
  });

  it("alinha BillingView (/conta/pagamentos) ao contrato /api/v1/billing/plans, /subscription e /checkout e restringe a owner/admin", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url === "/api/v1/billing/plans") {
        return {
          data: [
            {
              tier: "free",
              name: "Starter",
              price_cents: 0,
              max_projects: 3,
              max_members: 2,
              features: ["Auth JWT"],
            },
            {
              tier: "pro",
              name: "Profissional",
              price_cents: 4900,
              max_projects: 25,
              max_members: 10,
              features: ["Webhooks"],
            },
          ],
        } as never;
      }
      if (url === "/api/v1/billing/subscription") {
        return {
          data: {
            id: "sub-1",
            workspace_id: "ws-1",
            plan_tier: "free",
            status: "active",
            max_projects: 3,
            max_members: 2,
            current_period_end: null,
            cancel_at_period_end: false,
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        subscription: {
          id: "sub-1",
          workspace_id: "ws-1",
          plan_tier: "pro",
          status: "active",
          max_projects: 25,
          max_members: 10,
          cancel_at_period_end: false,
        },
        invoice: {
          id: "inv-1",
          amount_cents: 4900,
          status: "pending",
          payment_method: "pix",
          pix_copy_paste: "000201PIXTESTE123",
          pix_qr_code: "pix-qr-data",
        },
        message: "Checkout gerado",
      },
    } as never);

    render(<BillingView />);

    expect(await screen.findByText("Profissional")).toBeInTheDocument();
    expect(screen.getByText("Plano ativo")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Assinar via Pix/i }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/billing/checkout",
        expect.objectContaining({
          target_type: "workspace",
          workspace_id: "ws-1",
          plan_tier: "pro",
          payment_method: "pix",
          payer_email: "owner@softforge.local",
        })
      );
      expect(screen.getByDisplayValue("000201PIXTESTE123")).toBeInTheDocument();
    });

    cleanup();
    mockWorkspaceState.role = "member";
    render(<BillingView />);
    expect(screen.getByText("Acesso restrito à gestão financeira")).toBeInTheDocument();
  });

  it("exibe seção Empresa em /conta/perfil para owner e admin, salva tenant-profile/slug e oculta para member/viewer", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url === "/api/v1/workspaces/ws-1/tenant-profile") {
        return {
          data: {
            trade_name: "Rede Pronta",
            legal_name: "Rede Pronta Soluções Ltda",
            cnpj: "12.345.678/0001-90",
            logo_url: null,
            login_headline: "Headline Teste",
            login_subtitle: "Subtitulo Teste",
            login_bg_url: null,
            support_email: "suporte@redepronta.com",
            support_phone: "(11) 99999-0000",
            website_url: "https://redepronta.com",
            allow_public_register: false,
            show_docs_link: true,
          },
        } as never;
      }
      return { data: {} } as never;
    });
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: { ...mockWorkspaceState, slug: "rdp-novo" },
    } as never);
    const putSpy = vi.spyOn(AXIOS_INSTANCE, "put").mockImplementation(async (_url, body) => ({
      data: body,
    }) as never);

    mockWorkspaceState.role = "admin";
    render(<ProfileView />);

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/tenant-profile");
      expect(screen.getByDisplayValue("Rede Pronta")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Nome Fantasia / Exibição *"), {
      target: { value: "Rede Pronta Atualizada" },
    });
    fireEvent.change(screen.getByLabelText("Slug Curto (`/ws/<slug>/`)"), {
      target: { value: "rdp-novo" },
    });

    const companyCard = document.getElementById("empresa")!;
    fireEvent.click(within(companyCard).getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1", {
        slug: "rdp-novo",
      });
      expect(putSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/tenant-profile",
        expect.objectContaining({
          trade_name: "Rede Pronta Atualizada",
          legal_name: "Rede Pronta Soluções Ltda",
          login_headline: "Headline Teste",
          show_docs_link: true,
        })
      );
      expect(
        screen.getByText("Dados institucionais da empresa atualizados.")
      ).toBeInTheDocument();
    });

    cleanup();
    getSpy.mockClear();

    mockWorkspaceState.role = "member";
    render(<ProfileView />);
    expect(screen.getByText("Dados Pessoais & Foto de Perfil")).toBeInTheDocument();
    expect(document.getElementById("empresa")).toBeNull();
    expect(getSpy).not.toHaveBeenCalled();

    cleanup();
    mockWorkspaceState.role = "viewer";
    render(<ProfileView />);
    expect(document.getElementById("empresa")).toBeNull();
    expect(getSpy).not.toHaveBeenCalled();
  });
});
