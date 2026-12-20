import React, { useEffect, useState } from "react";
import { IconBrandWhatsapp, IconPhoneCall, IconPhoneOff, IconSettings, IconWifi } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import type {
  WhatsAppInstance,
  WhatsAppInstanceSettings,
  WhatsAppReadReceiptMode,
} from "../types";

export const DEFAULT_REJECT_CALLS_MESSAGE =
  "Olá! Este canal não recebe chamadas de voz ou vídeo. Por favor, envie uma mensagem de texto ou áudio.";

export const DEFAULT_INSTANCE_SETTINGS: WhatsAppInstanceSettings = {
  read_receipt_mode: "on_view",
  view_read_delay_seconds: 3,
  auto_read_delay_seconds: 5,
  reject_calls: false,
  reject_calls_message: DEFAULT_REJECT_CALLS_MESSAGE,
  enable_voice_calls: false,
  auto_view_status: false,
  always_online: false,
  sync_phone_read: true,
  ignore_groups: false,
};

const READ_MODE_OPTIONS: SearchableOption[] = [
  {
    value: "on_view",
    label: "Ao visualizar no Inbox + responder/encerrar (Padrão)",
  },
  {
    value: "auto_delay",
    label: "Automático após receber a mensagem (mesmo sem abrir)",
  },
  {
    value: "on_reply_or_close",
    label: "Somente ao responder ou encerrar no Inbox",
  },
  {
    value: "never_on_phone",
    label: "Nunca confirmar leitura no celular (manter balão verde)",
  },
];

const VIEW_DELAY_OPTIONS: SearchableOption[] = [
  { value: "0", label: "Imediato (0 segundos)" },
  { value: "3", label: "3 segundos (Padrão)" },
  { value: "5", label: "5 segundos" },
  { value: "10", label: "10 segundos" },
  { value: "30", label: "30 segundos" },
];

const AUTO_DELAY_OPTIONS: SearchableOption[] = [
  { value: "0", label: "Imediato (0 segundos)" },
  { value: "5", label: "5 segundos" },
  { value: "15", label: "15 segundos" },
  { value: "30", label: "30 segundos" },
  { value: "60", label: "1 minuto" },
  { value: "300", label: "5 minutos" },
];

export interface WhatsAppInstanceSettingsModalProps {
  open: boolean;
  workspaceId: string;
  instance: WhatsAppInstance | null;
  onClose: () => void;
  onSaved: (updated: WhatsAppInstance) => void;
}

export const WhatsAppInstanceSettingsModal: React.FC<
  WhatsAppInstanceSettingsModalProps
