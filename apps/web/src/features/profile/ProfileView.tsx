import React from "react";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ProfileAddressSection } from "./ProfileAddressSection";
import { ProfileCompanySection } from "./ProfileCompanySection";
import { ProfileFeedSection } from "./ProfileFeedSection";
import { ProfileGeneralSection } from "./ProfileGeneralSection";
import { ProfileSecuritySection } from "./ProfileSecuritySection";

export { FEATURE_META } from "./meta";

type ProfileSectionKey = "dados" | "feed" | "endereco" | "seguranca";

const PROFILE_SECTION_HEADERS: Record<
  ProfileSectionKey,
  { title: string; subtitle: string }
> = {
  dados: {
    title: "Perfil",
    subtitle: "Dados de exibição, cargo, bio, foto de perfil e escala da sua sessão.",
  },
  feed: {
    title: "Meu Feed",
    subtitle: "Suas publicações, imagens e atividades recentes neste workspace.",
  },
  endereco: {
    title: "Endereço",
    subtitle: "Endereço vinculado ao seu cadastro em Pessoas neste workspace.",
  },
  seguranca: {
    title: "Segurança",
    subtitle: "Senha de acesso, contas conectadas e sessões ativas.",
  },
};

function resolveProfileSection(subSegment?: string): ProfileSectionKey {
  const clean = (subSegment || "").trim().toLowerCase();
  if (clean === "feed" || clean === "meu-feed" || clean === "timeline") return "feed";
  if (clean === "endereco" || clean === "address") return "endereco";
  if (clean === "seguranca" || clean === "security") return "seguranca";
  return "dados";
}

export const ProfileView: React.FC = () => {
  const { segments } = useRouter();
  const { activeWorkspace } = useWorkspaces();
  const canManageCompany =
    activeWorkspace?.role === "owner" || activeWorkspace?.role === "admin";
  const targetSegment =
    segments[0]?.toLowerCase() === "conta" ? segments[1] : segments[1] || segments[0];
  const activeSection = resolveProfileSection(targetSegment);
  const header = PROFILE_SECTION_HEADERS[activeSection];
  const subtitle =
    activeSection === "dados" && canManageCompany
      ? "Dados pessoais, escala da sessão e identidade da empresa."
      : header.subtitle;

  return (
    <div>
      <PageHeader
        title={header.title}
        subtitle={subtitle}
        hideSliceSettings
      />

      {activeSection === "feed" ? (
        <ProfileFeedSection />
      ) : activeSection === "endereco" ? (
        <ProfileAddressSection />
      ) : activeSection === "seguranca" ? (
        <ProfileSecuritySection />
      ) : (
        <div className="space-y-6">
          <ProfileGeneralSection />
          {canManageCompany && <ProfileCompanySection />}
        </div>
      )}
    </div>
  );
};

export default ProfileView;
