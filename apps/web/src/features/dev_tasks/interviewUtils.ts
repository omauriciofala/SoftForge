export interface DevTaskSelfEvaluationCheck {
  id: string;
  label: string;
  status: "pass" | "warn" | "fail";
  detail: string;
}

export interface DevTaskSelfEvaluation {
  score: number;
  readiness: "ready" | "needs_attention" | "incomplete";
  can_promote_to_plan: boolean;
  estimated_tokens: number;
  checks: DevTaskSelfEvaluationCheck[];
  open_questions: string[];
  warnings: string[];
  evaluated_at: string;
}

export interface DevTaskCurationMetrics {
  raw_tokens: number;
  compiled_tokens: number;
  tokens_saved: number;
  reduction_pct: number;
}

export interface InterviewConversationSummary {
  id: string;
  workspace_id: string;
  user_id: string;
  title: string;
  dev_task_id?: string | null;
  assistant_id?: string | null;
  provider_connection_id?: string | null;
  provider?: string | null;
  model?: string | null;
  created_at: string;
  updated_at: string;
}

export interface InterviewMessageItem {
  id: string;
  conversation_id: string;
  workspace_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  provider?: string | null;
  model?: string | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  latency_ms?: number | null;
  created_at: string;
}

export interface InterviewConversationDetail extends InterviewConversationSummary {
  messages: InterviewMessageItem[];
}

export interface InterviewDraftPlanPayload {
  plan_markdown: string;
  target_files: string[];
  acceptance_criteria: string[];
  verification_command: string;
  execution_prompt: string;
  used_llm: boolean;
  provider?: string | null;
  model?: string | null;
  curation: DevTaskCurationMetrics;
  self_evaluation: DevTaskSelfEvaluation;
}

export const INTERVIEW_COMPILATION_SECTIONS: Array<{
  title: string;
  placeholder: string;
}> = [
  { title: "Objetivo", placeholder: "- Descreva em uma frase o resultado esperado." },
  { title: "Contexto", placeholder: "- Cenário atual, problema e restrições arquiteturais." },
  { title: "Escopo (Inclui)", placeholder: "- Entregáveis incluídos nesta tarefa." },
  { title: "Fora de Escopo (Não inclui)", placeholder: "- O que NÃO deve ser alterado agora." },
  { title: "Decisões", placeholder: "- Decisões técnicas tomadas com o operador." },
  { title: "Premissas", placeholder: "- Dependências ou condições assumidas como verdadeiras." },
  { title: "Perguntas em Aberto", placeholder: "- Nenhuma pendência bloqueante registrada." },
  { title: "Riscos", placeholder: "- Possíveis impactos ou regressões e mitigações." },
  { title: "Arquivos e Áreas Afetadas", placeholder: "- `caminho/do/arquivo`" },
  { title: "Critérios de Aceite", placeholder: "- Critério verificável de conclusão." },
  { title: "Verificação", placeholder: "- `python3 tools/scripts/verify.py`" },
  { title: "Parking Lot", placeholder: "- Ideias ou melhorias futuras fora desta entrega." },
];

export interface TaskCompilationSeed {
  title: string;
  instruction?: string | null;
  description?: string | null;
  target_files?: string[];
  acceptance_criteria?: string[];
  verification_command?: string | null;
}

export function buildInterviewCompilationTemplate(task: TaskCompilationSeed): string {
  const instr = (task.instruction || task.description || "").trim();
  const filesBody =
    task.target_files && task.target_files.length > 0
      ? task.target_files.map((f) => `- \`${f}\``).join("\n")
      : "- A definir.";
  const criteriaBody =
    task.acceptance_criteria && task.acceptance_criteria.length > 0
      ? task.acceptance_criteria.map((c) => `- ${c}`).join("\n")
      : "- A definir.";
  const verifyBody = task.verification_command?.trim()
    ? `- \`${task.verification_command.trim()}\``
    : "- A definir.";

  const blocks = [
    `## Objetivo\n- ${task.title}`,
    `## Contexto\n- ${instr || "A definir."}`,
    "## Escopo (Inclui)\n- A definir.",
    "## Fora de Escopo (Não inclui)\n- A definir.",
    "## Decisões\n- A definir.",
    "## Premissas\n- A definir.",
    "## Perguntas em Aberto\n- Nenhuma pendência bloqueante registrada.",
    "## Riscos\n- A definir.",
    `## Arquivos e Áreas Afetadas\n${filesBody}`,
    `## Critérios de Aceite\n${criteriaBody}`,
    `## Verificação\n${verifyBody}`,
    "## Parking Lot\n- A definir.",
  ];
  return blocks.join("\n\n");
}

export function parseLinesList(raw: string): string[] {
  return (raw || "")
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line) => line.replace(/^[-*•]\s*/, "").trim())
    .filter(Boolean);
}

export function formatLinesList(items?: string[] | null): string {
  return (items || []).filter(Boolean).join("\n");
}
