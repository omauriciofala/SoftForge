import React from "react";
import { IconArrowDown } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import type { OAuthTransferPreview } from "./profileApi";

const ACTION_CLASS = "h-auto min-h-11 w-full whitespace-normal py-2 text-sm";

interface DialogActions {
  busy: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

/** Pergunta se a conta Google deve sair do outro cadastro e passar a entrar neste. */
export const OAuthTransferDialog: React.FC<DialogActions & { preview: OAuthTransferPreview }> = ({
  preview,
  busy,
  onConfirm,
  onClose,
}) => {
  if (!preview.can_transfer) {
    return (
      <Modal open onClose={onClose} title="Ainda não dá para trocar" size="sm">
        <div className="space-y-4 text-sm [overflow-wrap:anywhere]">
          <p>
            A conta <strong>{preview.provider_email}</strong> é a única forma de entrar em{" "}
            <strong>{preview.from_email}</strong>. Se ela sair de lá, esse cadastro fica sem acesso.
          </p>
          <p>Entre nele pelo Google, crie uma senha em Segurança e tente de novo.</p>
          <Button type="button" className={ACTION_CLASS} onClick={onClose}>
            Entendi
          </Button>
        </div>
      </Modal>
    );
  }

  return (
    <Modal open onClose={onClose} title="Usar este Google aqui?" size="sm">
      <div className="space-y-4 text-sm [overflow-wrap:anywhere]">
        <p>
          A conta <strong>{preview.provider_email}</strong> hoje entra em outro cadastro.
        </p>
        <div className="space-y-2">
          <div className="rounded-md border border-border px-3 py-2.5">
            <span className="block text-xs text-muted-foreground">Hoje entra em</span>
            {preview.from_email}
          </div>
          <IconArrowDown size={20} className="mx-auto text-muted-foreground" aria-hidden="true" />
          <div className="rounded-md border-2 border-primary px-3 py-2.5">
            <span className="block text-xs text-muted-foreground">Vai entrar em</span>
            {preview.to_email}
          </div>
        </div>
        <p>O outro cadastro continua existindo, mas só vai abrir com e-mail e senha.</p>
        <div className="space-y-2">
          <Button type="button" className={ACTION_CLASS} disabled={busy} onClick={onConfirm}>
            {busy ? "Trocando..." : "Desvincular do outro e usar aqui"}
          </Button>
          <Button
            type="button"
            variant="outline"
            className={ACTION_CLASS}
            disabled={busy}
            onClick={onClose}
          >
            Cancelar
          </Button>
        </div>
      </div>
    </Modal>
  );
};

/** Avisa, antes de desvincular, como a pessoa vai entrar dali em diante. */
export const OAuthUnlinkDialog: React.FC<
  DialogActions & { googleEmail: string; accountEmail: string }
> = ({ googleEmail, accountEmail, busy, onConfirm, onClose }) => (
  <Modal open onClose={onClose} title="Desvincular o Google?" size="sm">
    <div className="space-y-4 text-sm [overflow-wrap:anywhere]">
      <p>
        Você deixa de entrar com <strong>{googleEmail}</strong>. Depois disso, só entra com{" "}
        <strong>{accountEmail}</strong> e a sua senha.
      </p>
      <div className="space-y-2">
        <Button type="button" className={ACTION_CLASS} disabled={busy} onClick={onConfirm}>
          {busy ? "Desvinculando..." : "Desvincular"}
        </Button>
        <Button
          type="button"
          variant="outline"
          className={ACTION_CLASS}
          disabled={busy}
          onClick={onClose}
        >
          Cancelar
        </Button>
      </div>
    </div>
  </Modal>
);
