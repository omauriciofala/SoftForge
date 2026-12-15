import React, { useEffect, useRef, useState } from "react";
import { IconEye, IconEyeOff, IconLoader2 } from "@tabler/icons-react";
import { Input } from "@/components/ui/input";
import { getToolboxErrorMessage } from "../toolboxApi";

interface SecretInputProps {
  id?: string;
  value: string;
  onChange: (value: string) => void;
  hasSavedSecret?: boolean;
  onRevealSavedSecret?: () => Promise<string>;
  onRevealedSnapshotChange?: (snapshot: string | null) => void;
  placeholder?: string;
  savedPlaceholder?: string;
  disabled?: boolean;
  resetKey?: string | number;
  ariaLabel?: string;
}

export const SecretInput: React.FC<SecretInputProps> = ({
  id,
  value,
  onChange,
  hasSavedSecret = false,
  onRevealSavedSecret,
  onRevealedSnapshotChange,
  placeholder,
  savedPlaceholder = "•••••••••••• (salvo)",
  disabled = false,
  resetKey,
  ariaLabel,
}) => {
  const [visible, setVisible] = useState(false);
  const [loadingReveal, setLoadingReveal] = useState(false);
  const [revealedSnapshot, setRevealedSnapshot] = useState<string | null>(null);
  const [revealError, setRevealError] = useState<string | null>(null);
  const snapshotCallbackRef = useRef(onRevealedSnapshotChange);
  snapshotCallbackRef.current = onRevealedSnapshotChange;

  useEffect(() => {
    setVisible(false);
    setLoadingReveal(false);
    setRevealedSnapshot(null);
    setRevealError(null);
    snapshotCallbackRef.current?.(null);
  }, [resetKey]);

  const handleToggle = async () => {
    if (disabled || loadingReveal) return;

    if (!visible) {
      setRevealError(null);
      if (value.length > 0) {
        setVisible(true);
        return;
      }
      if (hasSavedSecret && onRevealSavedSecret) {
        setLoadingReveal(true);
        try {
          const secret = await onRevealSavedSecret();
          setRevealedSnapshot(secret);
          onRevealedSnapshotChange?.(secret);
          onChange(secret);
          setVisible(true);
        } catch (err) {
          setRevealError(
            getToolboxErrorMessage(err, "Não foi possível carregar a chave salva.")
          );
        } finally {
          setLoadingReveal(false);
        }
        return;
      }
      setVisible(true);
      return;
    }

    if (revealedSnapshot !== null && value === revealedSnapshot) {
      onChange("");
    }
    setRevealedSnapshot(null);
    onRevealedSnapshotChange?.(null);
    setVisible(false);
  };

  return (
    <div className="space-y-1">
      <div className="relative">
        <Input
          id={id}
          type={visible ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={hasSavedSecret && !value ? savedPlaceholder : placeholder}
          disabled={disabled}
          aria-label={ariaLabel}
          className="pr-9"
        />
        <button
          type="button"
          onClick={handleToggle}
          disabled={disabled || loadingReveal}
          aria-label={visible ? "Ocultar chave" : "Exibir chave"}
          aria-pressed={visible}
          title={visible ? "Ocultar chave" : "Exibir chave"}
          className="absolute right-1.5 top-1/2 -translate-y-1/2 flex h-7 w-7 items-center justify-center rounded text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loadingReveal ? (
            <IconLoader2 size={15} stroke={1.75} className="animate-spin" />
          ) : visible ? (
            <IconEyeOff size={15} stroke={1.75} />
          ) : (
            <IconEye size={15} stroke={1.75} />
          )}
        </button>
      </div>
      {revealError && <p className="text-xs text-destructive">{revealError}</p>}
    </div>
  );
};
