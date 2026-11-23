import { AXIOS_INSTANCE } from "@/lib/api-client";

export type ProjectKind = "product" | "project" | "infra" | "library";
export type ProjectStatus = "active" | "paused" | "maintenance" | "archived";
export type ProjectAgentProfile =
  | "agy"
  | "claude"
  | "codex"
  | "opencode"
  | "hermes"
  | "host_bash";

export interface ProjectItem {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  kind: ProjectKind;
  status: ProjectStatus;
  description: string | null;
  domain: string | null;
  dev_path: string | null;
  prod_path: string | null;
  git_repo_url: string | null;
  stack: string | null;
  obsidian_path: string | null;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
  tasks_count: number;
  dev_tasks_count: number;
  dev_tasks_open_count: number;
  dev_tasks_by_stage: Record<string, number>;
}

export interface PaginatedProjectsResponse {
  items: ProjectItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface ProjectCreateInput {
  name: string;
  slug?: string | null;
  kind?: ProjectKind;
  status?: ProjectStatus;
  description?: string | null;
  domain?: string | null;
  dev_path?: string | null;
  prod_path?: string | null;
  git_repo_url?: string | null;
  stack?: string | null;
  obsidian_path?: string | null;
}

export interface ProjectUpdateInput extends Partial<ProjectCreateInput> {
  is_archived?: boolean;
}

export interface ProjectLinkedDevTask {
  id: string;
  task_number: number;
  code: string;
  formatted_number: string;
  slice_name: string;
  title: string;
  status: string;
  priority: string;
  task_type: string;
  assigned_agent: string | null;
  domain_target: string;
  updated_at: string;
}

export interface TerminalSessionLaunchResponse {
  id: string;
  profile: string;
  title: string;
  cwd: string;
}

export interface ListProjectsParams {
  search?: string;
  kind?: string;
  status?: string;
  includeArchived?: boolean;
  limit?: number;
  offset?: number;
}

export function extractApiErrorMessage(err: unknown, fallback: string): string {
  const apiErr = err as {
    response?: { data?: { message?: string; detail?: string } };
    message?: string;
  };
  return (
    apiErr.response?.data?.message ||
    apiErr.response?.data?.detail ||
    fallback
  );
}

export async function listProjects(
  workspaceId: string,
  params: ListProjectsParams = {}
): Promise<PaginatedProjectsResponse> {
  const query = new URLSearchParams();
  if (params.search?.trim()) query.set("search", params.search.trim());
  if (params.kind?.trim()) query.set("kind", params.kind.trim());
  if (params.status?.trim()) query.set("status", params.status.trim());
  if (params.includeArchived) query.set("include_archived", "true");
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));

  const res = await AXIOS_INSTANCE.get<PaginatedProjectsResponse | ProjectItem[]>(
    `/api/v1/workspaces/${workspaceId}/projects?${query.toString()}`
  );
  const raw = res.data as Partial<PaginatedProjectsResponse> | null;
  const items = Array.isArray(raw?.items) ? raw.items : [];
  return {
    items,
    total: typeof raw?.total === "number" ? raw.total : items.length,
    limit: typeof raw?.limit === "number" ? raw.limit : (params.limit ?? 50),
    offset: typeof raw?.offset === "number" ? raw.offset : (params.offset ?? 0),
  };
}

export async function getProject(workspaceId: string, projectId: string): Promise<ProjectItem> {
  const res = await AXIOS_INSTANCE.get<ProjectItem>(
    `/api/v1/workspaces/${workspaceId}/projects/${projectId}`
  );
  return res.data;
}

export async function createProject(
  workspaceId: string,
  payload: ProjectCreateInput
): Promise<ProjectItem> {
  const res = await AXIOS_INSTANCE.post<ProjectItem>(
    `/api/v1/workspaces/${workspaceId}/projects`,
    payload
  );
  return res.data;
}

export async function updateProject(
  workspaceId: string,
  projectId: string,
  payload: ProjectUpdateInput
): Promise<ProjectItem> {
  const res = await AXIOS_INSTANCE.patch<ProjectItem>(
    `/api/v1/workspaces/${workspaceId}/projects/${projectId}`,
    payload
  );
  return res.data;
}

export async function deleteProject(workspaceId: string, projectId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${workspaceId}/projects/${projectId}`);
}

export async function listProjectDevTasks(
  workspaceId: string,
  projectId: string
): Promise<{ items: ProjectLinkedDevTask[]; total: number }> {
  const res = await AXIOS_INSTANCE.get<{ items?: ProjectLinkedDevTask[]; total?: number }>(
    `/api/v1/workspaces/${workspaceId}/dev-tasks?project_id=${encodeURIComponent(projectId)}&limit=10&root_only=true`
  );
  const items = Array.isArray(res.data?.items) ? res.data.items : [];
  return {
    items,
    total: typeof res.data?.total === "number" ? res.data.total : items.length,
  };
}

const AGENT_ROUTE_BY_PROFILE: Record<ProjectAgentProfile, string> = {
  agy: "agy",
  claude: "claude",
  codex: "codex",
  opencode: "opencode",
  hermes: "hermes",
  host_bash: "console",
};

export async function launchProjectAgentSession(
  workspaceId: string,
  profile: ProjectAgentProfile,
  devPath: string
): Promise<{ sessionId: string; route: string }> {
  const res = await AXIOS_INSTANCE.post<TerminalSessionLaunchResponse>(
    `/api/v1/workspaces/${workspaceId}/terminal/sessions`,
    {
      profile,
      cwd: devPath,
      cols: 120,
      rows: 34,
      skip_permissions: true,
    }
  );
  const sessionId = res.data.id;
  const routeSegment = AGENT_ROUTE_BY_PROFILE[profile] || profile;
  return {
    sessionId,
    route: `/ia/${routeSegment}?session=${encodeURIComponent(sessionId)}`,
  };
}
