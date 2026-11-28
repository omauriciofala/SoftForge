import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { AutoCadastroInviteModal } from "../components/AutoCadastroInviteModal";
import type { PessoasInviteRead } from "../pessoasApi";

const SAMPLE_PENDING: PessoasInviteRead = {
  id: "inv-pending-1",
  token: "tok-pend-1",
  default_role: "customer",
  roles: ["customer", "supplier"],
  invite_mode: "basic_person",
  status: "pending",
  expires_at: "2026-12-01T12:00:00Z",
  registration_path: "/auto-cadastro/tok-pend-1",
  conversa_contact_id: "ct-1",
  conversa_contact_name: "Ana Contato",
  person_id: null,
  person_name: null,
  note: "Enviar no atendimento",
  created_by_name: "Operador",
};

describe("4JZ-R3K — AutoCadastroInviteModal", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    });
  });

  it("permite selecionar múltiplos papéis, validade (48h), gerar URL limpa, copiar e enviar no chat", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: SAMPLE_PENDING,
    } as never);
    const onSendToChat = vi.fn().mockResolvedValue(undefined);

    render(
      <AutoCadastroInviteModal
        open={true}
        workspaceId="ws-inv-1"
        presetRoles={["customer"]}
        conversaContact={{ id: "ct-1", name: "Ana Contato", phone: "5531999998888" }}
        onClose={vi.fn()}
        onSendToChat={onSendToChat}
      />
    );

    await screen.findByText(/Vínculo automático ao concluir: Ana Contato/i);

    await user.click(screen.getByLabelText("Fornecedor"));
    await user.click(screen.getByRole("button", { name: "48 horas" }));
    await user.type(
      screen.getByPlaceholderText("Ex: Envio financeiro / obra central"),
      "Enviar no atendimento"
    );

    await user.click(screen.getByRole("button", { name: "Gerar Link" }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-inv-1/pessoas/invites",
        {
          roles: ["customer", "supplier"],
          default_role: "customer",
          expires_in_hours: 48,
          conversa_contact_id: "ct-1",
          invite_mode: "basic_person",
          note: "Enviar no atendimento",
        }
      );
    });

    const urlBox = await screen.findByTestId("generated-invite-box");
    expect(urlBox).toBeInTheDocument();
    expect(screen.getByDisplayValue(/\/auto-cadastro\/tok-pend-1$/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Copiar" }));
    expect(await screen.findByRole("button", { name: "Copiado!" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Enviar no chat" }));
    await waitFor(() => {
      expect(onSendToChat).toHaveBeenCalledWith(
        expect.stringContaining("/auto-cadastro/tok-pend-1")
      );
    });
    expect(await screen.findByRole("button", { name: "Enviado no chat" })).toBeInTheDocument();
  });

  it("lista links gerados na aba Links Gerados e permite revogar convite pendente", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: [SAMPLE_PENDING],
    } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { ...SAMPLE_PENDING, status: "revoked" },
    } as never);

    render(
      <AutoCadastroInviteModal
        open={true}
        workspaceId="ws-inv-1"
        onClose={vi.fn()}
      />
    );

    const historyTab = await screen.findByRole("tab", { name: /Links Gerados \(1\)/i });
    await user.click(historyTab);

    expect(await screen.findByText("Pendente")).toBeInTheDocument();
    expect(screen.getByText(/Contato: Ana Contato/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Revogar" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-inv-1/pessoas/invites/inv-pending-1/revoke"
      );
    });
    expect(await screen.findByText("Revogado")).toBeInTheDocument();
  });
});
