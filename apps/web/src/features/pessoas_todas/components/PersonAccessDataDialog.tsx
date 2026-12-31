import React, { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  IconAlertTriangle,
  IconBrandWhatsapp,
  IconCheck,
  IconCopy,
  IconIdBadge2,
  IconUser,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { getInitials } from "@/components/ui/contact-avatar";
import { Modal } from "@/components/ui/modal";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import {
  buildWhatsAppShareUrl,
  copyTextToClipboard,
  formatPersonCredentialsCopyText,
  getMissingPersonCredentialLabels,
  normalizePersonNameUppercase,
  type PersonCredentialsDetailLevel,
  type PersonCredentialsSource,
} from "../pessoasApi";

const DETAIL_OPTIONS: Array<{ value: PersonCredentialsDetailLevel; label: string }> = [
  { value: "simple", label: "Curto" },
  { value: "expanded", label: "Completo" },
];

const COPIED_LABEL_MS = 2500;

function formatMissingWarning(labels: string[]): string {
  const last = labels[labels.length - 1];
  const fields = labels.length > 1 ? `${labels.slice(0, -1).join(", ")} e ${last}` : last;
  const tail = labels.length > 1 ? "Os campos vão em branco." : "O campo vai em branco.";
  return `Falta no cadastro: ${fields}. ${tail}`;
}

/** Folha que sobe da base da tela, usada só no celular. */
const BottomSheet: React.FC<{
  name: string;
  onClose: () => void;
  children: React.ReactNode;
}> = ({ name, onClose, children }) => {
  const titleId = useId();
  const sheetRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    sheetRef.current?.focus();

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCloseRef.current();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      previousFocus?.focus?.();
    };
  }, []);

  return createPortal(
    <div
      data-testid="person-access-data-backdrop"
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 animate-in fade-in duration-150"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={sheetRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="pb-safe max-h-[90dvh] w-full max-w-lg overflow-y-auto rounded-t-2xl border-t border-border bg-card text-card-foreground shadow-2xl outline-none"
      >
        <div className="space-y-3.5 px-4 pb-5 pt-3.5">
          <div className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary"
            >
              {getInitials(name)}
            </span>
            <div className="min-w-0 flex-1">
              <h2 id={titleId} className="truncate text-base font-semibold text-foreground">
                {name}
              </h2>
              <div className="text-sm text-muted-foreground">Dados de acesso</div>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onClose}
              aria-label="Fechar"
              className="h-11 w-11 shrink-0 p-0"
            >
              <IconX size={20} />
            </Button>
          </div>
          {children}
        </div>
      </div>
    </div>,
    document.body
  );
};

export interface PersonAccessDataDialogProps {
  /** Colaborador escolhido; `null` mantém a janela fechada. */
  person: PersonCredentialsSource | null;
  onClose: () => void;
  /** Mostra "Ver cadastro completo", que leva à ficha da pessoa. */
  onOpenPerson?: () => void;
}

/**
 * Dados de acesso de um colaborador: prévia do texto, Curto ou Completo, Copiar e WhatsApp.
 * No celular abre como folha na base da tela; no computador, como janela.
 */
export const PersonAccessDataDialog: React.FC<PersonAccessDataDialogProps> = ({
  person,
  onClose,
  onOpenPerson,
}) =>
  person ? (
    <AccessDataContent person={person} onClose={onClose} onOpenPerson={onOpenPerson} />
  ) : null;

const AccessDataContent: React.FC<{
  person: PersonCredentialsSource;
  onClose: () => void;
  onOpenPerson?: () => void;
}> = ({ person, onClose, onOpenPerson }) => {
  const isMobile = useIsMobile();
  const radioName = useId();
  const [detailLevel, setDetailLevel] = useState<PersonCredentialsDetailLevel>("simple");
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(() => {
    if (copyStatus !== "copied") return;
    const timer = window.setTimeout(() => setCopyStatus("idle"), COPIED_LABEL_MS);
    return () => window.clearTimeout(timer);
  }, [copyStatus]);

  const name = normalizePersonNameUppercase(person.name);
  const text = formatPersonCredentialsCopyText(person, "employee", detailLevel);
  const missing = getMissingPersonCredentialLabels(person, detailLevel);

  const handleCopy = async () => {
    setCopyStatus((await copyTextToClipboard(text)) ? "copied" : "failed");
  };

  const content = (
    <div className="space-y-3.5">
      <fieldset
        aria-label="Quantidade de dados"
        className="grid grid-cols-2 rounded-lg bg-muted p-1"
      >
        {DETAIL_OPTIONS.map((option) => (
          <label
            key={option.value}
            className={`relative flex min-h-11 cursor-pointer items-center justify-center rounded-md text-sm font-semibold transition-colors focus-within:ring-2 focus-within:ring-ring md:min-h-8 md:text-xs ${
              detailLevel === option.value
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground"
            }`}
          >
            <input
              type="radio"
              name={radioName}
              value={option.value}
              checked={detailLevel === option.value}
              onChange={() => {
                setDetailLevel(option.value);
                setCopyStatus("idle");
              }}
              className="absolute inset-0 m-0 cursor-pointer opacity-0"
            />
            {option.label}
          </label>
        ))}
      </fieldset>

      <pre
        data-testid="person-access-data-preview"
        className="select-text whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/30 p-3 font-sans text-sm leading-relaxed text-foreground"
      >
        {text}
      </pre>

      {missing.length > 0 && (
        <p
          role="status"
          className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2.5 text-sm text-amber-800 dark:text-amber-300 md:text-xs"
        >
          <IconAlertTriangle size={18} className="shrink-0" />
          <span>{formatMissingWarning(missing)}</span>
        </p>
      )}

      {copyStatus === "failed" && (
        <p role="alert" className="text-sm text-destructive md:text-xs">
          Não foi possível copiar. Selecione o texto acima e copie.
        </p>
      )}

      <div className="grid grid-cols-2 gap-2.5">
        <Button
          type="button"
          onClick={() => void handleCopy()}
          className="h-[52px] gap-2 text-base md:h-9 md:text-sm"
        >
          {copyStatus === "copied" ? <IconCheck size={18} /> : <IconCopy size={18} />}
          {copyStatus === "copied" ? "Copiado" : "Copiar"}
        </Button>
        <Button
          asChild
          className="h-[52px] gap-2 bg-emerald-700 text-base text-white hover:bg-emerald-800 md:h-9 md:text-sm"
        >
          <a href={buildWhatsAppShareUrl(text)} target="_blank" rel="noopener noreferrer">
            <IconBrandWhatsapp size={18} />
            WhatsApp
          </a>
        </Button>
      </div>

      {onOpenPerson && (
        <Button
          type="button"
          variant="outline"
          onClick={onOpenPerson}
          className="h-12 w-full gap-2 text-sm"
        >
          <IconUser size={18} />
          Ver cadastro completo
        </Button>
      )}
    </div>
  );

  if (isMobile) {
    return (
      <BottomSheet name={name} onClose={onClose}>
        {content}
      </BottomSheet>
    );
  }

  return (
    <Modal
      open
      onClose={onClose}
      size="sm"
      closeOnBackdrop
      icon={<IconIdBadge2 size={18} />}
      title={name}
      subtitle="Dados de acesso"
    >
      {content}
    </Modal>
  );
};

export default PersonAccessDataDialog;
