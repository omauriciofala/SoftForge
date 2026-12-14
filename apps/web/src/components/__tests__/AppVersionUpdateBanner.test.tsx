import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppVersionUpdateBanner } from "../AppVersionUpdateBanner";

describe("AppVersionUpdateBanner", () => {
  const fetchSpy = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchSpy.mockReset();
    vi.stubGlobal("fetch", fetchSpy);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("não exibe aviso quando /health mantém a mesma versão após focus", async () => {
    fetchSpy.mockResolvedValue(
      new Response(JSON.stringify({ status: "healthy", version: "1.1.47" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    render(<AppVersionUpdateBanner enabled pollIntervalMs={600_000} minCheckGapMs={0} />);

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    });

    window.dispatchEvent(new Event("focus"));

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledTimes(2);
    });
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("exibe aviso ao detectar nova versão e aciona onReload ao clicar em Atualizar agora", async () => {
    const onReload = vi.fn();
    fetchSpy
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "healthy", version: "1.1.47" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "healthy", version: "1.1.48" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    render(
      <AppVersionUpdateBanner
        enabled
        pollIntervalMs={600_000}
        minCheckGapMs={0}
        onReload={onReload}
      />
    );

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    });

    window.dispatchEvent(new Event("focus"));

    await waitFor(() => {
      expect(screen.getByText("Nova versão disponível (v1.1.48)")).toBeTruthy();
    });

    expect(fetchSpy).toHaveBeenLastCalledWith("/health", {
      cache: "no-store",
      credentials: "same-origin",
    });

    fireEvent.click(screen.getByRole("button", { name: "Atualizar agora" }));
    expect(onReload).toHaveBeenCalledTimes(1);
  });

  it("permite dispensar com Depois e volta a avisar quando surgir versão ainda mais nova", async () => {
    fetchSpy
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "healthy", version: "1.1.47" }), { status: 200 })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "healthy", version: "1.1.48" }), { status: 200 })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "healthy", version: "1.1.49" }), { status: 200 })
      );

    render(<AppVersionUpdateBanner enabled pollIntervalMs={600_000} minCheckGapMs={0} />);

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    });

    window.dispatchEvent(new Event("focus"));
    await waitFor(() => {
      expect(screen.getByText("Nova versão disponível (v1.1.48)")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Depois" }));
    expect(screen.queryByRole("status")).toBeNull();

    document.dispatchEvent(new Event("visibilitychange"));
    await waitFor(() => {
      expect(screen.getByText("Nova versão disponível (v1.1.49)")).toBeTruthy();
    });
  });
});
