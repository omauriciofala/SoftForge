import React from "react";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { ProfileAddressSection } from "./ProfileAddressSection";
import { ProfileGeneralSection } from "./ProfileGeneralSection";
import { ProfileSecuritySection } from "./ProfileSecuritySection";

export { FEATURE_META, PROFILE_SUB_NAV } from "./meta";

type ProfileSectionKey = "dados" | "endereco" | "seguranca";

const PROFILE_SECTION_HEADERS: Record<
  ProfileSectionKey,
  { title: string; subtitle: string }
> = {
  dados: {
    title: "Perfil",
    subtitle: "Dados de exibição, foto de perfil e escala da sua sessão.",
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
  if (clean === "endereco" || clean === "address") return "endereco";
  if (clean === "seguranca" || clean === "security") return "seguranca";
  return "dados";
}

export const ProfileView: React.FC = () => {
  const { segments } = useRouter();
  const activeSection = resolveProfileSection(segments[1]);
  const header = PROFILE_SECTION_HEADERS[activeSection];

  return (
    <div>
      <PageHeader
        title={header.title}
        subtitle={header.subtitle}
        hideSliceSettings
      />

      {activeSection === "endereco" ? (
        <ProfileAddressSection />
      ) : activeSection === "seguranca" ? (
        <ProfileSecuritySection />
      ) : (
        <ProfileGeneralSection />
      )}
    </div>
  );
};

export default ProfileView;
