import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  COLOR_MODE_CHANGE_EVENT,
  COLOR_MODE_STORAGE_KEY,
  applyColorModeToDom,
  readColorModePreference,
  resolveColorMode,
  setColorModePreference,
} from "../colorMode";

describe("colorMode — sincronização de .dark, data-color-mode e colorScheme nativo", () => {
  const originalMatchMedia = window.matchMedia;

  const stubSystemScheme = (prefersDark: boolean) => {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === "(prefers-color-scheme: dark)" ? prefersDark : false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
  };

  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.classList.remove("dark");
    document.documentElement.removeAttribute("data-color-mode");
    document.documentElement.style.colorScheme = "";
    document.head.innerHTML = "";
    stubSystemScheme(false);
  });

  afterEach(() => {
    window.matchMedia = originalMatchMedia;
    vi.restoreAllMocks();
  });

  it("aplica classe .dark, data-color-mode e style.colorScheme='dark' em applyColorModeToDom('dark')", () => {
    const resolved = applyColorModeToDom("dark", "#2563eb");

    expect(resolved).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.getAttribute("data-color-mode")).toBe("dark");
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute("content")).toBe(
      "#182330"
    );
  });

  it("remove classe .dark e aplica style.colorScheme='light' em applyColorModeToDom('light')", () => {
    document.documentElement.classList.add("dark");
    document.documentElement.style.colorScheme = "dark";

    const resolved = applyColorModeToDom("light", "#0f766e");

    expect(resolved).toBe("light");
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.getAttribute("data-color-mode")).toBe("light");
    expect(document.documentElement.style.colorScheme).toBe("light");
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute("content")).toBe(
      "#0f766e"
    );
  });

  it("mantém colorScheme e .dark sincronizados ao alternar entre light, dark e system", () => {
    const eventSpy = vi.fn();
    window.addEventListener(COLOR_MODE_CHANGE_EVENT, eventSpy);

    expect(readColorModePreference()).toBe("system");
    expect(resolveColorMode("system")).toBe("light");

    stubSystemScheme(true);
    expect(setColorModePreference("system", "#334155")).toBe("dark");
    expect(window.localStorage.getItem(COLOR_MODE_STORAGE_KEY)).toBe("system");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.getAttribute("data-color-mode")).toBe("system");
    expect(document.documentElement.style.colorScheme).toBe("dark");

    stubSystemScheme(false);
    expect(applyColorModeToDom("system")).toBe("light");
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.style.colorScheme).toBe("light");

    expect(setColorModePreference("dark")).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.style.colorScheme).toBe("dark");

    expect(setColorModePreference("light")).toBe("light");
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.style.colorScheme).toBe("light");

    expect(eventSpy).toHaveBeenCalledTimes(4);
    window.removeEventListener(COLOR_MODE_CHANGE_EVENT, eventSpy);
  });
});
