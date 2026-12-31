import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  getMobileAppDefaultPath,
  getMobileNavFeaturesForApp,
  getMobileReadyApps,
  getRegisteredApps,
  getRegisteredFeatures,
} from "@/features/registry";
import { MobileHomeScreen } from "../MobileHomeScreen";
import { MobileShell, useMobileViewport } from "../MobileShell";
import {
  ShellDrawerProvider,
  useRegisterShellDrawer,
} from "@/components/ui/shell-drawer-context";

const mockWs = {
  id: "ws-mob-1",
  name: "Construtora Beta",
  slug: "beta",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-1", full_name: "Ana Operadora", email: "ana@beta.com" },
    logout: vi.fn(),
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    workspaces: [mockWs],
    activeWorkspace: mockWs,
    setActiveWorkspace: vi.fn(),
  }),
}));

vi.mock("@/core/theme", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  return {
    ...mod,
    useTheme: () => ({
      activeTheme: { custom_primary_color: "#2563eb", custom_logo_url: null },
    }),
  };
});

const FullscreenToggleChild = () => {
  const { setMobileFullscreen } = useMobileViewport();
  return (
    <button type="button" onClick={() => setMobileFullscreen(true)}>
      Ativar Chat Tela Cheia
    </button>
  );
};

describe("DP2-AST — Governança mobileReady, MobileHomeView e MobileShell", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  it("expõe mobileReady para Conversa, E-mail, Pessoas, Agêntico e Conta/Perfil no registry com abas dedicadas e guarda Desktop", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);
    const mobileApps = getMobileReadyApps(apps);

    expect(mobileApps.map((a) => a.id)).toEqual(["conversa", "email", "pessoas", "agentico"]);
    expect(apps.find((a) => a.id === "conta")?.mobileReady).toBe(true);
    expect(apps.find((a) => a.id === "financas")?.mobileReady).not.toBe(true);

    const conversaTabs = getMobileNavFeaturesForApp("conversa", features);
    expect(conversaTabs.map((t) => t.id)).toEqual([
      "conversa_inbox",
      "conversa_groups",
      "conversa_favorites",
      "conversa_contacts",
    ]);

    const emailTabs = getMobileNavFeaturesForApp("email", features);
    expect(emailTabs.map((t) => t.id)).toEqual([
      "webmail",
      "webmail_shared",
      "webmail_sent",
      "webmail_drafts",
    ]);

    const agenticoTabs = getMobileNavFeaturesForApp("agentico", features);
    expect(agenticoTabs.map((t) => t.id)).toEqual([
      "dev_tasks",
      "terminal_agy",
      "terminal",
    ]);

    const agenticoApp = apps.find((a) => a.id === "agentico")!;
    expect(getMobileAppDefaultPath(agenticoApp, features)).toBe("/ia/tarefas/todas");
    expect(features.find((f) => f.id === "projects")?.mobileReady).not.toBe(true);
    expect(features.find((f) => f.id === "terminal_claude")?.mobileReady).toBe(true);
  });

  it("renderiza MobileHomeView com grade contendo Apps mobileReady, header pt-safe sem py-3 e navegação para /ia/tarefas/todas no Agêntico", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    const apps = getRegisteredApps();

    render(<MobileHomeScreen registeredApps={apps} onNavigate={navigate} />);

    expect(screen.getByTestId("mobile-home-view")).toBeInTheDocument();
    const homeHeader = screen.getByTestId("mobile-home-header");
    expect(homeHeader.className).toContain("pt-safe");
    expect(homeHeader.className).not.toContain("py-3");

    expect(screen.getByTestId("mobile-home-app-conversa")).toBeInTheDocument();
    expect(screen.getByTestId("mobile-home-app-email")).toBeInTheDocument();
    expect(screen.getByTestId("mobile-home-app-agentico")).toBeInTheDocument();
    expect(screen.queryByTestId("mobile-home-app-financas")).toBeNull();
    expect(screen.getByTestId("mobile-home-app-pessoas")).toBeInTheDocument();

    await user.click(screen.getByTestId("mobile-home-app-conversa"));
    expect(navigate).toHaveBeenCalledWith("/crm/inbox");

    await user.click(screen.getByTestId("mobile-home-app-email"));
    expect(navigate).toHaveBeenCalledWith("/mail/inbox");

    await user.click(screen.getByTestId("mobile-home-app-pessoas"));
    expect(navigate).toHaveBeenCalledWith("/pes/todas");

    await user.click(screen.getByTestId("mobile-home-app-agentico"));
    expect(navigate).toHaveBeenCalledWith("/ia/tarefas/todas");

    await user.click(screen.getByRole("button", { name: "Minha Conta e Perfil" }));
    expect(navigate).toHaveBeenCalledWith("/conta/perfil");
  });

  it("abre o cadastro no app Pessoas; Usuários segue só no computador", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);
    const pessoasApp = apps.find((a) => a.id === "pessoas")!;
    const pessoasFeatures = features.filter((f) => f.appId === "pessoas");
    expect(pessoasFeatures.filter((f) => f.mobileReady).map((f) => f.id).sort()).toEqual([
      "pessoas_clientes",
      "pessoas_colaboradores",
      "pessoas_contatos",
      "pessoas_fornecedores",
      "pessoas_grupos",
      "pessoas_todas",
    ]);

    for (const feature of pessoasFeatures) {
      render(
        <MobileShell
          activeAppId="pessoas"
          activeAppMeta={pessoasApp}
          activeFeature={feature}
          registeredApps={apps}
          accessibleFeatures={features}
          navigate={vi.fn()}
        >
          <div>Página de Pessoas</div>
        </MobileShell>
      );
      if (feature.id !== "members") {
        expect(screen.getByTestId("mobile-shell-header")).toHaveTextContent(feature.label);
        expect(screen.getByText("Página de Pessoas")).toBeInTheDocument();
        expect(screen.queryByTestId("mobile-bottom-nav")).toBeNull();
      } else {
        expect(screen.getByTestId("mobile-desktop-only-guard")).toBeInTheDocument();
      }
      cleanup();
    }
  });

  it("renderiza MobileShell com 4 abas do Conversa, fullscreen 100dvh ocultando chrome, aba Agentes ativa em Claude e guarda Disponível no Desktop", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const conversaApp = apps.find((a) => a.id === "conversa")!;
    const inboxFeat = features.find((f) => f.id === "conversa_inbox")!;

    render(
      <MobileShell
        activeAppId="conversa"
        activeAppMeta={conversaApp}
        activeFeature={inboxFeat}
        registeredApps={apps}
        accessibleFeatures={features}
        navigate={navigate}
      >
        <FullscreenToggleChild />
      </MobileShell>
    );

    const shellHeader = screen.getByTestId("mobile-shell-header");
    expect(shellHeader).toBeInTheDocument();
    expect(shellHeader.className).toContain("pt-safe");
    const bottomNav = screen.getByTestId("mobile-bottom-nav");
    expect(bottomNav).toHaveTextContent("Conversas");
    expect(bottomNav).toHaveTextContent("Grupos");
    expect(bottomNav).toHaveTextContent("Favoritos");
    expect(bottomNav).toHaveTextContent("Contatos");

    await user.click(screen.getByRole("button", { name: "Ativar Chat Tela Cheia" }));
    expect(screen.queryByTestId("mobile-shell-header")).toBeNull();
    expect(screen.queryByTestId("mobile-bottom-nav")).toBeNull();

    // Agêntico em `/ia/claude` (instância sem fullscreen) destaca a aba Agentes e `/ia/projetos` exibe guarda desktop-only
    cleanup();
    const agenticoApp = apps.find((a) => a.id === "agentico")!;
    const claudeFeat = features.find((f) => f.id === "terminal_claude")!;
    const agentView = render(
      <MobileShell
        activeAppId="agentico"
        activeAppMeta={agenticoApp}
        activeFeature={claudeFeat}
        registeredApps={apps}
        accessibleFeatures={features}
        navigate={navigate}
      >
        <div>Claude Session</div>
      </MobileShell>
    );
    const agentTabBtn = screen.getByRole("button", { name: "Agentes" });
    expect(agentTabBtn).toHaveAttribute("aria-current", "page");

    const projectsFeat = features.find((f) => f.id === "projects")!;
    agentView.rerender(
      <MobileShell
        activeAppId="agentico"
        activeAppMeta={agenticoApp}
        activeFeature={projectsFeat}
        registeredApps={apps}
        accessibleFeatures={features}
        navigate={navigate}
      >
        <div>Projetos Desktop</div>
      </MobileShell>
    );
    expect(screen.getByTestId("mobile-desktop-only-guard")).toBeInTheDocument();

    // Rota desktop-only (ex.: finanças) exibe guarda limpa + Voltar para Início
    const financasApp = apps.find((a) => a.id === "financas")!;
    const finFeat = features.find((f) => f.appId === "financas");
    agentView.rerender(
      <MobileShell
        activeAppId="financas"
        activeAppMeta={financasApp}
        activeFeature={finFeat}
        registeredApps={apps}
        accessibleFeatures={features}
        navigate={navigate}
      >
        <div>Desktop content</div>
      </MobileShell>
    );

    expect(screen.getByTestId("mobile-desktop-only-guard")).toBeInTheDocument();
    expect(screen.getByText("Disponível na versão Desktop")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Voltar para Início" }));
    expect(navigate).toHaveBeenCalledWith("/home");
  });

  it("exibe botão hambúrguer (mobile-drawer-trigger) no header quando há drawer disponível e oculta quando hideSliceSettings", async () => {
    const user = userEvent.setup();
    const onToggle = vi.fn();
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);
    const conversaApp = apps.find((a) => a.id === "conversa")!;
    const inboxFeat = features.find((f) => f.id === "conversa_inbox")!;

    const DrawerRegistrar = ({ hidden }: { hidden?: boolean }) => {
      useRegisterShellDrawer(
        hidden
          ? { hidden: true }
          : {
              allowAllRoles: true,
              title: "Abrir Painel",
              ariaLabel: "Abrir Painel",
              onToggleCustomDrawer: onToggle,
            }
      );
      return <div>Conteúdo</div>;
    };

    const { rerender } = render(
      <ShellDrawerProvider workspaceRole="member" pathname="/crm/inbox">
        <MobileShell
          activeAppId="conversa"
          activeAppMeta={conversaApp}
          activeFeature={inboxFeat}
          registeredApps={apps}
          accessibleFeatures={features}
          navigate={vi.fn()}
        >
          <DrawerRegistrar />
        </MobileShell>
      </ShellDrawerProvider>
    );

    const mobileBtn = screen.getByTestId("mobile-drawer-trigger");
    expect(mobileBtn).toHaveAttribute("aria-label", "Abrir Painel");
    await user.click(mobileBtn);
    expect(onToggle).toHaveBeenCalledTimes(1);

    rerender(
      <ShellDrawerProvider workspaceRole="member" pathname="/crm/inbox">
        <MobileShell
          activeAppId="conversa"
          activeAppMeta={conversaApp}
          activeFeature={inboxFeat}
          registeredApps={apps}
          accessibleFeatures={features}
          navigate={vi.fn()}
        >
          <DrawerRegistrar hidden />
        </MobileShell>
      </ShellDrawerProvider>
    );

    expect(screen.queryByTestId("mobile-drawer-trigger")).toBeNull();
  });
});
