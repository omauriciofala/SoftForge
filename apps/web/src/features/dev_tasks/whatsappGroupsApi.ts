import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface DevTaskWhatsAppGroup {
  id: string;
  workspace_id: string;
  instance_id: string;
  group_jid: string;
  group_name: string;
  assistant_id: string | null;
  is_active: boolean;
  notify_events: string[];
  allowed_sender_phones: string[];
  memory_window_size: number;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  instance_name?: string | null;
  instance_status?: string | null;
  instance_enable_agentic?: boolean | null;
  assistant_name?: string | null;
}

export interface DevTaskWhatsAppGroupCreateInput {
  instance_id: string;
  group_jid: string;
  group_name?: string | null;
  assistant_id?: string | null;
  is_active?: boolean;
  notify_events?: string[] | null;
  allowed_sender_phones?: string[];
  memory_window_size?: number;
}

export interface DevTaskWhatsAppGroupUpdateInput {
  instance_id?: string;
  group_jid?: string;
  group_name?: string | null;
  assistant_id?: string | null;
  clear_assistant?: boolean;
  is_active?: boolean;
  notify_events?: string[];
  allowed_sender_phones?: string[];
  memory_window_size?: number;
}

export interface DevTaskWhatsAppAvailableGroup {
  jid: string;
  name: string;
  description: string;
  participant_count: number;
  already_registered: boolean;
}

export interface DevTaskWhatsAppTestSendResponse {
  ok: boolean;
  external_message_id: string | null;
  status: string;
  detail: string;
}

export interface WhatsAppInstanceOption {
  id: string;
  name: string;
  phone_number?: string | null;
  status: string;
  is_active: boolean;
  enable_agentic?: boolean;
}

export interface AiAssistantOption {
  id: string;
  name: string;
  slug: string;
  is_default?: boolean;
  is_active?: boolean;
}

export interface DevTaskWhatsAppEventOption {
  key: string;
  label: string;
  description: string;
  defaultEnabled: boolean;
}

export const DEV_TASK_WA_DEFAULT_EVENTS = [
  "planned",
  "review",
  "blocked",
  "failed",
  "interview_question",
] as const;

export const DEV_TASK_WA_EVENT_OPTIONS: DevTaskWhatsAppEventOption[] = [
  {
    key: "planned",
    label: "3. Plano fechado",
    description: "Notifica quando o contrato técnico da tarefa está pronto para execução.",
    defaultEnabled: true,
  },
  {
    key: "review",
    label: "5. Homologação",
    description: "Notifica quando a entrega sobe para homologação.",
    defaultEnabled: true,
  },
  {
    key: "blocked",
    label: "Bloqueada ou Timeout",
    description: "Alerta quando uma tarefa trava ou atinge o limite do watchdog.",
    defaultEnabled: true,
  },
  {
    key: "failed",
    label: "Falha técnica",
    description: "Alerta imediatamente quando uma execução reporta erro.",
    defaultEnabled: true,
  },
  {
    key: "interview_question",
    label: "Pergunta aberta na entrevista",
    description: "Envia dúvidas pendentes da compilação para resposta direta no grupo.",
    defaultEnabled: true,
  },
  {
    key: "created",
    label: "1. Aberta (criação)",
    description: "Notifica quando uma nova tarefa-raiz é criada.",
    defaultEnabled: false,
  },
  {
    key: "interview",
    label: "2. Entrevista iniciada",
    description: "Notifica quando a tarefa entra na fase de entrevista.",
    defaultEnabled: false,
  },
  {
    key: "in_progress",
    label: "4. Em Execução",
    description: "Notifica quando um agente assume ou inicia sessão PTY.",
    defaultEnabled: false,
  },
  {
    key: "completed",
    label: "6. Concluída",
    description: "Notifica quando a homologação é aprovada.",
    defaultEnabled: false,
  },
  {
    key: "promoted",
    label: "Promovida em produção",
    description: "Notifica quando /sf-atualiza-prod promove a entrega.",
    defaultEnabled: false,
  },
  {
    key: "note",
    label: "Notas de progresso",
    description: "Replica notas manuais adicionadas às tarefas.",
    defaultEnabled: false,
  },
];

export const devTaskWhatsAppGroupsKeys = {
  all: (workspaceId: string) => ["dev-tasks", workspaceId, "whatsapp-groups"] as const,
  available: (workspaceId: string, instanceId: string) =>
    ["dev-tasks", workspaceId, "whatsapp-groups", "available", instanceId] as const,
  instances: (workspaceId: string) => ["whatsapp", workspaceId, "instances-for-agentic"] as const,
  assistants: (workspaceId: string) => ["ai-assistants", workspaceId, "for-agentic-wa"] as const,
};

