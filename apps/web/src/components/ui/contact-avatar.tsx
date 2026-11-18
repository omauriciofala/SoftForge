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
    let trimmed = (raw ?? "").trim();
    if (!trimmed) continue;
    if (trimmed.startsWith("manual_") || trimmed.startsWith("bsuid:")) continue;
    if (trimmed.includes("@")) {
      trimmed = trimmed.replace(/:\d+@/i, "@");
    }

    if (
      trimmed.endsWith("@g.us") ||
      trimmed.endsWith("@s.whatsapp.net") ||
      trimmed.endsWith("@lid")
    ) {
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
  instanceId?: string | null;
  name: string;
  seed: string;
  avatarTarget?: string | null;
  avatarUrl?: string | null;
  size?: "sm" | "md" | "lg" | "xl" | "2xl";
  shape?: "circle" | "rounded";
  isSelected?: boolean;
  preferFullRes?: boolean;
  onImageStatusChange?: (
    hasImage: boolean,
    resolvedSrc: string | null,
    fallbackSrc: string | null
  ) => void;
  className?: string;
}

export const ContactAvatar: React.FC<ContactAvatarProps> = ({
  workspaceId,
  instanceId,
  name,
  seed,
  avatarTarget,
  avatarUrl,
  size = "md",
  shape = "circle",
  isSelected = false,
  preferFullRes = false,
  onImageStatusChange,
  className,
}) => {
  const sizes = {
    sm: "h-8 w-8 text-[11px]",
    md: "h-9 w-9 text-xs",
    lg: "h-11 w-11 text-sm",
    xl: "h-24 w-24 text-xl",
    "2xl": "h-32 w-32 text-2xl",
  } as const;

  const resolvedTarget = pickAvatarTarget(avatarTarget, seed);
  const instParam = instanceId ? `&instance_id=${encodeURIComponent(instanceId)}` : "";
  const basePreviewSrc =
    avatarUrl?.trim() ||
    (workspaceId && resolvedTarget
      ? `/api/v1/whatsapp/avatars/${workspaceId}?target=${encodeURIComponent(
          resolvedTarget
        )}${instParam}`
      : null);

  const primarySrc =
    !avatarUrl?.trim() && preferFullRes && basePreviewSrc
      ? `${basePreviewSrc}&full=1`
      : basePreviewSrc;

  const fallbackPreviewSrc =
    primarySrc && basePreviewSrc && primarySrc !== basePreviewSrc
      ? basePreviewSrc
      : null;

  const [useFallbackPreview, setUseFallbackPreview] = useState<boolean>(() =>
    Boolean(
      primarySrc &&
        fallbackPreviewSrc &&
        failedAvatarTargets.has(primarySrc) &&
        !failedAvatarTargets.has(fallbackPreviewSrc)
    )
  );

  const activeSrc = useFallbackPreview ? fallbackPreviewSrc : primarySrc;
  const cacheKey = activeSrc || "";

  const [failed, setFailed] = useState<boolean>(() =>
    cacheKey ? failedAvatarTargets.has(cacheKey) : false
  );
  const [loaded, setLoaded] = useState<boolean>(() =>
    cacheKey ? loadedAvatarTargets.has(cacheKey) : false
  );

  useEffect(() => {
    const shouldFallback = Boolean(
      primarySrc &&
        fallbackPreviewSrc &&
        failedAvatarTargets.has(primarySrc) &&
        !failedAvatarTargets.has(fallbackPreviewSrc)
    );
    setUseFallbackPreview(shouldFallback);
    const nextSrc = shouldFallback ? fallbackPreviewSrc : primarySrc;
    if (!nextSrc) {
      setFailed(false);
      setLoaded(false);
      return;
    }
    setFailed(failedAvatarTargets.has(nextSrc));
    setLoaded(loadedAvatarTargets.has(nextSrc));
  }, [primarySrc, fallbackPreviewSrc]);

  const showImg = Boolean(activeSrc) && !failed;
  const hasLoadedImage = showImg && loaded;

  useEffect(() => {
    if (onImageStatusChange) {
      onImageStatusChange(
        hasLoadedImage,
        hasLoadedImage ? activeSrc : null,
        hasLoadedImage ? fallbackPreviewSrc : null
      );
    }
  }, [hasLoadedImage, activeSrc, fallbackPreviewSrc, onImageStatusChange]);

  const shapeClass = shape === "circle" ? "rounded-full" : "rounded-lg";

  const handleCandidateError = () => {
    if (cacheKey) failedAvatarTargets.add(cacheKey);
    if (!useFallbackPreview && fallbackPreviewSrc && !failedAvatarTargets.has(fallbackPreviewSrc)) {
      setUseFallbackPreview(true);
      setFailed(false);
      setLoaded(loadedAvatarTargets.has(fallbackPreviewSrc));
      return;
    }
    setFailed(true);
  };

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
      {showImg && activeSrc && (
        <img
          ref={(el) => {
            if (el && el.complete && el.naturalWidth > 0 && !loaded && cacheKey) {
              loadedAvatarTargets.add(cacheKey);
              setLoaded(true);
            }
          }}
          src={activeSrc}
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
              handleCandidateError();
            }
          }}
          onError={handleCandidateError}
        />
      )}
    </div>
  );
};
export default ContactAvatar;
