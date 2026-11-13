---
name: tanstack-query-expert
description: "Expert em TanStack Query v5 e Clientes HTTP por Fatia no SoftForge (Vite SPA). Módulos *Api.ts tipados sobre @/lib/api-client, Query Key Factories por workspace/fatia, mutações com Optimistic Updates e invalidação cirúrgica de cache."
risk: safe
source: softforge-curated
date_added: "2026-10-11"
---

# TanStack Query v5 & Slice API Clients (SoftForge)

Guia oficial de comunicação HTTP, cache e estado assíncrono no frontend do SoftForge (**Vite 5 + React 18 SPA + TanStack Query v5 + `@/lib/api-client`**).

---

## 1. Princípios Inegociáveis

1. **Clientes HTTP Tipados por Fatia (`*Api.ts` sobre `@/lib/api-client`):**
   - Cada fatia declara seus tipos e funções HTTP em `apps/web/src/features/<fatia>/<fatia>Api.ts` usando exclusivamente o `apiClient` centralizado (`@/lib/api-client`), que injeta o `Authorization: Bearer`, renova o JWT silenciosamente em `HTTP 401` e propaga cabeçalhos de diagnóstico.
   - **Não** importe `apps/web/src/api/generated/` (legado Orval em descontinuação conforme `ADR-0007`) nem use `fetch` / `axios.create` avulso sem os interceptors de sessão.
2. **Isolamento Multi-Tenant na Query Key:**
   - Toda `queryKey` de recurso de negócio **deve incluir `workspaceId`**, garantindo que a troca de Workspace no topo da tela nunca misture cache entre tenants.
3. **Sem Estado Duplicado:**
   - Não copie respostas de `useQuery` para `useState` apenas para filtrar ou ordenar; derive listas filtradas via `useMemo`.

---

## 2. Padrão Oficial: `<fatia>Api.ts` + Query Key Factory

```typescript
// apps/web/src/features/projects/projectsApi.ts
import { apiClient } from "@/lib/api-client";

export interface ProjectRead {
  id: string;
  workspace_id: string;
  name: string;
  status: "active" | "archived";
}

export const projectKeys = {
  all: (workspaceId: string) => ["projects", workspaceId] as const,
  detail: (workspaceId: string, projectId: string) =>
    ["projects", workspaceId, projectId] as const,
};

export async function listProjects(workspaceId: string): Promise<ProjectRead[]> {
  const { data } = await apiClient.get<ProjectRead[]>(
    `/api/v1/workspaces/${workspaceId}/projects`,
  );
  return data;
}

export async function createProject(
  workspaceId: string,
  payload: { name: string },
): Promise<ProjectRead> {
  const { data } = await apiClient.post<ProjectRead>(
    `/api/v1/workspaces/${workspaceId}/projects`,
    payload,
  );
  return data;
}
```

---

## 3. Consumo e Invalidação Cirúrgica nas Views

```tsx
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createProject, listProjects, projectKeys } from "./projectsApi";

export function useProjects(workspaceId: string | undefined) {
  return useQuery({
    queryKey: projectKeys.all(workspaceId ?? ""),
    queryFn: () => listProjects(workspaceId!),
    enabled: Boolean(workspaceId),
  });
}

export function useCreateProject(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { name: string }) => createProject(workspaceId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: projectKeys.all(workspaceId) });
    },
  });
}
```

---

## 4. Optimistic Updates com Rollback Seguro

Para ações instantâneas de UI (ex.: alternar `<Switch />` ativo/padrão ou reordenar itens):

```typescript
useMutation({
  mutationFn: updateItem,
  onMutate: async (patch) => {
    const key = projectKeys.all(workspaceId);
    await queryClient.cancelQueries({ queryKey: key });
    const previous = queryClient.getQueryData<ProjectRead[]>(key);
    queryClient.setQueryData<ProjectRead[]>(key, (old = []) =>
      old.map((item) => (item.id === patch.id ? { ...item, ...patch } : item)),
    );
    return { previous };
  },
  onError: (_err, _patch, ctx) => {
    if (ctx?.previous) {
      queryClient.setQueryData(projectKeys.all(workspaceId), ctx.previous);
    }
  },
  onSettled: () => {
    queryClient.invalidateQueries({ queryKey: projectKeys.all(workspaceId) });
  },
});
```

---

## 5. Checklist Rápido

- [ ] Todas as chamadas passam por `@/lib/api-client` dentro do `<fatia>Api.ts` da fatia?
- [ ] Toda `queryKey` de negócio inclui `workspaceId` e usa `enabled: Boolean(workspaceId)`?
- [ ] Mutações invalidam exatamente o escopo afetado (`projectKeys.all(workspaceId)`)?