export async function listDevTaskWhatsAppGroups(
  workspaceId: string
): Promise<DevTaskWhatsAppGroup[]> {
  const { data } = await AXIOS_INSTANCE.get<DevTaskWhatsAppGroup[]>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/whatsapp-groups`
  );
  return Array.isArray(data) ? data : [];
}

export async function listAvailableWhatsAppGroups(
  workspaceId: string,
  instanceId: string
): Promise<DevTaskWhatsAppAvailableGroup[]> {
  const { data } = await AXIOS_INSTANCE.get<DevTaskWhatsAppAvailableGroup[]>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/whatsapp-groups/available-groups`,
    { params: { instance_id: instanceId } }
  );
  return Array.isArray(data) ? data : [];
}

export async function listWhatsAppInstancesForAgentic(
  workspaceId: string
): Promise<WhatsAppInstanceOption[]> {
  const { data } = await AXIOS_INSTANCE.get<WhatsAppInstanceOption[]>(
    `/api/v1/workspaces/${workspaceId}/whatsapp/instances`
  );
  return Array.isArray(data) ? data : [];
}

export async function listAiAssistantsForAgentic(
  workspaceId: string
): Promise<AiAssistantOption[]> {
  const { data } = await AXIOS_INSTANCE.get<AiAssistantOption[]>(
    `/api/v1/workspaces/${workspaceId}/ai-assistants`,
    { params: { active_only: true } }
  );
  return Array.isArray(data) ? data : [];
}

export async function createDevTaskWhatsAppGroup(
  workspaceId: string,
  payload: DevTaskWhatsAppGroupCreateInput
): Promise<DevTaskWhatsAppGroup> {
  const { data } = await AXIOS_INSTANCE.post<DevTaskWhatsAppGroup>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/whatsapp-groups`,
    payload
  );
  return data;
}

export async function updateDevTaskWhatsAppGroup(
  workspaceId: string,
  groupId: string,
  payload: DevTaskWhatsAppGroupUpdateInput
): Promise<DevTaskWhatsAppGroup> {
  const { data } = await AXIOS_INSTANCE.patch<DevTaskWhatsAppGroup>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/whatsapp-groups/${groupId}`,
    payload
  );
  return data;
}

export async function deleteDevTaskWhatsAppGroup(
  workspaceId: string,
  groupId: string
): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/whatsapp-groups/${groupId}`
  );
}

export async function testDevTaskWhatsAppGroup(
  workspaceId: string,
  groupId: string,
  message?: string
): Promise<DevTaskWhatsAppTestSendResponse> {
  const { data } = await AXIOS_INSTANCE.post<DevTaskWhatsAppTestSendResponse>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks/whatsapp-groups/${groupId}/test`,
    message ? { message } : {}
  );
  return data;
}

export function useDevTaskWhatsAppGroups(workspaceId: string, enabled = true) {
  return useQuery({
    queryKey: devTaskWhatsAppGroupsKeys.all(workspaceId),
    queryFn: () => listDevTaskWhatsAppGroups(workspaceId),
    enabled: Boolean(workspaceId) && enabled,
  });
}

export function useAvailableWhatsAppGroups(
  workspaceId: string,
  instanceId: string,
  enabled = true
) {
  return useQuery({
    queryKey: devTaskWhatsAppGroupsKeys.available(workspaceId, instanceId),
    queryFn: () => listAvailableWhatsAppGroups(workspaceId, instanceId),
    enabled: Boolean(workspaceId) && Boolean(instanceId) && enabled,
  });
}

export function useWhatsAppInstancesForAgentic(workspaceId: string, enabled = true) {
  return useQuery({
    queryKey: devTaskWhatsAppGroupsKeys.instances(workspaceId),
    queryFn: () => listWhatsAppInstancesForAgentic(workspaceId),
    enabled: Boolean(workspaceId) && enabled,
  });
}

export function useAiAssistantsForAgentic(workspaceId: string, enabled = true) {
  return useQuery({
    queryKey: devTaskWhatsAppGroupsKeys.assistants(workspaceId),
    queryFn: () => listAiAssistantsForAgentic(workspaceId),
    enabled: Boolean(workspaceId) && enabled,
  });
}

export function useCreateDevTaskWhatsAppGroup(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: DevTaskWhatsAppGroupCreateInput) =>
      createDevTaskWhatsAppGroup(workspaceId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: devTaskWhatsAppGroupsKeys.all(workspaceId) });
    },
  });
}

export function useUpdateDevTaskWhatsAppGroup(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      groupId,
      payload,
    }: {
      groupId: string;
      payload: DevTaskWhatsAppGroupUpdateInput;
    }) => updateDevTaskWhatsAppGroup(workspaceId, groupId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: devTaskWhatsAppGroupsKeys.all(workspaceId) });
    },
  });
}

export function useDeleteDevTaskWhatsAppGroup(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (groupId: string) => deleteDevTaskWhatsAppGroup(workspaceId, groupId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: devTaskWhatsAppGroupsKeys.all(workspaceId) });
    },
  });
}

export function useTestDevTaskWhatsAppGroup(workspaceId: string) {
  return useMutation({
    mutationFn: ({ groupId, message }: { groupId: string; message?: string }) =>
      testDevTaskWhatsAppGroup(workspaceId, groupId, message),
  });
}
