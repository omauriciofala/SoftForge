import { describe, expect, it } from "vitest";
import {
  generateSecurePassword,
  sanitizeSafeHref,
  sanitizeSafeImageSrc,
} from "../url-safety";

describe("url-safety", () => {
  it("gera senha segura via Web Crypto com todas as classes de caracteres", () => {
    const pwd = generateSecurePassword(12);
    expect(pwd).toHaveLength(12);
    expect(/[A-Z]/.test(pwd)).toBe(true);
    expect(/[a-z]/.test(pwd)).toBe(true);
    expect(/[2-9]/.test(pwd)).toBe(true);
    expect(/[@#$!]/.test(pwd)).toBe(true);
  });

  it("valida hrefs seguros e bloqueia esquemas/redirecionamentos maliciosos", () => {
    expect(sanitizeSafeHref("https://sf.redepronta.com")).toBe(
      "https://sf.redepronta.com"
    );
    expect(sanitizeSafeHref("https://sf.redepronta.com/docs")).toBe(
      "https://sf.redepronta.com/docs"
    );
    expect(sanitizeSafeHref("/ia/tarefas")).toBe("/ia/tarefas");
    expect(sanitizeSafeHref("/docs/guia?tab=1#topo")).toBe(
      "/docs/guia?tab=1#topo"
    );
    expect(sanitizeSafeHref("#secao")).toBe("#secao");
    expect(sanitizeSafeHref("mailto:contato@exemplo.com")).toBe(
      "mailto:contato@exemplo.com"
    );

    expect(sanitizeSafeHref("javascript:alert(1)")).toBeNull();
    expect(sanitizeSafeHref("vbscript:msgbox(1)")).toBeNull();
    expect(sanitizeSafeHref("file:///etc/passwd")).toBeNull();
    expect(sanitizeSafeHref("data:text/html,<script>alert(1)</script>")).toBeNull();
    expect(sanitizeSafeHref("//evil.com/phish")).toBeNull();
    expect(sanitizeSafeHref("/\\evil.com/phish")).toBeNull();
  });

  it("valida srcs de imagem seguros e bloqueia SVG inline ou javascript:", () => {
    expect(sanitizeSafeImageSrc("/api/v1/storage/files/1")).toBe(
      "/api/v1/storage/files/1"
    );
    expect(sanitizeSafeImageSrc("/api/v1/storage/files/1?thumb=1")).toBe(
      "/api/v1/storage/files/1?thumb=1"
    );
    expect(sanitizeSafeImageSrc("https://cdn.exemplo.com/a.png")).toBe(
      "https://cdn.exemplo.com/a.png"
    );
    expect(
      sanitizeSafeImageSrc("blob:https://sf.redepronta.com/abc-123")
    ).toBe("blob:https://sf.redepronta.com/abc-123");
    expect(
      sanitizeSafeImageSrc("data:image/png;base64,iVBORw0KGgo=")
    ).toBe("data:image/png;base64,iVBORw0KGgo=");

    expect(sanitizeSafeImageSrc("javascript:alert(1)")).toBeNull();
    expect(sanitizeSafeImageSrc("file:///etc/passwd")).toBeNull();
    expect(sanitizeSafeImageSrc("blob:javascript:alert(1)")).toBeNull();
    expect(
      sanitizeSafeImageSrc("data:image/svg+xml;base64,PHN2Zz4=")
    ).toBeNull();
    expect(sanitizeSafeImageSrc("//evil.com/x.png")).toBeNull();
  });
});
