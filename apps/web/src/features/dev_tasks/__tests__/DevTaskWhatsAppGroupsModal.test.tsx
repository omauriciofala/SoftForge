import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { DevTaskWhatsAppGroupsModal } from "@/features/dev_tasks/components/DevTaskWhatsAppGroupsModal";
import { resolveSliceSettings } from "@/features/settings-registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/ia/tarefas/todas",
    segments: ["ia", "tarefas", "todas"],
    navigate: vi.fn(),
  }),
}));

const mockWorkspace = {
  id: "ws-dt-wa-1",
  name: "SoftForge Prod",
  slug: "softforge",
  owner_id: "u-owner-1",
  role: "owner" as const,
  created_at: "2026-12-01T00:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-owner-1", email: "owner@sf.com", full_name: "Owner" },
    isLoading: false,
  }),
  useOptionalAuth: () => ({
    user: { id: "u-owner-1", email: "owner@sf.com", full_name: "Owner" },
    isLoading: false,
  }),
}));

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("DevTaskWhatsAppGroupsModal e SliceSettingsDrawer de Tarefas de IA", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("registra o card auxiliar Grupos WhatsApp (Agêntico) no SliceSettingsDrawer de dev_tasks", async () => {
    const resolved = resolveSliceSettings("dev_tasks");
    expect(resolved.paramPresets.length).toBeGreaterThanOrEqual(3);
    expect(resolved.auxCardRenderers.length).toBeGreaterThanOrEqual(1);

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/slices/")) {
        return {
          data: {
            is_enabled: true,
            audit_mutations: true,
            emit_webhooks: true,
            custom_params: {},
            role_permissions: [],
          },
        } as never;
      }
      if (url.includes("/dev-tasks/whatsapp-groups/available-groups")) {
        return { data: [] } as never;
      }
      if (url.includes("/dev-tasks/whatsapp-groups")) {
        return { data: [] } as never;
      }
      if (url.includes("/whatsapp/instances")) {
        return {
          data: [
            {
              id: "inst-1",
              name: "WhatsApp Principal",
              status: "connected",
              is_active: true,
              enable_agentic: true,
            },
          ],
        } as never;
      }
      if (url.includes("/ai-assistants")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    const user = userEvent.setup();
    renderWithQuery(
      <SliceSettingsDrawer
        open={true}
        onClose={vi.fn()}
        sliceId="dev_tasks"
        sliceLabel="Tarefas de IA"
        sliceSlug="ia/tarefas"
      />
    );

    const cardBtn = await screen.findByTestId("drawer-open-wa-groups-btn");
    expect(cardBtn).toHaveTextContent("Grupos WhatsApp (Agêntico)");

    await user.click(cardBtn);
    expect(await screen.findByTestId("dev-task-whatsapp-groups-modal")).toBeInTheDocument();
  });

  it("permite cadastrar grupo com JID manual e disparar Testar envio", async () => {
    const groupsStore: Array<Record<string, unknown>> = [];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks/whatsapp-groups/available-groups")) {
        return { data: [] } as never;
      }
      if (url.includes("/dev-tasks/whatsapp-groups")) {
        return { data: [...groupsStore] } as never;
      }
      if (url.includes("/whatsapp/instances")) {
        return {
          data: [
            {
              id: "inst-1",
              name: "WhatsApp Agêntico",
              status: "connected",
              is_active: true,
              enable_agentic: true,
            },
          ],
        } as never;
      }
      if (url.includes("/ai-assistants")) {
        return {
          data: [{ id: "asst-1", name: "Orquestrador SF", slug: "orquestrador", is_default: true }],
        } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, body?: unknown) => {
      if (url.endsWith("/dev-tasks/whatsapp-groups")) {
        const payload = body as Record<string, unknown>;
        const created = {
          id: "grp-1",
          workspace_id: "ws-dt-wa-1",
          instance_id: payload.instance_id,
          group_jid: payload.group_jid,
          group_name: payload.group_name,
          assistant_id: payload.assistant_id ?? null,
          is_active: true,
          notify_events: payload.notify_events ?? ["planned", "review", "blocked", "failed", "interview_question"],
          allowed_sender_phones: payload.allowed_sender_phones ?? [],
          memory_window_size: 12,
          created_by_id: "u-owner-1",
          created_at: "2026-12-15T12:00:00Z",
          updated_at: "2026-12-15T12:00:00Z",
          instance_name: "WhatsApp Agêntico",
          instance_enable_agentic: true,
          assistant_name: "Orquestrador SF",
        };
        groupsStore.push(created);
        return { data: created } as never;
      }
      if (url.endsWith("/test")) {
        return {
          data: {
            ok: true,
            external_message_id: "sf_test_1",
            status: "sent",
            detail: "Mensagem de teste enviada ao grupo.",
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const user = userEvent.setup();
    renderWithQuery(
      <DevTaskWhatsAppGroupsModal
        open={true}
        onClose={vi.fn()}
        workspaceId="ws-dt-wa-1"
        workspaceName="SoftForge Prod"
      />
    );

    const newBtn = await screen.findByTestId("wa-groups-new-btn");
    await user.click(newBtn);

    const jidInput = await screen.findByTestId("wa-group-jid-input");
    const nameInput = await screen.findByTestId("wa-group-name-input");
    await user.type(jidInput, "120363433607041146@g.us");
    await user.type(nameInput, "Grupo Operação");

    await user.click(screen.getByTestId("wa-groups-save-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-dt-wa-1/dev-tasks/whatsapp-groups",
        expect.objectContaining({
          instance_id: "inst-1",
          group_jid: "120363433607041146@g.us",
          group_name: "Grupo Operação",
        })
      );
    });

    const card = await screen.findByTestId("wa-group-card-120363433607041146@g.us");
    expect(card).toHaveTextContent("Grupo Operação");

    await user.click(screen.getByTestId("wa-group-test-btn-grp-1"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-dt-wa-1/dev-tasks/whatsapp-groups/grp-1/test",
        {}
      );
    });
    expect(await screen.findByText(/Mensagem de teste enviada ao grupo/i)).toBeInTheDocument();
  });
});
