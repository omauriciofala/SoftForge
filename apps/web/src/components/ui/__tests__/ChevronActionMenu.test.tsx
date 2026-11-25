import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IconArrowBackUp, IconDownload, IconFolders } from "@tabler/icons-react";
import { ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { ChevronActionMenu } from "@/components/ui/chevron-action-menu";

describe("<ChevronActionMenu /> — Menu Contextual de Seta em Portal", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renderiza em Portal fixed fora da árvore local com role=menu, hover e surface=media", () => {
    const onReply = vi.fn();
    const { container } = render(
      <div data-testid="wrapper-card" className="group relative">
        <ChevronActionMenu
          surface="media"
          title="Opções da mídia"
          triggerTestId="chevron-trigger"
        >
          <ActionMenuItem
            icon={<IconArrowBackUp size={14} />}
            label="Responder"
            onClick={onReply}
          />
          <ActionMenuSeparator />
          <ActionMenuItem
            icon={<IconDownload size={14} />}
            label="Baixar"
            onClick={() => undefined}
          />
        </ChevronActionMenu>
      </div>
    );

    const trigger = screen.getByTestId("chevron-trigger");
    expect(trigger).toHaveAttribute("data-surface", "media");
    expect(trigger.className).toContain("bg-black/55");
    expect(trigger.parentElement?.className).toContain("group-hover:opacity-100");
    expect(trigger.parentElement?.className).toContain("[@media(hover:none)]:opacity-100");

    fireEvent.click(trigger);

    const menu = screen.getByRole("menu");
    expect(menu.className).toContain("fixed");
    expect(container.contains(menu)).toBe(false);
    expect(document.body.contains(menu)).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Responder" }));
    expect(onReply).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("aplica auto-flip vertical para cima perto da borda inferior e fecha com Esc ou clique externo", () => {
    Object.defineProperty(window, "innerHeight", { value: 800, configurable: true });
    Object.defineProperty(window, "innerWidth", { value: 1200, configurable: true });

    render(
      <div className="group relative">
        <ChevronActionMenu title="Opções" triggerTestId="chevron-flip-trigger">
          <ActionMenuItem
            icon={<IconFolders size={14} />}
            label="Arquivos"
            onClick={() => undefined}
          />
        </ChevronActionMenu>
      </div>
    );

    const trigger = screen.getByTestId("chevron-flip-trigger");
    vi.spyOn(trigger, "getBoundingClientRect").mockReturnValue({
      top: 760,
      bottom: 780,
      left: 1120,
      right: 1140,
      width: 20,
      height: 20,
      x: 1120,
      y: 760,
      toJSON: () => ({}),
    });

    fireEvent.click(trigger);
    const menu = screen.getByRole("menu");
    const topPx = Number.parseFloat(menu.style.top || "800");
    expect(topPx).toBeLessThan(760);

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();

    fireEvent.click(trigger);
    expect(screen.getByRole("menu")).toBeInTheDocument();

    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("menu")).toBeNull();
  });
});
