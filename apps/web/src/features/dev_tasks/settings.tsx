import React, { useEffect, useState } from "react";
import { IconBrandWhatsapp, IconChevronRight } from "@tabler/icons-react";
import { DevTaskWhatsAppGroupsModal } from "@/features/dev_tasks/components/DevTaskWhatsAppGroupsModal";
import { listDevTaskWhatsAppGroups } from "@/features/dev_tasks/whatsappGroupsApi";
import type {
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";

const DevTaskWhatsAppGroupsDrawerCard: React.FC<{ ctx: SliceSettingsRenderContext }> = ({
  ctx,
}) => {
  const [activeCount, setActiveCount] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    listDevTaskWhatsAppGroups(ctx.workspaceId)
      .then((items) => {
        if (!cancelled) {
          setActiveCount(items.filter((g) => g.is_active).length);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setActiveCount(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [ctx.workspaceId, ctx.activeCustomModalKey]);

  return (
    <button
      type="button"
      onClick={() => ctx.openCustomModal("dev_task_whatsapp_groups")}
      data-testid="drawer-open-wa-groups-btn"
      className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
          <IconBrandWhatsapp size={16} />
        </div>
        <div className="min-w-0">
          <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
            Grupos WhatsApp (Agêntico)
          </div>
          <p className="text-[11px] text-muted-foreground truncate">
            {activeCount === null
              ? "Notificações proativas e comandos por linguagem natural"
              : `${activeCount} grupo(s) ativo(s) para notificações e comandos`}
          </p>
        </div>
      </div>
      <IconChevronRight
        size={15}
        className="text-muted-foreground group-hover:text-primary shrink-0"
      />
    </button>
  );
};

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["dev_tasks"],
  paramPresets: [
    {
      key: "require_verification_command",
      label: "Exigir Comando de Verificação (Guardrail)",
      description: "Exige comando verify.py/pytest antes de concluir tarefas de agentes.",
      type: "boolean",
      defaultValue: true,
    },
    {
      key: "auto_dispatch_enabled",
      label: "Despacho Automático via PTY (Kill Switch)",
      description:
        "Permite disparar agentes no PTY DEV automaticamente quando uma tarefa com auto_execute=true entra em 3. Plano.",
      type: "boolean",
      defaultValue: true,
    },
    {
      key: "auto_dispatch_default_timeout_minutes",
      label: "Timeout Padrão do Watchdog (minutos)",
      description:
        "Tempo máximo (5 a 240 min) antes que uma tarefa autônoma sem conclusão seja movida para Bloqueada.",
      type: "number",
      defaultValue: 30,
    },
  ],
  renderAuxCards: (ctx) => {
    if (ctx.userRole !== "owner" && ctx.userRole !== "admin") {
      return null;
    }
    return <DevTaskWhatsAppGroupsDrawerCard ctx={ctx} />;
  },
  renderCustomModal: (ctx) => {
    if (ctx.activeCustomModalKey !== "dev_task_whatsapp_groups") {
      return null;
    }
    return (
      <DevTaskWhatsAppGroupsModal
        open={true}
        onClose={ctx.closeModal}
        workspaceId={ctx.workspaceId}
        workspaceName={ctx.workspaceName}
      />
    );
  },
};
