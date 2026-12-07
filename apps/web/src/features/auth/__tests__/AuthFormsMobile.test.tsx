import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { getIsMobileViewport, useIsMobile } from "@/core/mobile/useIsMobile";
import {
  COLOR_MODE_STORAGE_KEY,
  applyColorModeToDom,
  readColorModePreference,
  setColorModePreference,
} from "@/core/theme/colorMode";
import { AuthForms } from "../AuthForms";

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/login",
    search: "",
    segments: ["login"],
    navigate: vi.fn(),
  }),
  updateDocumentFavicon: vi.fn(),
  updateDocumentTitle: vi.fn(),
}));

vi.mock("../AuthContext", () => ({
  useAuth: () => ({
    login: vi.fn(),
    logout: vi.fn(),
    user: null,
    isAuthenticated: false,
  }),
}));

const ViewportProbe = () => {
  const isMobile = useIsMobile();
  return <span data-testid="mobile-flag">{isMobile ? "mobile" : "desktop"}</span>;
};

describe("74S-AN4 — Fundação PWA, colorMode unificado, useIsMobile e Login Mobile App-First", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.classList.remove("dark");
    document.head.innerHTML = "";
    Object.defineProperty(window, "innerWidth", { value: 390, writable: true, configurable: true });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            trade_name: "Rede Pronta",
            legal_name: "Rede Pronta LTDA",
            primary_color: "#2563eb",
            border_radius: "8px",
            login_headline: "Headline",
            login_subtitle: "Subtitulo",
            allow_public_register: false,
            show_docs_link: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
    );
  });

  it("centraliza colorMode (light/dark/system) sincronizando .dark e meta theme-color", () => {
    expect(readColorModePreference()).toBe("system");

    setColorModePreference("dark", "#2563eb");
    expect(window.localStorage.getItem(COLOR_MODE_STORAGE_KEY)).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute("content")).toBe(
      "#182330"
    );

    applyColorModeToDom("light", "#2563eb");
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.style.colorScheme).toBe("light");
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute("content")).toBe(
      "#2563eb"
    );
  });

  it("declara color-scheme nativo e scrollbar fina adaptativa nos tokens de tema em index.css (@layer base)", async () => {
    const fsSpecifier = "node:fs";
    const pathSpecifier = "node:path";
    const { existsSync, readFileSync } = (await import(
      /* @vite-ignore */ fsSpecifier
    )) as typeof import("node:fs");
    const { resolve } = (await import(
      /* @vite-ignore */ pathSpecifier
    )) as typeof import("node:path");
    const directPath = resolve(process.cwd(), "src/index.css");
    const cssPath = existsSync(directPath)
      ? directPath
      : resolve(process.cwd(), "apps/web/src/index.css");
    const css = readFileSync(cssPath, "utf-8");
    expect(css).toContain("color-scheme: light;");
    expect(css).toContain("color-scheme: dark;");
    expect(css).toContain("--scrollbar-thumb:");
    expect(css).toContain("--scrollbar-thumb-hover:");
    expect(css).toContain("*::-webkit-scrollbar");
    expect(css).toContain("*::-webkit-scrollbar-thumb");
    expect(css).toContain("*::-webkit-scrollbar-button");
    expect(css).toContain("@supports not selector(::-webkit-scrollbar)");
    expect(css).toContain("scrollbar-color: var(--scrollbar-thumb) transparent;");
  });

  it("detecta viewport < 768px reativamente via useIsMobile sem afetar desktop", () => {
    expect(getIsMobileViewport()).toBe(true);
    render(<ViewportProbe />);
    expect(screen.getByTestId("mobile-flag")).toHaveTextContent("mobile");

    act(() => {
      Object.defineProperty(window, "innerWidth", { value: 1280, writable: true, configurable: true });
      window.dispatchEvent(new Event("resize"));
    });
    expect(getIsMobileViewport()).toBe(false);
    expect(screen.getByTestId("mobile-flag")).toHaveTextContent("desktop");
  });

  it("renderiza AuthForms App-First com cabeçalho do tenant, toggle Claro/Escuro, inputs 16px (text-base) e botão >= 44px", async () => {
    const user = userEvent.setup();
    render(<AuthForms />);

    const header = await screen.findByTestId("auth-mobile-header");
    expect(header).toHaveTextContent("Rede Pronta");

    const themeBtn = screen.getByRole("button", { name: "Alternar para modo escuro" });
    await user.click(themeBtn);
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(screen.getByRole("button", { name: "Alternar para modo claro" })).toBeInTheDocument();

    const emailInput = screen.getByPlaceholderText("dev@softforge.com");
    expect(emailInput).toHaveAttribute("inputmode", "email");
    expect(emailInput.className).toContain("text-base");
    expect(emailInput.className).toContain("md:text-sm");

    const submitBtn = screen.getByRole("button", { name: "Entrar na Plataforma" });
    expect(submitBtn.className).toContain("min-h-[44px]");
  });
});
