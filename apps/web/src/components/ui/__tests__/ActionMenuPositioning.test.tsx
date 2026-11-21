import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { IconBook, IconLogout, IconUserEdit } from "@tabler/icons-react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";

let mockedMenuWidth = 180;
let mockedMenuHeight = 140;

const originalOffsetWidth = Object.getOwnPropertyDescriptor(
  HTMLElement.prototype,
  "offsetWidth"
);
const originalOffsetHeight = Object.getOwnPropertyDescriptor(
  HTMLElement.prototype,
  "offsetHeight"
);
const originalInnerWidth = window.innerWidth;
const originalInnerHeight = window.innerHeight;

function setViewport(width: number, height: number) {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: width,
  });
  Object.defineProperty(window, "innerHeight", {
    configurable: true,
    writable: true,
    value: height,
  });
}

function mockTriggerRect(button: HTMLElement, rect: Partial<DOMRect>) {
  const fullRect: DOMRect = {
    x: rect.left ?? 0,
    y: rect.top ?? 0,
    left: rect.left ?? 0,
    top: rect.top ?? 0,
    width: rect.width ?? 28,
    height: rect.height ?? 28,
    right: rect.right ?? (rect.left ?? 0) + (rect.width ?? 28),
    bottom: rect.bottom ?? (rect.top ?? 0) + (rect.height ?? 28),
    toJSON: () => ({}),
  };
  button.getBoundingClientRect = () => fullRect;
}

describe("ActionMenu positioning & 4-side viewport clamping", () => {
  beforeEach(() => {
    mockedMenuWidth = 180;
    mockedMenuHeight = 140;
    setViewport(1024, 768);

    Object.defineProperty(HTMLElement.prototype, "offsetWidth", {
      configurable: true,
      get() {
        return this.getAttribute?.("data-testid") === "action-menu-content"
          ? mockedMenuWidth
          : 0;
      },
    });
    Object.defineProperty(HTMLElement.prototype, "offsetHeight", {
      configurable: true,
      get() {
        return this.getAttribute?.("data-testid") === "action-menu-content"
          ? mockedMenuHeight
          : 0;
      },
    });
  });

  afterEach(() => {
    cleanup();
    if (originalOffsetWidth) {
      Object.defineProperty(HTMLElement.prototype, "offsetWidth", originalOffsetWidth);
    }
    if (originalOffsetHeight) {
      Object.defineProperty(HTMLElement.prototype, "offsetHeight", originalOffsetHeight);
    }
    setViewport(originalInnerWidth, originalInnerHeight);
  });

  it("ancora align='trigger-center' no centro horizontal do kebab abrindo para a direita", () => {
    render(
      <ActionMenu side="top" align="trigger-center" title="Menu da conta do usuário">
        <ActionMenuItem icon={<IconUserEdit size={14} />} label="Meu Perfil" />
        <ActionMenuItem icon={<IconBook size={14} />} label="Documentação" />
        <ActionMenuItem icon={<IconLogout size={14} />} label="Encerrar Sessão" variant="danger" />
      </ActionMenu>
    );

    const trigger = screen.getByRole("button", { name: "Menu da conta do usuário" });
    mockTriggerRect(trigger, {
      left: 202,
      right: 230,
      width: 28,
      top: 710,
      bottom: 738,
      height: 28,
    });

    fireEvent.click(trigger);

    const menu = screen.getByTestId("action-menu-content");
    // centro = 202 + 28 / 2 = 216px; top = 710 - 140 - 4 = 566px
    expect(menu.style.left).toBe("216px");
    expect(menu.style.top).toBe("566px");
  });

  it("aplica clamp na borda esquerda (8px) quando align='right' próximo à margem esquerda", () => {
    mockedMenuWidth = 220;

    render(
      <ActionMenu side="top" align="right" title="Menu lateral">
        <ActionMenuItem icon={<IconUserEdit size={14} />} label="Meu Perfil" />
      </ActionMenu>
    );

    const trigger = screen.getByRole("button", { name: "Menu lateral" });
    mockTriggerRect(trigger, {
      left: 30,
      right: 58,
      width: 28,
      top: 700,
      bottom: 728,
      height: 28,
    });

    fireEvent.click(trigger);

    const menu = screen.getByTestId("action-menu-content");
    // Sem clamp seria 58 - 220 = -162px; deve travar em 8px
    expect(menu.style.left).toBe("8px");
  });

  it("aplica clamp na borda direita (vw - width - 8) quando próximo à margem direita", () => {
    setViewport(1024, 768);
    mockedMenuWidth = 240;

    render(
      <ActionMenu side="bottom" align="trigger-center" title="Menu borda direita">
        <ActionMenuItem icon={<IconUserEdit size={14} />} label="Exportar relatório completo" />
      </ActionMenu>
    );

    const trigger = screen.getByRole("button", { name: "Menu borda direita" });
    mockTriggerRect(trigger, {
      left: 960,
      right: 988,
      width: 28,
      top: 120,
      bottom: 148,
      height: 28,
    });

    fireEvent.click(trigger);

    const menu = screen.getByTestId("action-menu-content");
    // 1024 - 240 - 8 = 776px
    expect(menu.style.left).toBe("776px");
    expect(menu.style.top).toBe("152px");
  });

  it("aplica clamp nas bordas superior e inferior em viewports curtos", () => {
    setViewport(1024, 200);
    mockedMenuHeight = 140;

    render(
      <ActionMenu side="top" align="trigger-center" title="Menu curto">
        <ActionMenuItem icon={<IconUserEdit size={14} />} label="Meu Perfil" />
      </ActionMenu>
    );

    const trigger = screen.getByRole("button", { name: "Menu curto" });
    mockTriggerRect(trigger, {
      left: 40,
      right: 68,
      width: 28,
      top: 90,
      bottom: 118,
      height: 28,
    });

    fireEvent.click(trigger);

    const menu = screen.getByTestId("action-menu-content");
    // idealTop = 90 - 140 - 4 = -54px -> clamped = 8px
    expect(menu.style.top).toBe("8px");
  });

  it("renderiza botão gatilho 28x28px (h-7 w-7) com shrink-0 no botão e no wrapper", () => {
    render(
      <ActionMenu title="Menu compacto">
        <ActionMenuItem icon={<IconUserEdit size={14} />} label="Meu Perfil" />
      </ActionMenu>
    );

    const trigger = screen.getByRole("button", { name: "Menu compacto" });
    expect(trigger.className).toContain("h-7");
    expect(trigger.className).toContain("w-7");
    expect(trigger.className).toContain("shrink-0");
    expect(trigger.className).not.toContain("h-8");
    expect(trigger.className).not.toContain("w-8");
    expect(trigger.parentElement?.className).toContain("shrink-0");
  });
});
