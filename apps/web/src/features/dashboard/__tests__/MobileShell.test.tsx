import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  getMobileNavFeaturesForApp,
  getMobileReadyApps,
  getRegisteredApps,
  getRegisteredFeatures,
} from "@/features/registry";
import { MobileHomeScreen } from "../MobileHomeScreen";
import { MobileShell, useMobileViewport } from "../MobileShell";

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

  it("expõe mobileReady apenas para Conversa e Conta/Perfil no registry, mantendo 4 abas mobile do Conversa", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);
    const mobileApps = getMobileReadyApps(apps);

    expect(mobileApps.map((a) => a.id)).toEqual(["conversa"]);
    expect(apps.find((a) => a.id === "conta")?.mobileReady).toBe(true);
    expect(apps.find((a) => a.id === "financas")?.mobileReady).not.toBe(true);

    const conversaTabs = getMobileNavFeaturesForApp("conversa", features);
    expect(conversaTabs.map((t) => t.id)).toEqual([
      "conversa_inbox",
      "conversa_groups",
      "conversa_favorites",
      "conversa_contacts",
    ]);
  });

  it("renderiza MobileHomeView com grade contendo apenas Apps mobileReady e cabeçalho com perfil/tema", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    const apps = getRegisteredApps();

    render(<MobileHomeScreen registeredApps={apps} onNavigate={navigate} />);

    expect(screen.getByTestId("mobile-home-view")).toBeInTheDocument();
    expect(screen.getByTestId("mobile-home-app-conversa")).toBeInTheDocument();
    expect(screen.queryByTestId("mobile-home-app-financas")).toBeNull();
    expect(screen.queryByTestId("mobile-home-app-pessoas")).toBeNull();
    expect(screen.queryByTestId("mobile-home-app-agentico")).toBeNull();

    await user.click(screen.getByTestId("mobile-home-app-conversa"));
    expect(navigate).toHaveBeenCalledWith("/crm/inbox");

    await user.click(screen.getByRole("button", { name: "Minha Conta e Perfil" }));
    expect(navigate).toHaveBeenCalledWith("/conta/perfil");
  });

  it("renderiza MobileShell com 4 abas do Conversa, fullscreen 100dvh ocultando chrome e guarda Disponível no Desktop para rotas não adaptadas", async () => {
    const user = userEvent.setup();
    const navigate = vi.fn();
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const conversaApp = apps.find((a) => a.id === "conversa")!;
    const inboxFeat = features.find((f) => f.id === "conversa_inbox")!;

    const { rerender } = render(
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

    expect(screen.getByTestId("mobile-shell-header")).toBeInTheDocument();
    const bottomNav = screen.getByTestId("mobile-bottom-nav");
    expect(bottomNav).toHaveTextContent("Conversas");
    expect(bottomNav).toHaveTextContent("Grupos");
    expect(bottomNav).toHaveTextContent("Favoritos");
    expect(bottomNav).toHaveTextContent("Contatos");

    await user.click(screen.getByRole("button", { name: "Ativar Chat Tela Cheia" }));
    expect(screen.queryByTestId("mobile-shell-header")).toBeNull();
    expect(screen.queryByTestId("mobile-bottom-nav")).toBeNull();

    // Rota desktop-only (ex.: finanças) exibe guarda limpa + Voltar para Início
    const financasApp = apps.find((a) => a.id === "financas")!;
    const finFeat = features.find((f) => f.appId === "financas");
    rerender(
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
});
