import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { mockGetDocument, mockGlobalWorkerOptions } = vi.hoisted(() => ({
  mockGetDocument: vi.fn(),
  mockGlobalWorkerOptions: { workerSrc: "" },
}));

vi.mock("pdfjs-dist", () => ({
  GlobalWorkerOptions: mockGlobalWorkerOptions,
  getDocument: mockGetDocument,
}));

vi.mock("pdfjs-dist/build/pdf.worker.min.mjs?url", () => ({
  default: "/assets/pdf.worker.mock.mjs",
}));

import { ChatPdfViewerModal } from "@/components/ui/chat-pdf-viewer-modal";

type ResizeCallback = (entries: Array<{ contentRect: { width: number } }>) => void;

describe("JK5-FMQ — <ChatPdfViewerModal /> contínuo com pdfjs-dist", () => {
  let resizeCallback: ResizeCallback | null = null;
  let observedWidth = 832;
  let mockDestroy: ReturnType<typeof vi.fn>;
  let mockRender: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    mockGetDocument.mockReset();
    mockGlobalWorkerOptions.workerSrc = "";
    resizeCallback = null;
    observedWidth = 832;
    mockDestroy = vi.fn().mockResolvedValue(undefined);
    mockRender = vi.fn().mockReturnValue({
      promise: Promise.resolve(),
      cancel: vi.fn(),
    });

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        arrayBuffer: async () => new TextEncoder().encode("%PDF-1.7\n").buffer,
      })
    );

    vi.stubGlobal(
      "ResizeObserver",
      class {
        private cb: ResizeCallback;
        constructor(cb: ResizeCallback) {
          this.cb = cb;
          resizeCallback = cb;
        }
        observe() {
          this.cb([{ contentRect: { width: observedWidth } }]);
        }
        disconnect() {}
        unobserve() {}
      }
    );

    vi.stubGlobal(
      "IntersectionObserver",
      class {
        private cb: IntersectionObserverCallback;
        constructor(cb: IntersectionObserverCallback) {
          this.cb = cb;
        }
        observe(target: Element) {
          this.cb(
            [{ isIntersecting: true, target } as IntersectionObserverEntry],
            this as unknown as IntersectionObserver
          );
        }
        disconnect() {}
        unobserve() {}
      }
    );

    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);

    mockGetDocument.mockImplementation(() => ({
      promise: Promise.resolve({
        numPages: 3,
        destroy: mockDestroy,
        getPage: vi.fn(async (pageNumber: number) => ({
          pageNumber,
          getViewport: ({ scale }: { scale: number }) => ({
            width: 600 * scale,
            height: 800 * scale,
          }),
          render: mockRender,
        })),
      }),
      destroy: vi.fn(),
    }));
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renderiza todas as páginas em sequência contínua proporcional à largura e sem iframe", async () => {
    render(
      <ChatPdfViewerModal
        open
        onClose={vi.fn()}
        url="/api/v1/storage/files/doc-1/download"
        fileName="proposta.pdf"
        pageCount={3}
        fileSizeBytes={204800}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId("chat-pdf-viewer-pages")).toBeInTheDocument();
    });

    expect(screen.queryByTestId("chat-pdf-viewer-iframe")).toBeNull();
    expect(screen.getByTestId("chat-pdf-page-1")).toHaveStyle({ width: "800px", height: "1067px" });
    expect(screen.getByTestId("chat-pdf-page-2")).toHaveStyle({ width: "800px", height: "1067px" });
    expect(screen.getByTestId("chat-pdf-page-3")).toHaveStyle({ width: "800px", height: "1067px" });
    expect(screen.getByTestId("chat-pdf-page-1").querySelector("canvas")).toBeTruthy();
    expect(screen.getByTestId("chat-pdf-page-3").querySelector("canvas")).toBeTruthy();
    expect(screen.getByTestId("chat-pdf-page-indicator")).toHaveTextContent("Página 1 de 3");
    expect(mockGlobalWorkerOptions.workerSrc).toBe("/assets/pdf.worker.mock.mjs");

    // Recalcula proporcionalmente quando ResizeObserver dispara mudança de largura (ex.: Tela Cheia)
    observedWidth = 1232;
    act(() => {
      resizeCallback?.([{ contentRect: { width: 1232 } }]);
    });

    await waitFor(() => {
      expect(screen.getByTestId("chat-pdf-page-1")).toHaveStyle({
        width: "1200px",
        height: "1600px",
      });
    });

    // Controles de Zoom (+ / Ajustar à largura / -)
    fireEvent.click(screen.getByRole("button", { name: "Aumentar zoom" }));
    expect(screen.getByRole("button", { name: "Ajustar à largura" })).toHaveTextContent("125%");
    expect(screen.getByTestId("chat-pdf-page-1")).toHaveStyle({ width: "1500px" });

    fireEvent.click(screen.getByRole("button", { name: "Ajustar à largura" }));
    expect(screen.getByRole("button", { name: "Ajustar à largura" })).toHaveTextContent("100%");
    expect(screen.getByTestId("chat-pdf-page-1")).toHaveStyle({ width: "1200px" });

    fireEvent.click(screen.getByRole("button", { name: "Diminuir zoom" }));
    expect(screen.getByRole("button", { name: "Ajustar à largura" })).toHaveTextContent("75%");
    expect(screen.getByTestId("chat-pdf-page-1")).toHaveStyle({ width: "900px" });
  });

  it("exibe ações Abrir, Baixar e Encaminhar no cabeçalho e libera recursos com destroy() ao fechar", async () => {
    const onClose = vi.fn();
    const onDownload = vi.fn();
    const onForward = vi.fn();
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn(() => "blob:pdf-tab"),
      revokeObjectURL: vi.fn(),
    });

    const { rerender } = render(
      <ChatPdfViewerModal
        open
        onClose={onClose}
        url="https://cdn.softforge.test/contrato.pdf"
        fileName="contrato.pdf"
        onDownload={onDownload}
        onForward={onForward}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId("chat-pdf-viewer-pages")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Abrir$/ }));
    expect(openSpy).toHaveBeenCalledWith("blob:pdf-tab", "_blank", "noopener,noreferrer");

    fireEvent.click(screen.getByRole("button", { name: /^Baixar$/ }));
    expect(onDownload).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /^Encaminhar$/ }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onForward).toHaveBeenCalledTimes(1);

    rerender(
      <ChatPdfViewerModal
        open={false}
        onClose={onClose}
        url="https://cdn.softforge.test/contrato.pdf"
        fileName="contrato.pdf"
      />
    );

    await waitFor(() => {
      expect(mockDestroy).toHaveBeenCalled();
    });
  });

  it("exibe fallback de erro com role='alert' e botão Abrir quando PDF falha ou está protegido", async () => {
    mockGetDocument.mockImplementation(() => ({
      promise: Promise.reject(new Error("Password required to open PDF")),
      destroy: vi.fn(),
    }));

    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    render(
      <ChatPdfViewerModal
        open
        onClose={vi.fn()}
        url="https://cdn.softforge.test/protegido.pdf"
        fileName="protegido.pdf"
      />
    );

    const errorBox = await screen.findByTestId("chat-pdf-viewer-error");
    expect(errorBox).toHaveAttribute("role", "alert");
    expect(errorBox).toHaveTextContent("Password required to open PDF");

    const abrirButtons = screen.getAllByRole("button", { name: /^Abrir$/ });
    expect(abrirButtons.length).toBeGreaterThanOrEqual(1);
    fireEvent.click(abrirButtons[abrirButtons.length - 1]);
    expect(openSpy).toHaveBeenCalled();
  });
});
