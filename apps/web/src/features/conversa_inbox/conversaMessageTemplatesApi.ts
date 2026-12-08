import { useMutation, useQuery } from "@tanstack/react-query";
import * as AuthModule from "@/features/auth/AuthContext";
import { useSafeQueryClient } from "@/features/conversa_favorites/conversaFavoritesApi";
import * as WorkspaceModule from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export function useSafeActiveWorkspaceName(): string {
  try {
    const readRequired = (WorkspaceModule as Record<string, unknown>).useWorkspaces as
      | (() => { activeWorkspace?: { name?: string | null } | null } | undefined)
      | undefined;
    if (typeof readRequired === "function") {
      return readRequired()?.activeWorkspace?.name || "";
    }
  } catch {
    // Sem WorkspaceProvider ou mock parcial em testes unitários isolados
  }
  return "";
}

export function useSafeCurrentAgentName(): string {
  try {
    const readRequired = (AuthModule as Record<string, unknown>).useAuth as
      | (() => { user?: { full_name?: string | null } | null } | undefined)
      | undefined;
    if (typeof readRequired === "function") {
      return readRequired()?.user?.full_name || "";
    }
  } catch {
    // Sem AuthProvider ou mock parcial em testes unitários isolados
  }
  return "";
}

export type ConversaMessageTemplateCategory = "system" | "custom";

