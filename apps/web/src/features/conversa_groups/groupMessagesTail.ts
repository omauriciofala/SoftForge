/** Quantidade de mensagens mais recentes pedidas no polling silencioso (5 s). */
export const GROUP_POLL_TAIL_LIMIT = 100;

/**
 * Junta o histórico já carregado com a cauda recente vinda do polling (`?limit=`):
 * mantém as mensagens anteriores à cauda e substitui o trecho coberto por ela.
 */
export function mergeGroupMessagesTail<T extends { id: string; created_at: string }>(
  previous: T[],
  tail: T[],
  limit: number = GROUP_POLL_TAIL_LIMIT
): T[] {
  if (tail.length < limit || previous.length === 0) return tail;
  const cutoff = tail[0].created_at;
  const tailIds = new Set(tail.map((m) => m.id));
  const older = previous.filter((m) => m.created_at < cutoff && !tailIds.has(m.id));
  return [...older, ...tail];
}
