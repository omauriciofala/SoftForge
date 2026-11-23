import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { I18nProvider } from "@/core/i18n";
import { RouterProvider } from "@/core/router";
import { AuthProvider } from "@/features/auth/AuthContext";
import {
  getRegisteredApps,
  getRegisteredFeatures,
  resolveFeatureBySlug,
} from "@/features/registry";
import { WorkspaceProvider } from "@/features/workspaces/WorkspaceContext";

describe("registry.tsx — Code-Splitting (React.lazy) & Metadados Síncronos (meta.ts)", () => {
  it("preserva subNav, slugs curtos e aliases sincronamente para fatias Core sem executar Views", () => {
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);

    const audit = resolveFeatureBySlug("audit", features);
    expect(audit).toBeDefined();
    expect(audit?.subNav?.length).toBeGreaterThanOrEqual(1);
    expect(audit?.subNav?.[0]?.items.map((i) => i.id)).toContain("observador");
    expect(audit?.aliases).toContain("auditoria");

    const members = resolveFeatureBySlug("usuarios", features, "pessoas");
    expect(members).toBeDefined();
    expect(members?.subNav?.length).toBe(2);

    const design = resolveFeatureBySlug("design", features);
    expect(design).toBeDefined();
    expect(design?.subNav?.length).toBe(4);

    const profile = resolveFeatureBySlug("perfil", features);
    expect(profile).toBeDefined();
    expect(profile?.appId).toBe("conta");
    expect(profile?.subNav).toBeUndefined();

    const contaApp = apps.find((a) => a.id === "conta");
    expect(contaApp).toBeDefined();
    expect(contaApp?.showInLauncher).toBe(false);
    expect(contaApp?.features.map((f) => f.slug)).toEqual([
      "perfil",
      "feed",
      "endereco",
      "seguranca",
      "pagamentos",
    ]);

    expect(apps.length).toBeGreaterThanOrEqual(3);
  });

  it("mantém identidade referencial estável de Component (React.lazy) entre chamadas repetidas", () => {
    const firstCall = getRegisteredFeatures();
    const secondCall = getRegisteredFeatures();

    expect(firstCall.length).toBe(secondCall.length);
    for (let i = 0; i < firstCall.length; i++) {
      expect(firstCall[i].id).toBe(secondCall[i].id);
      expect(firstCall[i].Component).toBe(secondCall[i].Component);
    }
  });

  it("carrega e renderiza sob demanda uma View lazy Core dentro de React.Suspense", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as any);

    const features = getRegisteredFeatures();
    const apikeysFeature = resolveFeatureBySlug("chaves", features);
    expect(apikeysFeature).toBeDefined();
    const LazyApiKeysView = apikeysFeature!.Component;

    render(
      <I18nProvider>
        <RouterProvider>
          <AuthProvider>
            <WorkspaceProvider>
              <React.Suspense fallback={<div data-testid="suspense-loading">Carregando...</div>}>
                <LazyApiKeysView />
              </React.Suspense>
            </WorkspaceProvider>
          </AuthProvider>
        </RouterProvider>
      </I18nProvider>
    );

    await waitFor(
      () => {
        expect(screen.getByText("Gerar Chave de API")).toBeInTheDocument();
      },
      { timeout: 5000 }
    );

    getSpy.mockRestore();
  });
});