export interface ConversaMessageTemplate {
  id: string;
  workspace_id: string;
  key: string;
  title: string;
  description?: string | null;
  category: ConversaMessageTemplateCategory;
  shortcut?: string | null;
  body: string;
  default_body?: string | null;
  required_variables: string[];
  available_variables: string[];
  is_system: boolean;
  is_active: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface ConversaMessageTemplateCreatePayload {
  title: string;
  description?: string | null;
  shortcut?: string | null;
  body: string;
  is_active?: boolean;
  sort_order?: number;
}

export interface ConversaMessageTemplateUpdatePayload {
  title?: string;
  description?: string | null;
  shortcut?: string | null;
  body?: string;
  is_active?: boolean;
  sort_order?: number;
}

export interface MessageTemplateRenderVars {
  link?: string | null;
  nome_contato?: string | null;
  primeiro_nome?: string | null;
  validade?: string | null;
  empresa?: string | null;
  atendente?: string | null;
}

export const AUTO_CADASTRO_TEMPLATE_KEY = "auto_cadastro_link";
export const DEFAULT_AUTO_CADASTRO_TEMPLATE_BODY =
  "Olá! Para completar ou atualizar seu cadastro, acesse o link: {{link}}";

export interface TemplateVariableMeta {
  key: keyof MessageTemplateRenderVars;
  label: string;
  example: string;
}

export const TEMPLATE_VARIABLE_CATALOG: Record<
  keyof MessageTemplateRenderVars,
  TemplateVariableMeta
> = {
  link: {
    key: "link",
    label: "Link gerado",
    example: "https://softforge.redepronta.com/c/8eXTWeKN9I",
  },
  nome_contato: {
    key: "nome_contato",
    label: "Nome do contato",
    example: "Maria Silva",
  },
  primeiro_nome: {
    key: "primeiro_nome",
    label: "Primeiro nome",
    example: "Maria",
  },
  validade: {
    key: "validade",
    label: "Validade do link",
    example: "24 horas",
  },
  empresa: {
    key: "empresa",
    label: "Nome do workspace",
    example: "RedePronta",
  },
  atendente: {
    key: "atendente",
    label: "Nome do atendente",
    example: "Atendente",
  },
};

export const DEFAULT_CUSTOM_AVAILABLE_VARIABLES: (keyof MessageTemplateRenderVars)[] = [
  "nome_contato",
  "primeiro_nome",
  "empresa",
  "atendente",
];

export const DEFAULT_AUTO_CADASTRO_AVAILABLE_VARIABLES: (keyof MessageTemplateRenderVars)[] = [
  "link",
  "nome_contato",
  "primeiro_nome",
  "validade",
  "empresa",
  "atendente",
];

export function formatInviteValidityLabel(hours: number): string {
  if (hours === 168) return "7 dias";
  if (hours === 1) return "1 hora";
  return `${hours} horas`;
}

export function extractCleanContactNames(rawName: string | null | undefined): {
  fullName: string;
  firstName: string;
} {
  const cleaned = (rawName || "").trim();
  if (!cleaned || cleaned === "~" || cleaned === "-" || cleaned === "Contato") {
    return { fullName: "", firstName: "" };
  }
  const withoutJid = cleaned.replace(/@(s\.whatsapp\.net|lid|c\.us|g\.us)$/i, "").trim();
  if (!/[a-zA-ZÀ-ÿ]/.test(withoutJid)) {
    return { fullName: "", firstName: "" };
  }
  const parts = withoutJid.split(/\s+/).filter(Boolean);
  return {
    fullName: withoutJid,
    firstName: parts[0] || "",
  };
}

export function renderMessageTemplate(
  body: string,
  vars: MessageTemplateRenderVars
): string {
  const rawNomeContato = (vars.nome_contato || "").trim();
  const explicitPrimeiroNome = (vars.primeiro_nome || "").trim();
  const derivedPrimeiroNome =
    explicitPrimeiroNome || (rawNomeContato ? rawNomeContato.split(/\s+/)[0] || "" : "");

  const replacements: Record<string, string> = {
    link: (vars.link || "").trim(),
    nome_contato: rawNomeContato,
    primeiro_nome: derivedPrimeiroNome,
    validade: (vars.validade || "").trim(),
    empresa: (vars.empresa || "").trim(),
    atendente: (vars.atendente || "").trim(),
  };

  const replaced = body.replace(
    /\{\{\s*(link|nome_contato|primeiro_nome|validade|empresa|atendente)\s*\}\}/g,
    (_full, key: string) => replacements[key] ?? ""
  );

  // Preserva quebras de linha e limpa espaços duplos ou pontuação órfã quando alguma variável veio vazia
  return replaced
    .split("\n")
    .map((line) =>
      line
        .replace(/ {2,}/g, " ")
        .replace(/\s+([!?,.;:])/g, "$1")
        .replace(/,\s*!/g, "!")
        .replace(/^\s+/, (m) => (line.startsWith(" ") ? "" : m))
        .trimEnd()
    )
    .join("\n")
    .trim();
}

export function isValidMessageTemplate(item: unknown): item is ConversaMessageTemplate {
  if (!item || typeof item !== "object") return false;
  const candidate = item as Record<string, unknown>;
  return (
    typeof candidate.id === "string" &&
    typeof candidate.key === "string" &&
    typeof candidate.title === "string" &&
    typeof candidate.body === "string"
  );
}

export function resolveAutoCadastroTemplateBody(
  templates: ConversaMessageTemplate[] | undefined
): string {
  if (!Array.isArray(templates)) return DEFAULT_AUTO_CADASTRO_TEMPLATE_BODY;
  const found = templates.find((t) => t.key === AUTO_CADASTRO_TEMPLATE_KEY);
  return found?.body?.trim() ? found.body : DEFAULT_AUTO_CADASTRO_TEMPLATE_BODY;
}

export const conversaMessageTemplatesKeys = {
  all: (workspaceId: string) => ["conversa-message-templates", workspaceId] as const,
  list: (
    workspaceId: string,
    params?: { category?: string; onlyActive?: boolean; q?: string }
  ) => ["conversa-message-templates", workspaceId, "list", params ?? {}] as const,
};

export async function fetchConversaMessageTemplates(
  workspaceId: string
): Promise<ConversaMessageTemplate[]> {
  const { data } = await AXIOS_INSTANCE.get<ConversaMessageTemplate[]>(
    `/api/v1/workspaces/${workspaceId}/conversa/message-templates`
  );
  return Array.isArray(data) ? data.filter(isValidMessageTemplate) : [];
}

export async function createConversaMessageTemplate(
  workspaceId: string,
  payload: ConversaMessageTemplateCreatePayload
): Promise<ConversaMessageTemplate> {
  const { data } = await AXIOS_INSTANCE.post<ConversaMessageTemplate>(
    `/api/v1/workspaces/${workspaceId}/conversa/message-templates`,
    payload
  );
  return data;
}

export async function updateConversaMessageTemplate(
  workspaceId: string,
  templateId: string,
  payload: ConversaMessageTemplateUpdatePayload
): Promise<ConversaMessageTemplate> {
  const { data } = await AXIOS_INSTANCE.patch<ConversaMessageTemplate>(
    `/api/v1/workspaces/${workspaceId}/conversa/message-templates/${templateId}`,
    payload
  );
  return data;
}

export async function resetConversaMessageTemplate(
  workspaceId: string,
  templateId: string
): Promise<ConversaMessageTemplate> {
  const { data } = await AXIOS_INSTANCE.post<ConversaMessageTemplate>(
    `/api/v1/workspaces/${workspaceId}/conversa/message-templates/${templateId}/reset`
  );
  return data;
}

export async function deleteConversaMessageTemplate(
  workspaceId: string,
  templateId: string
): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${workspaceId}/conversa/message-templates/${templateId}`
  );
}

export function useConversaMessageTemplates(
  workspaceId: string | undefined,
  enabled = true
) {
  const queryClient = useSafeQueryClient();
  return useQuery(
    {
      queryKey: conversaMessageTemplatesKeys.list(workspaceId ?? ""),
      queryFn: () => fetchConversaMessageTemplates(workspaceId!),
      enabled: Boolean(workspaceId) && enabled,
      staleTime: 60_000,
      retry: false,
    },
    queryClient
  );
}

export function useCreateMessageTemplate(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: (payload: ConversaMessageTemplateCreatePayload) =>
        createConversaMessageTemplate(workspaceId, payload),
      onSuccess: (created) => {
        queryClient.setQueryData<ConversaMessageTemplate[]>(
          conversaMessageTemplatesKeys.list(workspaceId),
          (prev) => (Array.isArray(prev) ? [...prev, created] : [created])
        );
        void queryClient.invalidateQueries({
          queryKey: conversaMessageTemplatesKeys.all(workspaceId),
        });
      },
    },
    queryClient
  );
}

export function useUpdateMessageTemplate(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: ({
        templateId,
        payload,
      }: {
        templateId: string;
        payload: ConversaMessageTemplateUpdatePayload;
      }) => updateConversaMessageTemplate(workspaceId, templateId, payload),
      onSuccess: (updated) => {
        queryClient.setQueryData<ConversaMessageTemplate[]>(
          conversaMessageTemplatesKeys.list(workspaceId),
          (prev) =>
            Array.isArray(prev)
              ? prev.map((item) => (item.id === updated.id ? updated : item))
              : [updated]
        );
        void queryClient.invalidateQueries({
          queryKey: conversaMessageTemplatesKeys.all(workspaceId),
        });
      },
    },
    queryClient
  );
}

export function useResetMessageTemplate(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: (templateId: string) =>
        resetConversaMessageTemplate(workspaceId, templateId),
      onSuccess: (restored) => {
        queryClient.setQueryData<ConversaMessageTemplate[]>(
          conversaMessageTemplatesKeys.list(workspaceId),
          (prev) =>
            Array.isArray(prev)
              ? prev.map((item) => (item.id === restored.id ? restored : item))
              : [restored]
        );
        void queryClient.invalidateQueries({
          queryKey: conversaMessageTemplatesKeys.all(workspaceId),
        });
      },
    },
    queryClient
  );
}

export function useDeleteMessageTemplate(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: (templateId: string) =>
        deleteConversaMessageTemplate(workspaceId, templateId),
      onSuccess: (_data, templateId) => {
        queryClient.setQueryData<ConversaMessageTemplate[]>(
          conversaMessageTemplatesKeys.list(workspaceId),
          (prev) =>
            Array.isArray(prev) ? prev.filter((item) => item.id !== templateId) : []
        );
        void queryClient.invalidateQueries({
          queryKey: conversaMessageTemplatesKeys.all(workspaceId),
        });
      },
    },
    queryClient
  );
}
