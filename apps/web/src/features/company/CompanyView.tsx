import React from "react";
import { PageHeader } from "@/components/ui/page-header";
import { ProfileCompanySection } from "@/features/profile/ProfileCompanySection";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export { FEATURE_META } from "./meta";

export const CompanyView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const canManageCompany =
    activeWorkspace?.role === "owner" || activeWorkspace?.role === "admin";

  return (
    <div>
      <PageHeader
        title="Empresa"
        subtitle="Dados institucionais, logotipo e canais do Tenant."
        hideSliceSettings
      />
      <ProfileCompanySection readOnly={!canManageCompany} />
    </div>
  );
};

export default CompanyView;
