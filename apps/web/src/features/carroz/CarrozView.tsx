import React, { useState } from "react";
import { IconCar } from "@tabler/icons-react";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/data-table-card";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export { FEATURE_META } from "./meta";

export interface CarrozViewProps {
  forcedSection?: string;
  onSectionChange?: (section: string) => void;
  hideSliceSettings?: boolean;
}

export const CarrozView: React.FC<CarrozViewProps> = ({
  forcedSection,
  hideSliceSettings = false,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const [section] = useState(forcedSection || "estoque");

  return (
    <div className="space-y-4">
      <PageHeader
        title="Carroz"
        subtitle="Revendas de Veículos"
        sliceId="carroz"
        hideSliceSettings={hideSliceSettings}
      />
      <EmptyState
        icon={<IconCar size={24} />}
        title={`Painel Carroz (${section})`}
        description={`Workspace ativo: ${activeWorkspace?.name || "-"}`}
      />
    </div>
  );
};

export default CarrozView;
