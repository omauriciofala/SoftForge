import React from "react";
import {
  IconDownload,
  IconFileText,
  IconLock,
  IconMapPin,
  IconPhoto,
  IconTool,
} from "@tabler/icons-react";
import { StatusBadge } from "@/components/ui/status-badge";
import { formatFileSize, isImageContentType, withAuthMediaUrl } from "@/features/storage/types";
import {
  formatCurrencyBrl,
  formatDateTimeBr,
  OCCUR_STAGE_LABELS,
  TICKETS_PRIORITY_LABELS,
  TICKETS_STATUS_LABELS,
  TicketsRdoReportResponse,
} from "./ticketsApi";
import { CloudTierIcon, storageThumbUrl } from "@/features/storage/CloudTierIcon";

export function isImageAttachment(filename?: string | null, contentType?: string | null): boolean {
  if (isImageContentType(contentType)) return true;
  if (!filename) return false;
  return /\.(png|jpe?g|gif|webp|bmp|svg)$/i.test(filename.trim());
}

export function resolveAttachmentDownloadUrl(
  att: {
    url?: string | null;
    stored_file_id?: string | null;
    file_id?: string | null;
  },
  isPublicView: boolean
): string | null {
  const rawUrl = att.url?.trim() || null;
  if (isPublicView) {
    return rawUrl;
  }
  if (rawUrl) {
    return withAuthMediaUrl(rawUrl);
  }
  const fileId = att.stored_file_id || att.file_id;
  if (fileId) {
    return withAuthMediaUrl(`/api/v1/storage/files/${fileId}/download`);
  }
  return null;
}

function getTicketStatusVariant(
  status: string
): "primary" | "success" | "warning" | "danger" | "info" | "purple" | "neutral" {
  if (status === "RESOLVED" || status === "CLOSED") return "success";
  if (status === "WAITING_FIELD") return "purple";
  if (status === "IN_PROGRESS") return "warning";
  if (status === "CANCELLED") return "danger";
  return "info";
}

export interface RdoReportDocumentProps {
  rdo: TicketsRdoReportResponse;
}

