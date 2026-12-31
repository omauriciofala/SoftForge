import { IconAddressBook } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_contatos",
  appId: "pessoas",
  slug: "contatos",
  aliases: ["pessoas-contatos"],
  label: "Contatos",
  icon: IconAddressBook,
  category: "core",
  order: 42,
  showInSidebar: true,
  mobileReady: true,
};
