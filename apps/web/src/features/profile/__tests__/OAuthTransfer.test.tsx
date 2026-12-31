import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ProfileSecuritySection } from "../ProfileSecuritySection";

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({ user: { id: "u-1", email: "novo@empresa.exemplo" } }),
}));

const BASE = "/api/v1/auth/me/oauth/transfer";
const summary = {
  email: "novo@empresa.exemplo",
  has_password: true,
  oauth_providers: [] as string[],
  oauth_accounts: [] as { provider: string; provider_email: string }[],
  google_oauth_configured: true,
  active_sessions_count: 1,
};
const preview = {
  provider: "google",
  provider_email: "conta@gmail.exemplo",
  from_email: "antigo@empresa.exemplo",
  to_email: "novo@empresa.exemplo",
  can_transfer: true,
};

function mockPost(canTransfer = true) {
  return vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => ({
    data: url.endsWith("/preview")
      ? { ...preview, can_transfer: canTransfer }
      : {
          ...summary,
          oauth_providers: ["google"],
          oauth_accounts: [{ provider: "google", provider_email: "conta@gmail.exemplo" }],
        },
  }));
}

describe("Troca da conta Google entre cadastros", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/conta/seguranca?oauth_transfer=pedido-de-troca-123");
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: summary });
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    window.history.replaceState({}, "", "/");
  });

  it("mostra os dois cadastros e só troca depois da confirmação", async () => {
    const post = mockPost();
    render(<ProfileSecuritySection />);

    expect(await screen.findByText("Usar este Google aqui?")).toBeInTheDocument();
    expect(screen.getByText("antigo@empresa.exemplo")).toBeInTheDocument();
    expect(window.location.search).toBe("");
    expect(post).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Desvincular do outro e usar aqui" }));
    expect(
      await screen.findByText("Pronto. O Google agora entra neste cadastro.")
    ).toBeInTheDocument();
    expect(post).toHaveBeenLastCalledWith(BASE, { ticket: "pedido-de-troca-123" });
    expect(screen.getByRole("button", { name: "Desvincular conta Google" })).toBeInTheDocument();
  });

  it("cancelar não troca nada", async () => {
    const post = mockPost();
    render(<ProfileSecuritySection />);
    fireEvent.click(await screen.findByRole("button", { name: "Cancelar" }));
    expect(screen.queryByText("Usar este Google aqui?")).toBeNull();
    expect(post).toHaveBeenCalledTimes(1);
  });

  it("não oferece a troca quando o outro cadastro ficaria sem acesso", async () => {
    mockPost(false);
    render(<ProfileSecuritySection />);
    expect(await screen.findByText("Ainda não dá para trocar")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /usar aqui/i })).toBeNull();
  });

  it("explica quando o pedido expirou", async () => {
    vi.spyOn(AXIOS_INSTANCE, "post").mockRejectedValue({
      response: { data: { message: "Este pedido expirou ou já foi usado." } },
    });
    render(<ProfileSecuritySection />);
    await waitFor(() =>
      expect(screen.getByText("Este pedido expirou ou já foi usado.")).toBeInTheDocument()
    );
  });
});
