import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { CloudTierSection } from "../components/CloudTierSection";
import type { StorageCloudStatusResponse } from "../types";

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
  },
}));

const MOCK_STATUS: StorageCloudStatusResponse = {
  cloud_enabled: true,
  driver_online: true,
  driver_message: "rclone rcd respondeu via /rc/noop",
  policy: {
    workspace_id: "ws-1",
    enabled: true,
    provider: "rclone_gdrive",
    retention_days: 60,
    remote_base: "gdrive_agentico:SoftForge/Arquivos-Dev",
    effective_remote_base: "gdrive_agentico:SoftForge/Arquivos-Dev/ws/teste",
    auto_sync_enabled: true,
    auto_offload_enabled: true,
    last_run_summary_json: {},
  },
  local_only_count: 3,
  local_only_bytes: 3072,
  synced_count: 10,
  synced_bytes: 102400,
  cloud_only_count: 5,
  cloud_only_bytes: 512000,
  saved_local_bytes: 512000,
  pinned_count: 2,
  eligible_offload_count: 4,
  eligible_offload_bytes: 4096,
  legacy_layout_count: 1,
};

describe("CloudTierSection — Nuvem & Retenção Google Drive 60d", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(AXIOS_INSTANCE.get).mockResolvedValue({ data: MOCK_STATUS });
    vi.mocked(AXIOS_INSTANCE.post).mockResolvedValue({
      data: {
        action: "sync",
        processed: 3,
        succeeded: 3,
        skipped: 0,
        failed: 0,
        bytes_freed: 0,
        errors: [],
        dry_run: false,
        message: "3 arquivo(s) sincronizado(s) com sucesso.",
      },
    });
    vi.mocked(AXIOS_INSTANCE.put).mockResolvedValue({ data: MOCK_STATUS.policy });
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe status do rclone rcd, destino remoto e KPIs de distribuição Local vs Nuvem", async () => {
    render(<CloudTierSection workspaceId="ws-1" />);

    await waitFor(() => {
      expect(screen.getByText("Conectado")).toBeTruthy();
    });

    expect(
      screen.getByText(/gdrive_agentico:SoftForge\/Arquivos-Dev\/ws\/teste/)
    ).toBeTruthy();
    expect(screen.getByText("3 arquivo(s) pendente(s) de envio")).toBeTruthy();
    expect(screen.getByText(/10 arq · 4 elegível\(is\) > 60d/)).toBeTruthy();
    expect(screen.getByText(/5 arquivo\(s\) · miniaturas locais ativas/)).toBeTruthy();
    expect(screen.getByText("2 fixado(s)")).toBeTruthy();
  });

  it("aciona sync, simulação de offload, migração de layout e atualização de política", async () => {
    const onStatusBanner = vi.fn();
    const onRefreshExplorer = vi.fn();

    render(
      <CloudTierSection
        workspaceId="ws-1"
        onStatusBanner={onStatusBanner}
        onRefreshExplorer={onRefreshExplorer}
      />
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Sincronizar pendentes \(3\)/ })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Sincronizar pendentes \(3\)/ }));
    await waitFor(() => {
      expect(AXIOS_INSTANCE.post).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/storage/cloud/sync",
        undefined,
        undefined
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Simular offload \(> 60d\)/ }));
    await waitFor(() => {
      expect(AXIOS_INSTANCE.post).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/storage/cloud/offload",
        undefined,
        { params: { dry_run: "true" } }
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Migrar caminhos antigos/i }));
    await waitFor(() => {
      expect(AXIOS_INSTANCE.post).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/storage/cloud/migrate-layout",
        undefined,
        undefined
      );
    });

    const savePolicyBtn = screen.getByRole("button", { name: /^Salvar$/i });
    const form = savePolicyBtn.closest("form");
    expect(form).toBeTruthy();
    fireEvent.submit(form!);
    await waitFor(() => {
      expect(AXIOS_INSTANCE.put).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/storage/cloud/policy",
        expect.objectContaining({
          enabled: true,
          retention_days: 60,
          auto_sync_enabled: true,
          auto_offload_enabled: true,
        })
      );
    });

    expect(onStatusBanner).toHaveBeenCalledWith(
      "ok",
      "Política de retenção e nuvem atualizada com sucesso."
    );
    expect(onRefreshExplorer).toHaveBeenCalled();
  });
});