> = ({ open, workspaceId, instance, onClose, onSaved }) => {
  const [name, setName] = useState("");
  const [settings, setSettings] = useState<WhatsAppInstanceSettings>(
    DEFAULT_INSTANCE_SETTINGS
  );
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !instance) return;
    setName(instance.name || "");
    const raw = instance.settings;
    setSettings({
      ...DEFAULT_INSTANCE_SETTINGS,
      ...(raw || {}),
      reject_calls_message:
        raw?.reject_calls_message?.trim() || DEFAULT_REJECT_CALLS_MESSAGE,
    });
    setErrorMessage(null);
  }, [open, instance]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!instance || !workspaceId || !name.trim()) return;
    setSaving(true);
    setErrorMessage(null);
    try {
      const payload = {
        name: name.trim(),
        settings: {
          ...settings,
          reject_calls_message:
            settings.reject_calls_message.trim() || DEFAULT_REJECT_CALLS_MESSAGE,
        },
      };
      const res = await AXIOS_INSTANCE.patch<WhatsAppInstance>(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}`,
        payload
      );
      onSaved(res.data);
      window.dispatchEvent(new CustomEvent("softforge:whatsapp-settings-updated"));
      onClose();
    } catch (err: unknown) {
      const apiErr = err as {
        response?: { data?: { message?: string } };
        message?: string;
      };
      setErrorMessage(
        apiErr.response?.data?.message ||
          apiErr.message ||
          "Não foi possível salvar as configurações da conexão."
      );
    } finally {
      setSaving(false);
    }
  };

  const phoneLabel = instance?.phone_number
    ? `+${instance.phone_number}`
    : instance?.jid || "Sessão não pareada";

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      icon={<IconSettings size={18} />}
      title="Configurar Conexão WhatsApp"
      subtitle={
        instance
          ? `${instance.name} · ${phoneLabel}`
          : "Comportamento da sessão no celular e no Inbox"
      }
      footer={
        <div className="flex w-full items-center justify-end gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onClose}>
            Cancelar
          </Button>
          <Button
            type="submit"
            form="wa-instance-settings-form"
            size="sm"
            disabled={saving || !name.trim()}
          >
            {saving ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <form
        id="wa-instance-settings-form"
        onSubmit={handleSave}
        className="space-y-5"
      >
        {errorMessage ? (
          <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {errorMessage}
          </div>
        ) : null}

        <div className="space-y-1">
          <label className="text-xs font-medium text-foreground">
            Nome da Conexão *
          </label>
          <ClearableInput
            value={name}
            onChange={(e) => setName(e.target.value)}
            onClear={() => setName("")}
            placeholder="Ex: M&M Representações"
            required
          />
        </div>

        <section className="space-y-3 rounded-lg border border-border bg-muted/20 p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
            <IconBrandWhatsapp size={15} className="text-emerald-600" />
            <span>Confirmação de Leitura &amp; Balão Verde no Celular</span>
          </div>

          <div className="space-y-1">
            <label className="text-[11px] font-medium text-muted-foreground">
              Quando marcar mensagens como lidas (Inbox + celular)
            </label>
            <SearchableSelect
              options={READ_MODE_OPTIONS}
              value={settings.read_receipt_mode}
              onChange={(val) =>
                setSettings((prev) => ({
                  ...prev,
                  read_receipt_mode: val as WhatsAppReadReceiptMode,
                }))
              }
              placeholder="Selecione o modo de leitura"
              searchPlaceholder="Filtrar modo..."
            />
          </div>

          {settings.read_receipt_mode === "on_view" ? (
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">
                Tempo com a conversa aberta no /crm/inbox antes de confirmar leitura
              </label>
              <SearchableSelect
                options={VIEW_DELAY_OPTIONS}
                value={String(settings.view_read_delay_seconds)}
                onChange={(val) =>
                  setSettings((prev) => ({
                    ...prev,
                    view_read_delay_seconds: Number(val) || 0,
                  }))
                }
                placeholder="Escolha o tempo..."
              />
            </div>
          ) : null}

          {settings.read_receipt_mode === "auto_delay" ? (
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-muted-foreground">
                Atraso automático após o recebimento da mensagem
              </label>
              <SearchableSelect
                options={AUTO_DELAY_OPTIONS}
                value={String(settings.auto_read_delay_seconds)}
                onChange={(val) =>
                  setSettings((prev) => ({
                    ...prev,
                    auto_read_delay_seconds: Number(val) || 0,
                  }))
                }
                placeholder="Escolha o atraso..."
              />
            </div>
          ) : null}

          <div className="flex items-start justify-between gap-3 pt-1">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-foreground">
                Espelhar leitura feita no celular para o /crm/inbox
              </div>
              <div className="text-[11px] text-muted-foreground">
                Quando você abrir a conversa diretamente no telefone, o contador do SoftForge zera automaticamente.
              </div>
            </div>
            <Switch
              size="sm"
              checked={settings.sync_phone_read}
              onCheckedChange={(val) =>
                setSettings((prev) => ({ ...prev, sync_phone_read: val }))
              }
              aria-label="Espelhar leitura feita no celular para o /crm/inbox"
            />
          </div>
        </section>

        <section className="space-y-3 rounded-lg border border-border bg-muted/20 p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
            <IconPhoneOff size={15} className="text-rose-600" />
            <span>Chamadas de Voz e Vídeo</span>
          </div>

          <div className="flex items-start justify-between gap-3">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-foreground">
                Recusar chamadas de voz e vídeo automaticamente
              </div>
              <div className="text-[11px] text-muted-foreground">
                Desligado deixa o aparelho tocar normalmente. Toda tentativa de chamada é registrada no feed do /crm/inbox.
              </div>
            </div>
            <Switch
              size="sm"
              checked={settings.reject_calls}
              onCheckedChange={(val) =>
                setSettings((prev) => ({
                  ...prev,
                  reject_calls: val,
                  enable_voice_calls: val ? false : prev.enable_voice_calls,
                }))
              }
              aria-label="Recusar chamadas de voz e vídeo automaticamente"
            />
          </div>

          {settings.reject_calls ? (
            <div className="space-y-1 pt-1">
              <label className="text-[11px] font-medium text-muted-foreground">
                Mensagem automática enviada após recusar chamada (opcional)
              </label>
              <textarea
                rows={2}
                value={settings.reject_calls_message}
                onChange={(e) =>
                  setSettings((prev) => ({
                    ...prev,
                    reject_calls_message: e.target.value,
                  }))
                }
                placeholder="Deixe vazio para apenas recusar sem enviar resposta automática."
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground shadow-2xs placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
              />
            </div>
          ) : null}

          <div className="border-t border-border pt-3 flex items-start justify-between gap-3">
            <div className="space-y-0.5">
              <div className="flex items-center gap-1.5 text-xs font-medium text-foreground">
                <IconPhoneCall size={14} className="text-primary" stroke={1.75} />
                <span>Habilitar chamadas de voz 1:1 no App Conversas (WebRTC)</span>
              </div>
              <div className="text-[11px] text-muted-foreground">
                Permite fazer e atender ligações de voz pelo navegador usando esta mesma sessão (sem novo QR Code).
              </div>
            </div>
            <Switch
              size="sm"
              checked={Boolean(settings.enable_voice_calls)}
              onCheckedChange={(val) =>
                setSettings((prev) => ({
                  ...prev,
                  enable_voice_calls: val,
                  reject_calls: val ? false : prev.reject_calls,
                }))
              }
              aria-label="Habilitar chamadas de voz 1:1 no App Conversas (WebRTC)"
            />
          </div>

          {settings.enable_voice_calls ? (
            <div className="rounded-md border border-amber-500/40 bg-amber-500/10 p-2.5 text-[11px] text-foreground">
              <strong>Aviso operacional:</strong> mantenha no máximo{" "}
              <strong>2 outros aparelhos vinculados</strong> além do SoftForge (em contas WhatsApp
              Business com 4 aparelhos, ligações podem tocar só no celular) e{" "}
              <strong>evite discagem fria ou em massa</strong> para proteger o número.
            </div>
          ) : null}
        </section>

        <section className="space-y-3 rounded-lg border border-border bg-muted/20 p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
            <IconWifi size={15} className="text-primary" />
            <span>Status, Presença Online &amp; Grupos</span>
          </div>

          <div className="flex items-start justify-between gap-3">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-foreground">
                Visualizar Status dos contatos automaticamente
              </div>
              <div className="text-[11px] text-muted-foreground">
                Confirma visualização nos Stories/Status postados pelos seus contatos.
              </div>
            </div>
            <Switch
              size="sm"
              checked={settings.auto_view_status}
              onCheckedChange={(val) =>
                setSettings((prev) => ({ ...prev, auto_view_status: val }))
              }
              aria-label="Visualizar Status dos contatos automaticamente"
            />
          </div>

          <div className="flex items-start justify-between gap-3">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-foreground">
                Sempre Online 24h
              </div>
              <div className="text-[11px] text-muted-foreground">
                Desligado preserva notificações normais no celular quando o gateway está ocioso.
              </div>
            </div>
            <Switch
              size="sm"
              checked={settings.always_online}
              onCheckedChange={(val) =>
                setSettings((prev) => ({ ...prev, always_online: val }))
              }
              aria-label="Sempre Online 24h"
            />
          </div>

          <div className="flex items-start justify-between gap-3">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-foreground">
                Ignorar mensagens de grupos (@g.us)
              </div>
              <div className="text-[11px] text-muted-foreground">
                Não ingere nem dispara webhooks para mensagens recebidas em grupos nesta conexão.
              </div>
            </div>
            <Switch
              size="sm"
              checked={settings.ignore_groups}
              onCheckedChange={(val) =>
                setSettings((prev) => ({ ...prev, ignore_groups: val }))
              }
              aria-label="Ignorar mensagens de grupos"
            />
          </div>
        </section>
      </form>
    </Modal>
  );
};
