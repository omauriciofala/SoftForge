import type { DevTask } from "./DevTasksView";

type RemoteTask = Pick<
  DevTask,
  "remote_state" | "execution_host" | "executor_online" | "project_execution_host"
>;

export interface RemoteStateInfo {
  label: string;
  hint: string;
  dotClass: string;
}

/** Nome do servidor que roda as tarefas do projeto; vazio quando roda no terminal local. */
export function resolveExecutionHost(task?: RemoteTask | null): string {
  if (task?.remote_state && task.execution_host) return task.execution_host;
  return (task?.project_execution_host || "").trim();
}

/** Texto da situação da tarefa na fila remota, ou null quando ela não está lá. */
export function describeRemoteState(task: RemoteTask): RemoteStateInfo | null {
  if (!task.remote_state) return null;
  const host = resolveExecutionHost(task);
  if (task.executor_online === false) {
    return {
      label: `${host} sem resposta`,
      hint:
        task.remote_state === "queued"
          ? "A tarefa continua na fila e começa quando o servidor voltar."
          : "Se o servidor não voltar em 5 minutos, a tarefa fica bloqueada.",
      dotClass: "bg-red-500",
    };
  }
  if (task.remote_state === "queued") {
    return {
      label: `Aguardando o ${host}`,
      hint: "Na fila. O servidor executa uma tarefa por vez.",
      dotClass: "bg-amber-500",
    };
  }
  if (task.remote_state === "cancelling") {
    return {
      label: `Cancelando no ${host}`,
      hint: "O servidor está encerrando a sessão.",
      dotClass: "bg-amber-500",
    };
  }
  return {
    label: `Em execução no ${host}`,
    hint: "Acompanhe a sessão pelo aplicativo do Claude.",
    dotClass: "bg-emerald-500",
  };
}
