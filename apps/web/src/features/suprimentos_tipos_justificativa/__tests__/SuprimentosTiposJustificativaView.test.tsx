import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { EMPTY_SUPRIMENTOS_KPIS } from "../../suprimentos_saldos/suprimentosApi";
import { SuprimentosTiposJustificativaView } from "../SuprimentosTiposJustificativaView";

const mockNavigate = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/sup/justificativas",
    segments: ["sup", "justificativas"],
    navigate: mockNavigate,
  }),
}));

const mockWs = {
  id: "ws-sup-jt-1",
  name: "Workspace Suprimentos",
  slug: "ws-sup-jt",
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

describe("Cadastro de Tipo de Justificativa (/sup/justificativas & Menu Drawer)", () => {
  it("exibe 'Cadastro de Tipo de Justificativa' no Menu Drawer de Suprimentos navegando para /sup/justificativas", async () => {
    mockNavigate.mockClear();
    const user = userEvent.setup();
    const onClose = vi.fn();

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        is_enabled: true,
        audit_mutations: true,
        emit_webhooks: true,
        custom_params: {},
        role_permissions: [],
      },
    });

    render(
      <SliceSettingsDrawer
        open={true}
        onClose={onClose}
        sliceId="suprimentos_inventario"
        sliceLabel="Inventários"
        sliceSlug="inv"
      />
    );

    const drawerCard = await screen.findByText("Cadastro de Tipo de Justificativa");
    expect(drawerCard).toBeInTheDocument();

    await user.click(drawerCard);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith("/sup/justificativas");

    getSpy.mockRestore();
  });

  it("lista os tipos cadastrados e permite criar um novo Tipo de Justificativa", async () => {
    const user = userEvent.setup();

    const mockBootstrap = {
      kpis: EMPTY_SUPRIMENTOS_KPIS,
      units: [],
      departments: [],
      operation_types: [],
      justification_types: [
        {
          id: "jt-1",
          workspace_id: "ws-sup-jt-1",
          code: 1,
          name: "APLICADO EM CAMPO",
          description: "Material aplicado em atendimento de campo",
          is_default: true,
          is_active: true,
          usages_count: 5,
          created_at: "2026-11-13T10:00:00Z",
          updated_at: "2026-11-13T10:00:00Z",
        },
      ],
      depots: [],
      materials: [],
      services: [],
      balances: [],
      operations: [],
      serials: [],
      inventories: [],
      rfo_checks: [],
      persons: [],
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockResolvedValue({ data: mockBootstrap });
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "jt-2",
        workspace_id: "ws-sup-jt-1",
        code: 2,
        name: "SINISTRO EM CAMPO",
        description: "Ocorrência externa",
        is_default: false,
        is_active: true,
        usages_count: 0,
        created_at: "2026-11-13T10:05:00Z",
        updated_at: "2026-11-13T10:05:00Z",
      },
    });

    render(<SuprimentosTiposJustificativaView />);

    await waitFor(() => {
      expect(screen.getAllByText("APLICADO EM CAMPO").length).toBeGreaterThanOrEqual(1);
    });

    await user.click(screen.getByRole("button", { name: /Novo Tipo/i }));
    await user.type(
      screen.getByLabelText(/Nome do Tipo de Justificativa/i),
      "SINISTRO EM CAMPO"
    );
    await user.type(screen.getByLabelText(/Descrição/i), "Ocorrência externa");
    await user.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-sup-jt-1/suprimentos/justification-types",
        {
          name: "SINISTRO EM CAMPO",
          description: "Ocorrência externa",
          is_default: false,
          is_active: true,
        }
      );
    });

    getSpy.mockRestore();
    postSpy.mockRestore();
  });
});
