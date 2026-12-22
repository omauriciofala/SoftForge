import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

let shouldThrowDrawer = false;

vi.mock("../slice-settings-drawer", () => ({
  SliceSettingsDrawer: ({ open, sliceId }: { open?: boolean; sliceId: string }) => {
    if (!open) return null;
    if (shouldThrowDrawer) {
      throw new Error("Falha simulada no drawer");
    }
    return <div data-testid="mock-slice-drawer">Drawer OK ({sliceId})</div>;
  },
}));

import {
  ShellDrawerHost,
  ShellDrawerProvider,
  useOptionalShellDrawerTrigger,
} from "../shell-drawer-context";

const TestTrigger: React.FC = () => {
  const trigger = useOptionalShellDrawerTrigger();
  if (!trigger?.showDrawerButton) return null;
  return (
    <button
      type="button"
      data-testid="hamburger-trigger"
      data-open={trigger.isDrawerOpen ? "true" : "false"}
      aria-label={trigger.ariaLabel}
      onClick={trigger.onToggleDrawer}
    >
      Menu
    </button>
  );
};

function renderHarness() {
  return render(
    <ShellDrawerProvider
      workspaceRole="owner"
      pathname="/fin/lancamentos"
      defaultSliceId="financas_entries"
      defaultSliceLabel="Lançamentos"
      defaultSliceSlug="fin/lancamentos"
    >
      <TestTrigger />
      <main data-testid="active-page">Conteúdo de Lançamentos intacto</main>
      <ShellDrawerHost />
    </ShellDrawerProvider>
  );
}

describe("ShellDrawerHost ErrorBoundary", () => {
  let consoleErrorSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    shouldThrowDrawer = false;
    consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(() => {
    consoleErrorSpy.mockRestore();
  });

  it("isola falhas ao abrir o drawer e preserva a tela principal intacta", async () => {
    shouldThrowDrawer = true;
    renderHarness();

    fireEvent.click(screen.getByTestId("hamburger-trigger"));

    const dialog = await screen.findByRole("dialog", {
      name: /Falha ao carregar painel de Lançamentos/i,
    });
    expect(dialog).toBeInTheDocument();
    expect(screen.getByText("Falha ao carregar painel")).toBeInTheDocument();
    expect(screen.getByText("Falha simulada no drawer")).toBeInTheDocument();
    expect(screen.getByTestId("active-page")).toBeInTheDocument();
  });

  it("permite tentar novamente após erro e renderiza o drawer normalmente", async () => {
    shouldThrowDrawer = true;
    renderHarness();

    fireEvent.click(screen.getByTestId("hamburger-trigger"));
    await screen.findByText("Falha ao carregar painel");

    shouldThrowDrawer = false;
    fireEvent.click(screen.getByRole("button", { name: /Tentar novamente/i }));

    await waitFor(() => {
      expect(screen.getByTestId("mock-slice-drawer")).toHaveTextContent(
        "Drawer OK (financas_entries)"
      );
    });
    expect(screen.queryByText("Falha ao carregar painel")).toBeNull();
    expect(screen.getByTestId("active-page")).toBeInTheDocument();
  });

  it("fecha o fallback mantendo a tela principal intacta e isDrawerOpen=false", async () => {
    shouldThrowDrawer = true;
    renderHarness();

    const trigger = screen.getByTestId("hamburger-trigger");
    fireEvent.click(trigger);
    await screen.findByText("Falha ao carregar painel");

    fireEvent.click(screen.getByRole("button", { name: /^Fechar$/i }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(trigger).toHaveAttribute("data-open", "false");
    expect(screen.getByTestId("active-page")).toBeInTheDocument();
  });
});
