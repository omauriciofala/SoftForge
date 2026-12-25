import { IconCloud } from "@tabler/icons-react";

/** Original só no Google Drive (`cloud_only`, ADR-0022): a miniatura é local e o original volta ao abrir. */
export function CloudTierIcon({
  tier,
  size = 12,
  className = "",
}: {
  tier?: string | null;
  size?: number;
  className?: string;
}) {
  if (tier !== "cloud_only") return null;
  return (
    <span
      data-testid="cloud-tier-icon"
      title="Somente no Drive"
      aria-label="Somente no Drive"
      className={`inline-flex shrink-0 items-center text-sky-600 dark:text-sky-400 ${className}`}
    >
      <IconCloud size={size} />
    </span>
  );
}

/** Pede a miniatura nas URLs de download do storage; outras URLs ficam como estão. */
export function storageThumbUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  if (!/\/api\/v1\/storage\/files\/[^/?#]+\/download/.test(url) || /[?&]thumb=/.test(url)) return url;
  return `${url}${url.includes("?") ? "&" : "?"}thumb=1`;
}