export const RdoReportDocument: React.FC<RdoReportDocumentProps> = ({ rdo }) => {
  const { ticket } = rdo;
  const externalEntries = Object.entries(ticket.external_protocols || {}).filter(
    ([, val]) => val !== null && val !== undefined && String(val).trim() !== ""
  );

  return (
    <div className="space-y-5 text-xs text-foreground">
      {/* Cabeçalho do Relatório */}
      <div className="rounded-lg border border-border bg-card p-4 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm font-bold text-primary">{ticket.protocol}</span>
              {ticket.access_code && (
                <span className="rounded border border-border bg-muted/50 px-2 py-0.5 font-mono text-[11px] font-semibold text-foreground">
                  Código RDO: {ticket.access_code}
                </span>
              )}
              <StatusBadge variant={getTicketStatusVariant(ticket.status)} dot>
                {TICKETS_STATUS_LABELS[ticket.status] || ticket.status}
              </StatusBadge>
              <StatusBadge
                variant={
                  ticket.priority === "CRITICAL"
                    ? "danger"
                    : ticket.priority === "HIGH"
                      ? "warning"
                      : "neutral"
                }
              >
                {TICKETS_PRIORITY_LABELS[ticket.priority] || ticket.priority}
              </StatusBadge>
            </div>
            <h2 className="text-base font-bold text-foreground break-words">{ticket.title}</h2>
            {ticket.description && (
              <p className="text-xs text-muted-foreground whitespace-pre-wrap break-words">
                {ticket.description}
              </p>
            )}
          </div>

          <div className="text-right text-[11px] text-muted-foreground space-y-0.5 shrink-0">
            <div>Abertura: {formatDateTimeBr(ticket.created_at)}</div>
            {ticket.sla_due_at && <div>Prazo SLA: {formatDateTimeBr(ticket.sla_due_at)}</div>}
            {ticket.closed_at && <div>Encerramento: {formatDateTimeBr(ticket.closed_at)}</div>}
            <div>Gerado em: {formatDateTimeBr(rdo.generated_at)}</div>
          </div>
        </div>

        {/* Grade de Metadados Operacionais */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          <div>
            <div className="text-[11px] text-muted-foreground">Solicitante / Cliente</div>
            <div className="font-semibold text-foreground">
              {ticket.requester_name || ticket.customer_name || "Rede Interna"}
            </div>
            {ticket.customer_name &&
              ticket.requester_name &&
              ticket.customer_name !== ticket.requester_name && (
                <div className="text-[11px] text-muted-foreground">
                  Cliente: {ticket.customer_name}
                </div>
              )}
          </div>

          <div>
            <div className="text-[11px] text-muted-foreground">Segmento / Canal</div>
            <div className="font-semibold text-foreground">{ticket.segment_name || "—"}</div>
            <div className="text-[11px] text-muted-foreground">{ticket.channel_name || "—"}</div>
          </div>

          <div>
            <div className="text-[11px] text-muted-foreground">Localidade & Coordenadas</div>
            <div className="font-semibold text-foreground flex items-center gap-1">
              <IconMapPin size={13} className="text-primary shrink-0" />
              <span>{[ticket.city, ticket.state].filter(Boolean).join("/") || "—"}</span>
            </div>
            {ticket.address && (
              <div className="text-[11px] text-muted-foreground break-words">{ticket.address}</div>
            )}
            {(ticket.gps_lat || ticket.gps_lng) && (
              <div className="text-[11px] font-mono text-muted-foreground">
                GPS: {[ticket.gps_lat, ticket.gps_lng].filter(Boolean).join(", ")}
              </div>
            )}
          </div>

          <div>
            <div className="text-[11px] text-muted-foreground">POP Ponta A</div>
            <div className="font-semibold text-foreground">
              {ticket.pop_a_point_name || "—"}
            </div>
          </div>

          <div>
            <div className="text-[11px] text-muted-foreground">POP Ponta B</div>
            <div className="font-semibold text-foreground">
              {ticket.pop_b_point_name || "—"}
            </div>
          </div>

          <div>
            <div className="text-[11px] text-muted-foreground">Facilidade & Elemento</div>
            <div className="font-semibold text-foreground">
              {[ticket.facility_type, ticket.equipment_label, ticket.interface_label]
                .filter(Boolean)
                .join(" · ") || "—"}
            </div>
          </div>
        </div>

        {/* Protocolos Externos */}
        {externalEntries.length > 0 && (
          <div className="pt-2 border-t border-border/60 flex flex-wrap items-center gap-3">
            <span className="text-[11px] text-muted-foreground">Protocolos Externos:</span>
            {externalEntries.map(([key, val]) => (
              <span
                key={key}
                className="rounded border border-border bg-muted/40 px-2 py-0.5 font-mono text-[11px] text-foreground"
              >
                {key}: {String(val)}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Relatório RFO */}
      <div className="rounded-lg border border-border bg-card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
          <h3 className="text-sm font-bold text-foreground">Relatório de Falha e Operação (RFO)</h3>
          <div className="flex flex-wrap gap-3 text-[11px] text-muted-foreground font-mono">
            {ticket.rfo_date_start && <span>Início: {formatDateTimeBr(ticket.rfo_date_start)}</span>}
            {ticket.rfo_date_end && <span>Fim: {formatDateTimeBr(ticket.rfo_date_end)}</span>}
            {ticket.rfo_date_validated && (
              <span>Validado: {formatDateTimeBr(ticket.rfo_date_validated)}</span>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="rounded-md border border-border/70 bg-muted/20 p-3 space-y-1">
            <div className="text-[11px] text-muted-foreground">Motivo RFO</div>
            <div className="whitespace-pre-wrap break-words font-medium text-foreground">
              {ticket.rfo_reason || "—"}
            </div>
          </div>
          <div className="rounded-md border border-border/70 bg-muted/20 p-3 space-y-1">
            <div className="text-[11px] text-muted-foreground">Causa Raiz</div>
            <div className="whitespace-pre-wrap break-words font-medium text-foreground">
              {ticket.rfo_cause || "—"}
            </div>
          </div>
          <div className="rounded-md border border-border/70 bg-muted/20 p-3 space-y-1">
            <div className="text-[11px] text-muted-foreground">Atividades / Tarefas Executadas</div>
            <div className="whitespace-pre-wrap break-words font-medium text-foreground">
              {ticket.rfo_tasks || "—"}
            </div>
          </div>
          <div className="rounded-md border border-border/70 bg-muted/20 p-3 space-y-1">
            <div className="text-[11px] text-muted-foreground">Parecer de Fechamento</div>
            <div className="whitespace-pre-wrap break-words font-medium text-foreground">
              {ticket.closing_description || ticket.notes || "—"}
            </div>
          </div>
        </div>
      </div>

      {/* Serviços Aplicados (LPU) */}
      <div className="rounded-lg border border-border bg-card overflow-hidden">
        <div className="px-4 py-3 border-b border-border bg-muted/20 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <IconTool size={15} className="text-primary" />
            <h3 className="text-sm font-bold text-foreground">
              Serviços Aplicados ({rdo.applied_services.length})
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-3 font-mono text-xs">
            <span className="font-semibold text-foreground">
              Total Empresa: {formatCurrencyBrl(rdo.total_company_services)}
            </span>
            {!rdo.is_public_view && (
              <span className="text-muted-foreground">
                Total Técnico: {formatCurrencyBrl(rdo.total_worker_services)}
              </span>
            )}
          </div>
        </div>

        {rdo.applied_services.length === 0 ? (
          <div className="p-4 text-center text-muted-foreground">
            Nenhum serviço LPU aplicado neste chamado.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/30 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="px-3 py-2">Código</th>
                  <th className="px-3 py-2">Descrição do Serviço</th>
                  <th className="px-3 py-2 text-right">Qtd</th>
                  <th className="px-3 py-2 text-right">Unit. Empresa</th>
                  <th className="px-3 py-2 text-right">Total Empresa</th>
                  {!rdo.is_public_view && (
                    <>
                      <th className="px-3 py-2 text-right">Unit. Técnico</th>
                      <th className="px-3 py-2 text-right">Total Técnico</th>
                    </>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rdo.applied_services.map((srv) => (
                  <tr key={srv.id}>
                    <td className="px-3 py-2 font-mono text-muted-foreground whitespace-nowrap">
                      {srv.service_code || "—"}
                    </td>
                    <td className="px-3 py-2">
                      <div className="font-medium text-foreground">{srv.service_description}</div>
                      {!rdo.is_public_view && srv.technician_name && (
                        <div className="text-[11px] text-muted-foreground">
                          Técnico: {srv.technician_name}
                        </div>
                      )}
                      {srv.is_cable_launch && (
                        <div className="text-[11px] text-primary">Lançamento de Cabo</div>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">{srv.quantity}</td>
                    <td className="px-3 py-2 text-right font-mono">
                      {formatCurrencyBrl(srv.company_price)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono font-semibold">
                      {formatCurrencyBrl(srv.total_company)}
                    </td>
                    {!rdo.is_public_view && (
                      <>
                        <td className="px-3 py-2 text-right font-mono">
                          {formatCurrencyBrl(srv.worker_price)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {srv.add_worker ? formatCurrencyBrl(srv.total_worker) : "Sem repasse"}
                        </td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Materiais Aplicados */}
      <div className="rounded-lg border border-border bg-card overflow-hidden">
        <div className="px-4 py-3 border-b border-border bg-muted/20 flex items-center justify-between">
          <h3 className="text-sm font-bold text-foreground">
            Materiais Aplicados em Campo ({rdo.materials.length})
          </h3>
        </div>
        {rdo.materials.length === 0 ? (
          <div className="p-4 text-center text-muted-foreground">
            Nenhum material aplicado neste chamado.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/30 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="px-3 py-2">Código</th>
                  <th className="px-3 py-2">Material</th>
                  <th className="px-3 py-2 text-right">Qtd</th>
                  <th className="px-3 py-2">Nº Série</th>
                  <th className="px-3 py-2">Acionamento</th>
                  <th className="px-3 py-2">Observação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rdo.materials.map((mat, idx) => (
                  <tr key={`${mat.material_id || mat.name}-${idx}`}>
                    <td className="px-3 py-2 font-mono text-muted-foreground whitespace-nowrap">
                      {mat.code || "—"}
                    </td>
                    <td className="px-3 py-2 font-medium text-foreground">{mat.name}</td>
                    <td className="px-3 py-2 text-right font-mono">{mat.quantity}</td>
                    <td className="px-3 py-2 font-mono text-muted-foreground">
                      {mat.serial_number || "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-muted-foreground">
                      {mat.occur_protocol || "—"}
                    </td>
                    <td className="px-3 py-2 text-muted-foreground">{mat.notes || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Acionamentos de Campo */}
      {rdo.occurs.length > 0 && (
        <div className="rounded-lg border border-border bg-card p-4 space-y-2.5">
          <h3 className="text-sm font-bold text-foreground">
            Acionamentos de Campo ({rdo.occurs.length})
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {rdo.occurs.map((oc) => (
              <div
                key={oc.id}
                className="rounded-md border border-border/70 bg-muted/20 p-3 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-bold text-primary">{oc.protocol}</span>
                  <StatusBadge variant="neutral">
                    {OCCUR_STAGE_LABELS[oc.stage] || oc.stage}
                  </StatusBadge>
                </div>
                <div className="font-medium text-foreground">{oc.title}</div>
                <div className="text-[11px] text-muted-foreground">
                  Técnico: {oc.technician_name || "Equipe de Plantão"} · Mobilizado:{" "}
                  {formatDateTimeBr(oc.mobilized_at)}
                </div>
                {oc.rfo_summary && (
                  <p className="text-[11px] text-foreground whitespace-pre-wrap break-words pt-1 border-t border-border/50">
                    {oc.rfo_summary}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Linha do Tempo Consolidada */}
      <div className="rounded-lg border border-border bg-card p-4 space-y-3">
        <h3 className="text-sm font-bold text-foreground">
          Histórico / Linha do Tempo ({rdo.timeline.length})
        </h3>
        {rdo.timeline.length === 0 ? (
          <div className="text-center text-muted-foreground py-2">
            Nenhum evento registrado para exibição.
          </div>
        ) : (
          <div className="space-y-2.5">
            {rdo.timeline.map((ev) => (
              <div
                key={ev.id}
                className="rounded-md border border-border/70 bg-muted/15 p-3 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-foreground">
                      {ev.author_name || "Sistema"} · {ev.event_type}
                    </span>
                    {ev.is_internal && (
                      <StatusBadge variant="warning" dot>
                        Interno
                      </StatusBadge>
                    )}
                    {ev.evidence_classification_name && (
                      <StatusBadge variant="neutral">
                        {ev.evidence_classification_color && (
                          <span
                            className="h-2 w-2 rounded-full inline-block"
                            style={{ backgroundColor: ev.evidence_classification_color }}
                          />
                        )}
                        {ev.evidence_classification_name}
                      </StatusBadge>
                    )}
                  </div>
                  <span className="font-mono text-muted-foreground">
                    {formatDateTimeBr(ev.created_at)}
                  </span>
                </div>
                <p className="text-foreground whitespace-pre-wrap break-words leading-relaxed">
                  {ev.message}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Galeria de Evidências Fotográficas e Anexos */}
      <div className="rounded-lg border border-border bg-card p-4 space-y-3">
        <h3 className="text-sm font-bold text-foreground">
          Evidências Fotográficas & Anexos ({rdo.attachments.length})
        </h3>
        {rdo.attachments.length === 0 ? (
          <div className="text-center text-muted-foreground py-2">
            Nenhuma evidência ou anexo disponível.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {rdo.attachments.map((att) => {
              const resolvedUrl = resolveAttachmentDownloadUrl(att, rdo.is_public_view);
              const isImg = isImageAttachment(att.filename, att.content_type);
              return (
                <div
                  key={att.id}
                  className="rounded-lg border border-border bg-background overflow-hidden flex flex-col"
                >
                  <div className="h-36 bg-muted/30 flex items-center justify-center overflow-hidden">
                    {isImg && resolvedUrl ? (
                      <a
                        href={resolvedUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="h-full w-full block"
                      >
                        <img
                          src={storageThumbUrl(resolvedUrl) ?? resolvedUrl}
                          alt={att.filename}
                          loading="lazy"
                          className="h-full w-full object-cover hover:scale-105 transition-transform"
                        />
                      </a>
                    ) : isImg ? (
                      <IconPhoto size={28} className="text-muted-foreground" />
                    ) : (
                      <IconFileText size={28} className="text-muted-foreground" />
                    )}
                  </div>
                  <div className="p-3 space-y-1.5 flex-1 flex flex-col justify-between">
                    <div className="space-y-1">
                      <div className="flex items-center gap-1 font-semibold text-foreground" title={att.filename}>
                        <span className="truncate">{att.filename}</span>
                        <CloudTierIcon tier={att.storage_tier} />
                      </div>
                      {att.evidence_classification_name && (
                        <div>
                          <StatusBadge variant="neutral">
                            {att.evidence_classification_color && (
                              <span
                                className="h-2 w-2 rounded-full inline-block"
                                style={{ backgroundColor: att.evidence_classification_color }}
                              />
                            )}
                            {att.evidence_classification_name}
                          </StatusBadge>
                        </div>
                      )}
                      {att.caption && (
                        <p className="text-[11px] text-muted-foreground whitespace-pre-wrap break-words">
                          {att.caption}
                        </p>
                      )}
                      <div className="text-[10px] text-muted-foreground font-mono flex flex-wrap gap-2">
                        {att.file_size_bytes != null && (
                          <span>{formatFileSize(att.file_size_bytes)}</span>
                        )}
                        {att.sender_name && <span>{att.sender_name}</span>}
                        {att.occurred_at && <span>{formatDateTimeBr(att.occurred_at)}</span>}
                      </div>
                    </div>

                    <div className="pt-2 border-t border-border/60 flex items-center justify-end">
                      {resolvedUrl ? (
                        <a
                          href={resolvedUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          download={att.filename}
                          className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline"
                        >
                          <IconDownload size={13} />
                          <span>Baixar</span>
                        </a>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                          <IconLock size={12} />
                          <span>Arquivo restrito</span>
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};

export default RdoReportDocument;
