import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { IconRobot, IconWallet } from "@tabler/icons-react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ShellDrawerProvider,
  useOptionalShellDrawerTrigger,
} from "@/components/ui/shell-drawer-context";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { StartpageView } from "../StartpageView";

const ShellTriggerButton = () => {
  const drawer = useOptionalShellDrawerTrigger();
  if (!drawer?.showDrawerButton) return null;
  return (
    <button
      type="button"
      data-testid="test-shell-drawer-trigger"
      aria-label={drawer.ariaLabel}
      aria-expanded={drawer.isDrawerOpen}
      onClick={drawer.onToggleDrawer}
    >
      Menu
    </button>
  );
};

function renderWithShell(ui: React.ReactElement) {
  return render(
    <ShellDrawerProvider workspaceRole="member" pathname="/home/inicio">
      <ShellTriggerButton />
      <div data-testid="page-body">{ui}</div>
    </ShellDrawerProvider>
  );
}

const STORAGE_KEY = "softforge_home_icon_size_ws-home-1_u-home-1";

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: {
      id: "u-home-1",
      full_name: "Ana Operadora",
      email: "ana@redepronta.com",
    },
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: {
      id: "ws-home-1",
      name: "SoftForge",
      slug: "softforge",
      owner_id: "u-home-1",
      role: "owner",
      created_at: "2026-12-20T00:00:00Z",
    },
    workspaces: [],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
}));

vi.mock("@/core/router", () => ({
  openOrFocusAppTab: vi.fn(),
  useOpenAppTabs: () => new Set<string>(["ia"]),
  useRouter: () => ({
    navigate: vi.fn(),
    path: "/home/inicio",
  }),
}));

vi.mock("@/features/registry", () => ({
  getRegisteredFeatures: () => [],
  getAppMetadata: (appId: string) => ({
    id: appId,
    label: appId === "ia" ? "Agêntico" : "Finanças",
    subtitle: appId === "ia" ? "Automação & IA" : "Gestão Financeira",
  }),
  getFeatureBasePath: (f: { slug: string }) => `/${f.slug}`,
  getRegisteredApps: () => [
    {
      id: "ia",
      slug: "ia",
      label: "Agêntico",
      subtitle: "Automação & IA",
      description: "Central de agentes e tarefas autônomas",
      defaultPath: "/ia/tarefas",
      icon: IconRobot,
      aliases: ["agentes"],
      showInLauncher: true,
      features: [],
    },
    {
      id: "financas",
      slug: "financas",
      label: "Finanças",
      subtitle: "Gestão Financeira",
      description: "Contas a pagar, receber e fluxo de caixa",
      defaultPath: "/financas/dashboard",
      icon: IconWallet,
      aliases: ["financeiro"],
      showInLauncher: true,
      features: [],
    },
  ],
}));

describe("StartpageView (/home/inicio)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza no modo Compacto por padrão com caixa 40x40px, ícone 20px, tooltip e bolinha verde sem texto 'Aberta'", async () => {
    render(<StartpageView />);

    const grid = await screen.findByTestId("startpage-apps-grid");
    expect(grid).toHaveAttribute("data-icon-size", "compact");
    expect(grid.className).toContain("grid-cols-3");
    expect(grid.className).toContain("sm:grid-cols-5");
    expect(grid.className).toContain("md:grid-cols-6");

    const aiTile = screen.getByRole("link", { name: /Agêntico/i });
    expect(aiTile).toHaveAttribute("title", "Agêntico — Automação & IA");

    const iconSvg = aiTile.querySelector("svg");
    expect(iconSvg).toHaveAttribute("width", "20");
    expect(iconSvg).toHaveAttribute("height", "20");
    expect(iconSvg?.parentElement?.className).toContain("h-10");
    expect(iconSvg?.parentElement?.className).toContain("w-10");

    // Subtítulo não é exibido como texto visível no modo Compacto
    expect(screen.queryByText("Automação & IA")).toBeNull();
    expect(screen.queryByText("Gestão Financeira")).toBeNull();

    // Indicador discreto de aba aberta: apenas bolinha verde com tooltip/aria-label
    const openDot = screen.getByLabelText("Aba aberta");
    expect(openDot).toHaveAttribute(
      "title",
      "Aba aberta na barra superior — clique para alternar"
    );
    expect(screen.queryByText("Aberta")).toBeNull();
  });

  it("permite alternar para Médio e Grande no Drawer e persiste a escolha em localStorage", async () => {
    renderWithShell(<StartpageView />);

    expect(screen.getByTestId("page-body").querySelector("button[aria-label='Configurar elementos da Home']")).toBeNull();
    fireEvent.click(screen.getByTestId("test-shell-drawer-trigger"));
    expect(await screen.findByRole("dialog", { name: "Configurações da Home" })).toBeInTheDocument();

    const compactRadio = screen.getByRole("radio", { name: "Compacto" });
    const mediumRadio = screen.getByRole("radio", { name: "Médio" });
    const largeRadio = screen.getByRole("radio", { name: "Grande" });

    expect(compactRadio).toHaveAttribute("aria-checked", "true");

    // Troca para Médio
    fireEvent.click(mediumRadio);
    await waitFor(() => {
      expect(mediumRadio).toHaveAttribute("aria-checked", "true");
      expect(window.localStorage.getItem(STORAGE_KEY)).toBe("medium");
    });

    const grid = screen.getByTestId("startpage-apps-grid");
    expect(grid).toHaveAttribute("data-icon-size", "medium");
    expect(grid.className).toContain("md:grid-cols-5");
    expect(screen.getAllByText("Automação & IA").length).toBeGreaterThanOrEqual(1);

    // Troca para Grande
    fireEvent.click(largeRadio);
    await waitFor(() => {
      expect(largeRadio).toHaveAttribute("aria-checked", "true");
      expect(window.localStorage.getItem(STORAGE_KEY)).toBe("large");
    });

    expect(grid).toHaveAttribute("data-icon-size", "large");
    expect(grid.className).toContain("md:grid-cols-4");

    const aiTile = screen.getByRole("link", { name: /Agêntico/i });
    const iconSvg = aiTile.querySelector("svg");
    expect(iconSvg).toHaveAttribute("width", "28");
    expect(iconSvg).toHaveAttribute("height", "28");
    expect(iconSvg?.parentElement?.className).toContain("h-14");
    expect(iconSvg?.parentElement?.className).toContain("w-14");
  });

  it("hidrata preferência do localStorage ao montar e restaura para Compacto em 'Restaurar Padrão'", async () => {
    window.localStorage.setItem(STORAGE_KEY, "large");

    renderWithShell(<StartpageView />);

    const grid = await screen.findByTestId("startpage-apps-grid");
    expect(grid).toHaveAttribute("data-icon-size", "large");
    expect(grid.className).toContain("md:grid-cols-4");

    fireEvent.click(screen.getByTestId("test-shell-drawer-trigger"));
    fireEvent.click(await screen.findByRole("button", { name: /Restaurar Padrão/i }));

    await waitFor(() => {
      expect(grid).toHaveAttribute("data-icon-size", "compact");
      expect(grid.className).toContain("md:grid-cols-6");
      expect(window.localStorage.getItem(STORAGE_KEY)).toBeNull();
    });

    expect(screen.getByRole("radio", { name: "Compacto" })).toHaveAttribute(
      "aria-checked",
      "true"
    );
  });
});
