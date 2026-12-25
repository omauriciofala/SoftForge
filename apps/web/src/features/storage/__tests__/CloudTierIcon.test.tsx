import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { CloudTierIcon, storageThumbUrl } from "../CloudTierIcon";

afterEach(cleanup);

describe("CloudTierIcon", () => {
  it("mostra o ícone só para arquivo somente no Drive", () => {
    const { rerender } = render(<CloudTierIcon tier="cloud_only" />);
    expect(screen.getByTestId("cloud-tier-icon").getAttribute("title")).toBe("Somente no Drive");
    rerender(<CloudTierIcon tier="synced" />);
    expect(screen.queryByTestId("cloud-tier-icon")).toBeNull();
    rerender(<CloudTierIcon tier={null} />);
    expect(screen.queryByTestId("cloud-tier-icon")).toBeNull();
  });
});

describe("storageThumbUrl", () => {
  it("pede miniatura apenas em downloads do storage", () => {
    expect(storageThumbUrl("/api/v1/storage/files/abc/download")).toBe("/api/v1/storage/files/abc/download?thumb=1");
    expect(storageThumbUrl("/api/v1/storage/files/abc/download?token=x")).toBe(
      "/api/v1/storage/files/abc/download?token=x&thumb=1"
    );
    expect(storageThumbUrl("/api/v1/storage/files/abc/download?thumb=1")).toBe("/api/v1/storage/files/abc/download?thumb=1");
    expect(storageThumbUrl("/api/v1/tickets/public/rdo/X/attachments/abc")).toBe("/api/v1/tickets/public/rdo/X/attachments/abc");
    expect(storageThumbUrl(null)).toBeNull();
  });
});
