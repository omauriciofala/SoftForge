import React from "react";
import { useQuery } from "@tanstack/react-query";
import { IconChevronRight, IconFolder } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import type {
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";
import { fetchWorkspaceProjects, solicitacoesKeys } from "./solicitacoesApi";

export const DEFAULT_PROJECT_PARAM = "default_project_id";
const MODAL_KEY = "solicitacoes_default_project";

function useProjects(workspaceId: string) {
  return useQuery({
    queryKey: solicitacoesKeys.projects(workspaceId),
    queryFn: () => fetchWorkspaceProjects(workspaceId),
    enabled: Boolean(workspaceId),
  });
}

const DefaultProjectCard: React.FC<{ ctx: SliceSettingsRenderContext }> = ({ ctx }) => {
  const { data: projects = [] } = useProjects(ctx.workspaceId);
  const current = projects.find((p) => p.id === ctx.customParams[DEFAULT_PROJECT_PARAM]);

  return (
    <button
      type="button"
      onClick={() => ctx.openCustomModal(MODAL_KEY)}
      data-testid="drawer-open-default-project-btn"
      className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
          <IconFolder size={16} />
        </div>
        <div className="min-w-0">
          <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
            Projeto padrão
          </div>
          <p className="text-[11px] text-muted-foreground truncate">
            {current ? current.name : "Nenhum"}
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

const DefaultProjectModal: React.FC<{ ctx: SliceSettingsRenderContext }> = ({ ctx }) => {
  const { data: projects = [] } = useProjects(ctx.workspaceId);
  const value: string = ctx.customParams[DEFAULT_PROJECT_PARAM] ?? "";
  const setValue = (next: string) =>
    ctx.setCustomParams((prev) => ({ ...prev, [DEFAULT_PROJECT_PARAM]: next || null }));

  return (
    <Modal
      open={true}
      onClose={ctx.closeModal}
      title="Projeto padrão"
      icon={<IconFolder size={16} />}
      size="sm"
      footer={
        <div className="flex items-center justify-end gap-2 w-full">
          <Button variant="outline" onClick={ctx.closeModal}>
            Cancelar
          </Button>
          <Button
            onClick={() => void ctx.persistSettingsAndCloseModal("Projeto padrão salvo.")}
            disabled={ctx.saving}
          >
            {ctx.saving ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <SearchableSelect
        value={value}
        onChange={setValue}
        options={[
          { value: "", label: "Nenhum" },
          ...projects.map((p) => ({
            value: p.id,
            label: p.domain ? `${p.name} (${p.domain})` : p.name,
          })),
        ]}
        placeholder="Nenhum"
      />
    </Modal>
  );
};

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["solicitacoes"],
  renderAuxCards: (ctx) => <DefaultProjectCard ctx={ctx} />,
  renderCustomModal: (ctx) =>
    ctx.activeCustomModalKey === MODAL_KEY ? <DefaultProjectModal ctx={ctx} /> : null,
};
