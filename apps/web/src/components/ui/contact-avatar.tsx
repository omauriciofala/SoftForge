import React, { useEffect, useState } from "react";
import { cn } from "@/lib/utils";

const loadedAvatarTargets = new Set<string>();
const failedAvatarTargets = new Set<string>();

const AVATAR_PALETTE = [
  "bg-emerald-600 text-white border-emerald-700/30",
  "bg-blue-600 text-white border-blue-700/30",
  "bg-violet-600 text-white border-violet-700/30",
  "bg-amber-600 text-white border-amber-700/30",
  "bg-rose-600 text-white border-rose-700/30",
  "bg-cyan-600 text-white border-cyan-700/30",
  "bg-indigo-600 text-white border-indigo-700/30",
  "bg-teal-600 text-white border-teal-700/30",
];

function getAvatarColorClass(seed: string): string {
  const s = (seed || "default").trim();
  let hash = 0;
  for (let i = 0; i < s.length; i += 1) {
    hash = (hash * 31 + s.charCodeAt(i)) >>> 0;
  }
  return AVATAR_PALETTE[hash % AVATAR_PALETTE.length];
}

export function getInitials(name: string): string {
  const cleaned = (name || "").trim();
  if (!cleaned) return "?";
  const parts = cleaned.split(/\s+/).filter(Boolean);
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return `${parts[0][0] || ""}${parts[parts.length - 1][0] || ""}`.toUpperCase();
}

export function isDemoPhoneDigits(digits: string): boolean {
  return (
    /^551198765000\d$/.test(digits) ||
    /^521555\d{7}$/.test(digits) ||
    /^550000/.test(digits) ||
    /^551199999/.test(digits)
  );
}

export function pickAvatarTarget(
  avatarTarget?: string | null,
  seed?: string | null
): string | null {
  for (const raw of [avatarTarget, seed]) {
    const trimmed = (raw ?? "").trim();
    if (!trimmed) continue;
    if (trimmed.startsWith("manual_") || trimmed.startsWith("bsuid:")) continue;

    if (trimmed.endsWith("@g.us") || trimmed.endsWith("@s.whatsapp.net")) {
      const checkDigits = trimmed.replace(/@s\.whatsapp\.net$/i, "").replace(/\D/g, "");
      if (checkDigits && isDemoPhoneDigits(checkDigits)) {
        return null;
      }
      return trimmed;
    }

    const digits = trimmed.replace(/\D/g, "");
    if (digits.length >= 10 && digits.length <= 15) {
      if (isDemoPhoneDigits(digits)) return null;
      return digits;
    }
  }
  return null;
}

export interface ContactAvatarProps {
  workspaceId?: string | null;
  name: string;
  seed: string;
  avatarTarget?: string | null;
  avatarUrl?: string | null;
  size?: "sm" | "md" | "lg";
  shape?: "circle" | "rounded";
  isSelected?: boolean;
  className?: string;
}

export const ContactAvatar: React.FC<ContactAvatarProps> = ({
  workspaceId,
  name,
  seed,
  avatarTarget,
  avatarUrl,
  size = "md",
  shape = "circle",
  isSelected = false,
  className,
}) => {
  const sizes = {
    sm: "h-8 w-8 text-[11px]",
    md: "h-9 w-9 text-xs",
    lg: "h-11 w-11 text-sm",
  } as const;

  const resolvedTarget = pickAvatarTarget(avatarTarget, seed);
  const src =
    avatarUrl?.trim() ||
    (workspaceId && resolvedTarget
      ? `/api/v1/whatsapp/avatars/${workspaceId}?target=${encodeURIComponent(
          resolvedTarget
        )}`
      : null);

  const cacheKey = src || "";

  const [failed, setFailed] = useState<boolean>(() =>
    cacheKey ? failedAvatarTargets.has(cacheKey) : false
  );
  const [loaded, setLoaded] = useState<boolean>(() =>
    cacheKey ? loadedAvatarTargets.has(cacheKey) : false
  );

  useEffect(() => {
    if (!cacheKey) {
      setFailed(false);
      setLoaded(false);
      return;
    }
    setFailed(failedAvatarTargets.has(cacheKey));
    setLoaded(loadedAvatarTargets.has(cacheKey));
  }, [cacheKey]);

  const showImg = Boolean(src) && !failed;
  const shapeClass = shape === "circle" ? "rounded-full" : "rounded-lg";

  return (
    <div
      className={cn(
        "relative flex shrink-0 items-center justify-center overflow-hidden font-bold border select-none",
        sizes[size],
        shapeClass,
        isSelected
          ? "bg-primary text-primary-foreground border-primary"
          : getAvatarColorClass(seed || name),
        className
      )}
      aria-hidden="true"
    >
      <span>{getInitials(name)}</span>
      {showImg && src && (
        <img
          ref={(el) => {
            if (el && el.complete && el.naturalWidth > 0 && !loaded && cacheKey) {
              loadedAvatarTargets.add(cacheKey);
              setLoaded(true);
            }
          }}
          src={src}
          alt={name}
          loading="lazy"
          decoding="async"
          className={cn(
            "absolute inset-0 h-full w-full object-cover transition-opacity duration-150",
            shapeClass,
            loaded ? "opacity-100" : "opacity-0"
          )}
          onLoad={(e) => {
            const img = e.currentTarget;
            if (img.naturalWidth > 0) {
              if (cacheKey) loadedAvatarTargets.add(cacheKey);
              setLoaded(true);
            } else {
              if (cacheKey) failedAvatarTargets.add(cacheKey);
              setFailed(true);
            }
          }}
          onError={() => {
            if (cacheKey) failedAvatarTargets.add(cacheKey);
            setFailed(true);
          }}
        />
      )}
    </div>
  );
};
export default ContactAvatar;
