import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import {
  getFeatureBasePath,
  getRegisteredFeatures,
  resolveFeatureBySlug,
} from "@/features/registry";
import { resolveSliceSettings } from "@/features/settings-registry";

const mockNavigate = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/inbox",
    segments: ["crm", "inbox"],
    navigate: mockNavigate,
  }),
}));

const mockWs = {
  id: "ws-crm-drawer-1",
  name: "Workspace Conversa",
  slug: "ws-crm-drawer",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

describe("Conversa Pipeline — SliceSettingsContribution autodiscovery", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  it("normaliza etapas e origens padrão para conversa_pipeline", () => {
    const pipe = resolveSliceSettings("conversa_pipeline");
    expect(pipe.auxiliaryLists.map((l) => l.paramKey)).toContain("loss_reasons");
    expect(pipe.auxCardRenderers.length).toBeGreaterThanOrEqual(1);
    expect(pipe.customModalRenderers.length).toBeGreaterThanOrEqual(1);

    let normalized: Record<string, any> = {};
    for (const fn of pipe.normalizeFunctions) {
      normalized = fn(normalized, "conversa_pipeline");
    }
    expect(Array.isArray(normalized.pipeline_stages)).toBe(true);
    expect(normalized.pipeline_stages.length).toBeGreaterThanOrEqual(6);
    expect(Array.isArray(normalized.lead_sources)).toBe(true);
  });

  it("oculta Agente de IA e Canais da sidebar do Conversa mantendo rotas diretas e exposição no Menu Drawer", async () => {
    const conversaFeatures = getRegisteredFeatures().filter(
      (f) => f.appId === "conversa"
    );
    const sidebarIds = conversaFeatures
      .filter((f) => f.showInSidebar !== false)
      .map((f) => f.id);

    expect(sidebarIds).toEqual([
      "conversa_inbox",
      "conversa_groups",
      "conversa_social",
      "conversa_pipeline",
      "conversa_contacts",
      "conversa_bookings",
      "conversa_results",
    ]);
    expect(sidebarIds).not.toContain("conversa_agent");
    expect(sidebarIds).not.toContain("whatsapp");

    const agentFeature = resolveFeatureBySlug("agente", conversaFeatures, "conversa");
    const channelsFeature = resolveFeatureBySlug("wpp", conversaFeatures, "conversa");
    expect(agentFeature).toBeDefined();
    expect(channelsFeature).toBeDefined();
    expect(getFeatureBasePath(agentFeature!)).toBe("/crm/agente");
    expect(getFeatureBasePath(channelsFeature!)).toBe("/crm/wpp");

    for (const sliceId of [
      "conversa_inbox",
      "conversa_groups",
      "conversa_pipeline",
      "conversa_agent",
      "whatsapp",
    ]) {
      expect(resolveSliceSettings(sliceId).auxiliaryRoutes.map((r) => r.href)).toEqual([
        "/crm/wpp",
        "/crm/agente",
      ]);
    }

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        is_enabled: true,
        audit_mutations: true,
        emit_webhooks: true,
        custom_params: {},
        role_permissions: [],
      },
    });

    const user = userEvent.setup();
    const onClose = vi.fn();

    render(
      React.createElement(SliceSettingsDrawer, {
        open: true,
        onClose,
        sliceId: "conversa_inbox",
        sliceLabel: "Caixa de Entrada",
        sliceSlug: "crm/inbox",
      })
    );

    const channelsCard = await screen.findByText("Canais & Conexões");
    const agentCard = await screen.findByText("Agente de IA & Lab");
    expect(channelsCard).toBeInTheDocument();
    expect(agentCard).toBeInTheDocument();

    expect(screen.queryByText(/Governança & Permissões/i)).toBeNull();
    expect(screen.queryByText(/Permissões de Acesso \(RBAC\)/i)).toBeNull();
    expect(screen.queryByText(/Parâmetros & Visibilidade/i)).toBeNull();
    expect(screen.getByText("Links & Módulos Relacionados")).toBeInTheDocument();
    expect(screen.getByText("Trilha de Auditoria")).toBeInTheDocument();
    expect(screen.getByText("Matriz Global de Permissões")).toBeInTheDocument();

    await user.click(channelsCard);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith("/crm/wpp");

    await user.click(agentCard);
    expect(onClose).toHaveBeenCalledTimes(2);
    expect(mockNavigate).toHaveBeenCalledWith("/crm/agente");

    getSpy.mockRestore();
  });

  it("preserva o modal interno 'Alterar nos Parâmetros' em Arquivos sem exibir a seção Governança & Permissões", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        is_enabled: true,
        audit_mutations: true,
        emit_webhooks: true,
        custom_params: {},
        role_permissions: [],
      },
    });

    const user = userEvent.setup();

    render(
      React.createElement(SliceSettingsDrawer, {
        open: true,
        onClose: vi.fn(),
        sliceId: "arquivos_inicio",
        sliceLabel: "Arquivos",
        sliceSlug: "arq",
      })
    );

    const openParamsBtn = await screen.findByRole("button", {
      name: /Alterar nos Parâmetros/i,
    });
    expect(screen.queryByText(/Governança & Permissões/i)).toBeNull();

    await user.click(openParamsBtn);
    expect(
      await screen.findByText("Caminho Absoluto do Repositório no Servidor")
    ).toBeInTheDocument();

    getSpy.mockRestore();
  });
});
