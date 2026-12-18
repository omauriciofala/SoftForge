// @vitest-environment jsdom
import React, { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { IconDownload } from "@tabler/icons-react";
import { ActionMenuItem } from "@/components/ui/action-menu";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  PageFullscreenMenu,
  PageFullscreenProvider,
  usePageFullscreen,
} from "@/components/ui/page-fullscreen-menu";

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/design/wireframe",
    search: "",
    segments: ["design", "wireframe"],
    navigate: vi.fn(),
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useOptionalWorkspaces: () => ({
    activeWorkspace: {
      id: "ws-1",
      name: "Rede Pronta",
      slug: "rede-pronta",
      owner_id: "u-1",
      role: "owner" as const,
      created_at: "2026-11-20T00:00:00Z",
    },
  }),
}));

const SimulatedZone4Shell: React.FC<{
  extraActionSpy?: () => void;
  showOpenDialog?: boolean;
  enableFullscreen?: boolean;
}> = ({ extraActionSpy, showOpenDialog = false, enableFullscreen = true }) => {
  const { isFullscreen } = usePageFullscreen();
  const [counter, setCounter] = useState(0);

  return (
    <main
      data-testid="zone4-main"
      data-fullscreen={isFullscreen ? "true" : undefined}
      className={
        isFullscreen
          ? "fixed inset-0 m-0 z-[45] h-screen w-screen overflow-y-auto"
          : "relative flex-1"
      }
    >
      <div data-testid="zone4-inner" className="w-full max-w-none">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-3">
              <CardTitle>Wireframe & Cotas do Esqueleto</CardTitle>
              <PageFullscreenMenu
                enableFullscreen={enableFullscreen}
                menuItems={
                  extraActionSpy ? (
                    <ActionMenuItem
                      icon={<IconDownload size={14} />}
                      label="Exportar CSV"
                      onClick={extraActionSpy}
                    />
                  ) : undefined
                }
              />
            </div>
          </CardHeader>
          <CardContent>
            <button type="button" onClick={() => setCounter((c) => c + 1)}>
              Contador Vivo: {counter}
            </button>

            {showOpenDialog && (
              <div role="dialog" aria-modal="true">
                Modal Superior Aberto
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </main>
  );
};

describe("Tarefas #190 & BKF-EA4 — Modo Tela Cheia e Menu Kebab interno à página (<PageFullscreenMenu />)", () => {
  beforeEach(() => {
    document.body.style.overflow = "";
    vi.restoreAllMocks();
  });

  it("vem desabilitado por padrão (retorna null sem enableFullscreen e sem menuItems)", () => {
    const { container } = render(
      <PageFullscreenProvider>
        <PageFullscreenMenu />
      </PageFullscreenProvider>
    );

    expect(container.firstChild).toBeNull();
    expect(screen.queryByRole("button", { name: "Opções da página" })).toBeNull();
  });

  it("exibe o pacote padrão (Tela Cheia, Copiar link, Abrir em nova aba) + pageMenuItems e preserva estado React ao maximizar/restaurar", () => {
    const extraSpy = vi.fn();
    render(
      <PageFullscreenProvider>
        <SimulatedZone4Shell extraActionSpy={extraSpy} />
      </PageFullscreenProvider>
    );

    const counterBtn = screen.getByRole("button", { name: /Contador Vivo: 0/i });
    fireEvent.click(counterBtn);
    expect(
      screen.getByRole("button", { name: /Contador Vivo: 1/i })
    ).toBeInTheDocument();

    const mainEl = screen.getByTestId("zone4-main");
    const innerEl = screen.getByTestId("zone4-inner");
    expect(mainEl).not.toHaveAttribute("data-fullscreen");
    expect(innerEl).toHaveClass("w-full", "max-w-none");
    expect(screen.queryByTestId("page-fullscreen-restore-btn")).toBeNull();

    // Abre o Menu Kebab no canto superior direito (28x28px / h-7 w-7)
    const kebabBtn = screen.getByRole("button", { name: "Opções da página" });
    expect(kebabBtn.className).toContain("h-7");
    expect(kebabBtn.className).toContain("w-7");
    expect(kebabBtn.className).not.toContain("h-8");
    fireEvent.click(kebabBtn);

    expect(screen.getByRole("button", { name: "Tela Cheia" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copiar link" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Abrir em nova aba" })
    ).toBeInTheDocument();

    const exportBtn = screen.getByRole("button", { name: "Exportar CSV" });
    fireEvent.click(exportBtn);
    expect(extraSpy).toHaveBeenCalledTimes(1);

    // Aciona Tela Cheia
    fireEvent.click(kebabBtn);
    fireEvent.click(screen.getByRole("button", { name: "Tela Cheia" }));

    expect(mainEl).toHaveAttribute("data-fullscreen", "true");
    expect(innerEl).toHaveClass("w-full", "max-w-none");
    expect(document.body.style.overflow).toBe("hidden");
    expect(
      screen.getByRole("button", { name: /Contador Vivo: 1/i })
    ).toBeInTheDocument();

    // Exibe botão rápido de Restaurar ao lado do Kebab enquanto maximizado (28x28px / h-7 w-7)
    const restoreBtn = screen.getByTestId("page-fullscreen-restore-btn");
    expect(restoreBtn).toBeInTheDocument();
    expect(restoreBtn.className).toContain("h-7");
    expect(restoreBtn.className).toContain("w-7");
    expect(restoreBtn.className).not.toContain("h-8");

    // Sai em 1 clique pelo botão rápido Restaurar
    fireEvent.click(restoreBtn);
    expect(mainEl).not.toHaveAttribute("data-fullscreen");
    expect(innerEl).toHaveClass("w-full", "max-w-none");
    expect(document.body.style.overflow).toBe("");
    expect(
      screen.getByRole("button", { name: /Contador Vivo: 1/i })
    ).toBeInTheDocument();
  });

  it("sai do modo Tela Cheia com a tecla Escape apenas quando não há Modal/Overlay superior aberto", () => {
    const { rerender } = render(
      <PageFullscreenProvider>
        <SimulatedZone4Shell showOpenDialog={true} />
      </PageFullscreenProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Opções da página" }));
    fireEvent.click(screen.getByRole("button", { name: "Tela Cheia" }));

    const mainEl = screen.getByTestId("zone4-main");
    expect(mainEl).toHaveAttribute("data-fullscreen", "true");

    // Com modal superior aberto, Escape não deve derrubar a Tela Cheia da página
    fireEvent.keyDown(window, { key: "Escape" });
    expect(mainEl).toHaveAttribute("data-fullscreen", "true");

    // Após fechar o modal superior, Escape restaura a página normalmente
    rerender(
      <PageFullscreenProvider>
        <SimulatedZone4Shell showOpenDialog={false} />
      </PageFullscreenProvider>
    );
    fireEvent.keyDown(window, { key: "Escape" });
    expect(mainEl).not.toHaveAttribute("data-fullscreen");
  });

  it("executa Copiar link (com aviso visual) e Abrir em nova aba", async () => {
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, {
      clipboard: { writeText: writeTextMock },
    });
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    render(
      <PageFullscreenProvider>
        <SimulatedZone4Shell />
      </PageFullscreenProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Opções da página" }));
    fireEvent.click(screen.getByRole("button", { name: "Copiar link" }));

    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(window.location.href);
      expect(screen.getByText("Link copiado")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Opções da página" }));
    fireEvent.click(screen.getByRole("button", { name: "Abrir em nova aba" }));

    expect(openSpy).toHaveBeenCalledWith(
      window.location.href,
      "_blank",
      "noopener,noreferrer"
    );
  });
});
