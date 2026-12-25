export type ProtoStatus = "aberta" | "em_discussao" | "convertida" | "fechada";

export interface ProtoProject {
  id: string;
  name: string;
  domain: string;
}

export interface ProtoLabel {
  id: string;
  slug: string;
  name: string;
  color: string;
}

export interface ProtoLinkedTask {
  code: string;
  title: string;
  mode: "express" | "full";
  stage: "3. Plano" | "4. Em Execução" | "5. Homologação" | "6. Concluída";
}

export interface ProtoThreadEntry {
  id: string;
  authorType: "human" | "agent" | "system";
  authorName: string;
  agentBadge?: string;
  content: string;
  timestampLabel: string;
}

export interface ProtoSolicitation {
  code: string;
  title: string;
  body: string;
  status: ProtoStatus;
  projectId: string;
  labelIds: string[];
  authorName: string;
  createdAtLabel: string;
  attachments: string[];
  thread: ProtoThreadEntry[];
  linkedTasks: ProtoLinkedTask[];
}

export const PROTO_PROJECTS: ProtoProject[] = [
  { id: "proj-sf", name: "SoftForge", domain: "sf.redepronta.com" },
  { id: "proj-rdo", name: "RDO", domain: "rdo.redepronta.com" },
  { id: "proj-conversa", name: "Conversa", domain: "conversa.redepronta.com" },
  { id: "proj-carroz", name: "Carroz", domain: "carroz.redepronta.com" },
];

export const PROTO_LABELS: ProtoLabel[] = [
  { id: "lbl-bug", slug: "bug", name: "bug", color: "#ef4444" },
  { id: "lbl-melhoria", slug: "melhoria", name: "melhoria", color: "#3b82f6" },
  { id: "lbl-ideia", slug: "ideia", name: "ideia", color: "#8b5cf6" },
  { id: "lbl-duvida", slug: "duvida", name: "dúvida", color: "#f59e0b" },
  { id: "lbl-urgente", slug: "urgente", name: "urgente", color: "#dc2626" },
  { id: "lbl-design", slug: "design", name: "design", color: "#10b981" },
];

export function buildInitialMockSolicitations(): ProtoSolicitation[] {
  return [
    {
      code: "SOL-0001",
      title: "Miniaturas das fotos do RDO cortando registros verticais na MESA",
      body: "Ao abrir a conferência na MESA do RDO, fotos tiradas em pé pelo prestador aparecem com o topo cortado na grade de revisão.\n\n**Objetivo esperado:** manter a proporção vertical visível na miniatura e abrir o original em alta resolução ao clicar.",
      status: "em_discussao",
      projectId: "proj-rdo",
      labelIds: ["lbl-bug", "lbl-design"],
      authorName: "Maurício de Lima",
      createdAtLabel: "Hoje, 09:15",
      attachments: ["ARQ-0184", "ARQ-0191"],
      thread: [
        {
          id: "m-101",
          authorType: "agent",
          authorName: "Antigravity",
          agentBadge: "Agente IA",
          content:
            "Analisei o componente da grade de evidências no RDO. O recorte acontece por `object-cover` fixo em contêiner quadrado `aspect-square`. Como é ajuste visual localizado sem migração de banco, recomendo **Via Expressa**.",
          timestampLabel: "Hoje, 09:18",
        },
        {
          id: "m-102",
          authorType: "human",
          authorName: "Maurício de Lima",
          content:
            "Perfeito. Pode manter o card compacto na listagem, mas garantir que a foto inteira apareça sem cortar o cabeçalho da metragem.",
          timestampLabel: "Hoje, 09:24",
        },
      ],
      linkedTasks: [],
    },
    {
      code: "SOL-0002",
      title: "Padronizar filtros de período e busca nas telas legadas do Financeiro",
      body: "Algumas telas antigas ainda usam `<select>` nativo e rótulos duplicados. Queremos migrar para `ListingFilters` e `SearchableSelect` mantendo os atalhos de teclado.",
      status: "aberta",
      projectId: "proj-sf",
      labelIds: ["lbl-melhoria", "lbl-design"],
      authorName: "Maurício de Lima",
      createdAtLabel: "Hoje, 10:02",
      attachments: [],
      thread: [
        {
          id: "m-201",
          authorType: "system",
          authorName: "Sistema",
          content: "Solicitação aberta no projeto SoftForge com etiquetas melhoria e design.",
          timestampLabel: "Hoje, 10:02",
        },
      ],
      linkedTasks: [],
    },
    {
      code: "SOL-0003",
      title: "Notificar operador quando mídia antiga do WhatsApp vier do Google Drive",
      body: "No Conversa, ao abrir um PDF ou áudio arquivado na nuvem, exibir selo discreto indicando carregamento direto do acervo remoto.",
      status: "convertida",
      projectId: "proj-conversa",
      labelIds: ["lbl-melhoria"],
      authorName: "Maurício de Lima",
      createdAtLabel: "Ontem, 16:40",
      attachments: ["ARQ-0177"],
      thread: [
        {
          id: "m-301",
          authorType: "agent",
          authorName: "Claude",
          agentBadge: "Agente IA",
          content:
            "Mapeado impacto no `StorageBadge` e no leitor de mídia do Inbox. Requer contrato de `storage_tier` na API — indicado seguir pela **Via Completa**.",
          timestampLabel: "Ontem, 16:48",
        },
        {
          id: "m-302",
          authorType: "system",
          authorName: "Sistema",
          content: "Tarefa B7L-8A6 gerada pela Via Completa e vinculada a SOL-0003.",
          timestampLabel: "Ontem, 17:05",
        },
      ],
      linkedTasks: [
        {
          code: "B7L-8A6",
          title: "Selo de nuvem nas telas com anexo e leitura sob demanda",
          mode: "full",
          stage: "5. Homologação",
        },
      ],
    },
    {
      code: "SOL-0004",
      title: "Ajustar ordenação padrão da vitrine Carroz por veículos em destaque",
      body: "Na vitrine pública do Carroz, veículos marcados como destaque devem aparecer primeiro antes da ordenação por data de atualização.",
      status: "fechada",
      projectId: "proj-carroz",
      labelIds: ["lbl-ideia"],
      authorName: "Maurício de Lima",
      createdAtLabel: "23/12, 14:20",
      attachments: [],
      thread: [
        {
          id: "m-401",
          authorType: "system",
          authorName: "Sistema",
          content: "Tarefa CRZ-412 gerada pela Via Expressa e vinculada a SOL-0004.",
          timestampLabel: "23/12, 14:35",
        },
        {
          id: "m-402",
          authorType: "system",
          authorName: "Sistema",
          content:
            "Todas as tarefas vinculadas chegaram a 6. Concluída. Solicitação fechada automaticamente.",
          timestampLabel: "23/12, 18:10",
        },
      ],
      linkedTasks: [
        {
          code: "CRZ-412",
          title: "Priorizar veículos em destaque na ordenação da vitrine",
          mode: "express",
          stage: "6. Concluída",
        },
      ],
    },
  ];
}
