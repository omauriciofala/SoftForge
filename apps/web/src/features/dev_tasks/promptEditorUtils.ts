export interface PromptStructureBlock {
  id: string;
  label: string;
  template: string;
  description: string;
}

export const PROMPT_STRUCTURE_BLOCKS: PromptStructureBlock[] = [
  {
    id: "objetivo",
    label: "+ Objetivo",
    template: "Objetivo: ",
    description: "Descreve claramente o resultado esperado para a tarefa.",
  },
  {
    id: "arquivos",
    label: "+ Arquivos / Rota",
    template: "Arquivos / Rota: ",
    description: "Informa URLs, fatias ou caminhos exatos no repositório.",
  },
  {
    id: "restricoes",
    label: "+ Restrições",
    template: "Restrições: ",
    description: "Limites arquiteturais, regras de segurança ou o que não alterar.",
  },
  {
    id: "validacao",
    label: "+ Validação",
    template: "Validação: ",
    description: "Comandos, testes ou critérios para comprovar que funcionou.",
  },
];

/**
 * Estimativa determinística de tokens (~4 caracteres / palavra ponderada para PT-BR/código),
 * alinhada ao cálculo heurístico usado em prompts técnicos.
 */
export function estimatePromptTokens(raw: string): number {
  const normalized = raw.trim();
  if (!normalized) return 0;

  const words = normalized.split(/\s+/).filter(Boolean).length;
  const charEstimate = Math.ceil(normalized.length / 3.6);
  const wordEstimate = Math.ceil(words * 1.35);
  return Math.max(1, Math.round((charEstimate + wordEstimate) / 2));
}

const STRUCTURAL_LABEL_RE =
  /^(Objetivo|Contexto(?:\/Arquivos)?|Arquivos\s*\/\s*Rota|Restrições|Validação)\s*:\s*$/i;
const EMPTY_BULLET_RE = /^[-*•]\s*$/;

export interface CompactPromptResult {
  text: string;
  beforeTokens: number;
  afterTokens: number;
  savedTokens: number;
  savedChars: number;
}

/**
 * Enxuga ruídos comuns em prompts (espaços múltiplos, quebras de linha excessivas e
 * cabeçalhos estruturais ou marcadores vazios), preservando a indentação útil.
 */
export function compactPromptForTokenEconomy(raw: string): CompactPromptResult {
  const beforeTokens = estimatePromptTokens(raw);
  const beforeChars = (raw || "").length;

  const cleanedLines = (raw || "")
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line) => {
      const trimmedRight = line.replace(/[ \t]+$/g, "");
      if (STRUCTURAL_LABEL_RE.test(trimmedRight.trim())) {
        return "";
      }
      if (EMPTY_BULLET_RE.test(trimmedRight.trim())) {
        return "";
      }
      return trimmedRight.replace(/([^\s])[ \t]{2,}/g, "$1 ");
    });

  const compacted = cleanedLines
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();

  const afterTokens = estimatePromptTokens(compacted);
  const savedChars = Math.max(0, beforeChars - compacted.length);
  const savedTokens = Math.max(0, beforeTokens - afterTokens);

  return {
    text: compacted,
    beforeTokens,
    afterTokens,
    savedTokens,
    savedChars,
  };
}

/**
 * Deriva um título curto e limpo a partir da primeira linha útil do prompt
 * quando o operador deixar o campo Título opcional em branco.
 */
export function deriveTaskTitleFromPrompt(rawPrompt: string): string {
  const lines = rawPrompt.replace(/\r\n?/g, "\n").split("\n");
  for (const line of lines) {
    let clean = line.replace(/[ \t]+/g, " ").trim();
    if (!clean) continue;
    clean = clean.replace(/^(?:#+|>|[-*•]+|\d+[.)])\s*/, "").trim();
    clean = clean.replace(
      /^(?:Objetivo|Contexto(?:\/Arquivos)?|Arquivos\s*\/\s*Rota|Restrições|Validação)\s*:\s*/i,
      ""
    ).trim();
    if (!clean) continue;
    if (clean.length <= 120) return clean;
    const sliced = clean.slice(0, 117).trimEnd();
    return `${sliced}...`;
  }
  return "Nova tarefa";
}

/**
 * Resolve o domínio de destino normalizando o host atual (removendo prefixo `dev-`).
 */
export function resolveCurrentDomainTarget(): string {
  if (typeof window !== "undefined" && window.location?.hostname) {
    const host = window.location.hostname.trim().toLowerCase();
    if (host && host !== "localhost" && host !== "127.0.0.1") {
      return host.replace(/^dev-/, "");
    }
  }
  return "softforge.redepronta.com";
}
