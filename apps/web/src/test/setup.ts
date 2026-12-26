import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// Habilita o modo de renderização ativo (act) do React em testes. Sem esta flag,
// @testing-library/react lança "act(...) is not supported in production builds".
(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;
configure({ asyncUtilTimeout: 5000 });

// jsdom não implementa canvas; alguns módulos transitivos (ex.: @xterm/xterm via
// registry.tsx/import.meta.glob) chamam getContext no carregamento. Stub seguro.
if (typeof HTMLCanvasElement !== "undefined") {
  // jsdom não implementa canvas; alguns módulos transitivos (ex.: @xterm/xterm via
  // registry.tsx/import.meta.glob) chamam getContext no carregamento. Stub seguro.
  const NOOP = () => undefined;
  const ctx2d = {
    canvas: null,
    fillRect: NOOP,
    clearRect: NOOP,
    strokeRect: NOOP,
    fillText: NOOP,
    strokeText: NOOP,
    measureText: () => ({ width: 0 }),
    beginPath: NOOP,
    closePath: NOOP,
    moveTo: NOOP,
    lineTo: NOOP,
    arc: NOOP,
    arcTo: NOOP,
    bezierCurveTo: NOOP,
    quadraticCurveTo: NOOP,
    rect: NOOP,
    fill: NOOP,
    stroke: NOOP,
    drawImage: NOOP,
    save: NOOP,
    restore: NOOP,
    translate: NOOP,
    scale: NOOP,
    rotate: NOOP,
    createLinearGradient: () => ({ addColorStop: NOOP }),
    createRadialGradient: () => ({ addColorStop: NOOP }),
    createPattern: () => null,
    setTransform: NOOP,
    getImageData: () => ({ data: [], width: 0, height: 0 }),
    putImageData: NOOP,
    clip: NOOP,
    reset: NOOP,
  } as unknown as CanvasRenderingContext2D;

  HTMLCanvasElement.prototype.getContext = (() => {
    // Contexto "2d" (xterm/webgl tocam apenas no load); qualquer outro retorna null.
    return ctx2d;
  }) as unknown as typeof HTMLCanvasElement.prototype.getContext;
}

if (
  typeof globalThis.localStorage === "undefined" ||
  typeof globalThis.localStorage.getItem !== "function"
) {
  const store = new Map<string, string>();
  const storageMock: Storage = {
    get length() {
      return store.size;
    },
    clear() {
      store.clear();
    },
    getItem(key: string) {
      return store.has(key) ? store.get(key)! : null;
    },
    key(index: number) {
      return Array.from(store.keys())[index] ?? null;
    },
    removeItem(key: string) {
      store.delete(key);
    },
    setItem(key: string, value: string) {
      store.set(key, String(value));
    },
  };
  Object.defineProperty(globalThis, "localStorage", {
    value: storageMock,
    configurable: true,
    writable: true,
  });
  if (typeof window !== "undefined") {
    Object.defineProperty(window, "localStorage", {
      value: storageMock,
      configurable: true,
      writable: true,
    });
  }
}

// happy-dom não implementa confirm/print, e vi.spyOn (Vitest 4) exige uma função existente.
if (typeof window !== "undefined") {
  window.confirm ??= () => false;
  window.print ??= () => undefined;
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});
