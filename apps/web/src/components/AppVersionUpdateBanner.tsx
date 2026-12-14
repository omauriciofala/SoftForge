import React, { useCallback, useEffect, useRef, useState } from "react";
import { IconRefresh } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";

export interface AppVersionUpdateBannerProps {
  enabled?: boolean;
  pollIntervalMs?: number;
  minCheckGapMs?: number;
  onReload?: () => void;
}

const DEFAULT_POLL_INTERVAL_MS = 120_000;
const DEFAULT_MIN_CHECK_GAP_MS = 30_000;

export const AppVersionUpdateBanner: React.FC<AppVersionUpdateBannerProps> = ({
  enabled = import.meta.env.MODE !== "test",
  pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
  minCheckGapMs = DEFAULT_MIN_CHECK_GAP_MS,
  onReload,
}) => {
  const initialVersionRef = useRef<string | null>(null);
  const lastCheckedAtRef = useRef<number>(0);
  const inFlightRef = useRef<boolean>(false);

  const [availableVersion, setAvailableVersion] = useState<string | null>(null);
  const [dismissedVersion, setDismissedVersion] = useState<string | null>(null);

  const checkVersion = useCallback(
    async (force = false) => {
      if (!enabled || typeof fetch !== "function") return;
      const now = Date.now();
      if (!force && now - lastCheckedAtRef.current < minCheckGapMs) return;
      if (inFlightRef.current) return;

      inFlightRef.current = true;
      lastCheckedAtRef.current = now;
      try {
        const res = await fetch("/health", {
          cache: "no-store",
          credentials: "same-origin",
        });
        if (!res.ok) return;
        const data = (await res.json()) as { version?: unknown };
        const version = typeof data?.version === "string" ? data.version.trim() : "";
        if (!version) return;

        if (initialVersionRef.current === null) {
          initialVersionRef.current = version;
          return;
        }
        if (version !== initialVersionRef.current) {
          setAvailableVersion(version);
        }
      } catch {
        // Ignora falhas transitórias de rede sem perturbar o operador
      } finally {
        inFlightRef.current = false;
      }
    },
    [enabled, minCheckGapMs]
  );

  useEffect(() => {
    if (!enabled) return;

    void checkVersion(true);

    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        void checkVersion(false);
      }
    };
    const handleFocus = () => {
      void checkVersion(false);
    };

    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("focus", handleFocus);

    const timerId = window.setInterval(() => {
      if (document.visibilityState !== "hidden") {
        void checkVersion(false);
      }
    }, pollIntervalMs);

    return () => {
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("focus", handleFocus);
      window.clearInterval(timerId);
    };
  }, [enabled, pollIntervalMs, checkVersion]);

  if (!availableVersion || availableVersion === dismissedVersion) {
    return null;
  }

  const handleReload = () => {
    if (onReload) {
      onReload();
      return;
    }
    window.location.reload();
  };

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-4 right-4 z-50 flex max-w-sm items-start gap-3 rounded-lg border border-border bg-card px-3.5 py-3 text-card-foreground shadow-lg"
    >
      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
        <IconRefresh size={16} stroke={1.75} />
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <div>
          <p className="text-xs font-semibold text-foreground">
            Nova versão disponível (v{availableVersion})
          </p>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            Atualize a página para carregar as últimas correções sem perder seu trabalho.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" size="sm" className="h-7 px-2.5 text-xs" onClick={handleReload}>
            Atualizar agora
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-xs text-muted-foreground"
            onClick={() => setDismissedVersion(availableVersion)}
          >
            Depois
          </Button>
        </div>
      </div>
    </div>
  );
};
