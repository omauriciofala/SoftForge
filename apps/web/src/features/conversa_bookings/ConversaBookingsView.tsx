import React, { useCallback, useEffect, useState } from "react";
import {
  IconCalendarEvent,
  IconCheck,
  IconClock,
  IconPlugConnected,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { parseAppRouteSegments, type FeatureMetadata, type SubNavGroup } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const BOOKINGS_SUB_NAV: SubNavGroup[] = [
  {
    id: "agenda-comercial",
    label: "Agenda Comercial",
    items: [
      {
        id: "compromissos",
        title: "Compromissos",
        summary: "Consultas, reuniões e visitas agendadas",
        icon: IconCalendarEvent,
      },
      {
        id: "disponibilidade",
        title: "Disponibilidade",
        summary: "Janelas de horário e proteção anti-conflito",
        icon: IconClock,
      },
      {
        id: "conectores",
        title: "Google & Outlook",
        summary: "Sincronização com agendas externas",
        icon: IconPlugConnected,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_bookings",
  appId: "conversa",
  slug: "agenda",
  aliases: ["bookings", "calendario"],
  label: "Agenda",
  icon: IconCalendarEvent,
  category: "addon",
  order: 60,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção da agenda...",
  subNav: BOOKINGS_SUB_NAV,
};

interface ConversaBookingItem {
  id: string;
  workspace_id: string;
  contact_id?: string | null;
  contact_name?: string | null;
  lead_id?: string | null;
  title: string;
  specialist_name: string;
  starts_at: string;
  ends_at: string;
  status: string;
  meeting_provider: string;
  meeting_url?: string | null;
  notes?: string | null;
  created_at: string;
}

const PROVIDER_OPTIONS: SearchableOption[] = [
  { value: "google_meet", label: "Google Meet" },
  { value: "whatsapp_call", label: "Chamada WhatsApp" },
  { value: "presencial", label: "Atendimento Presencial" },
  { value: "zoom", label: "Zoom Video" },
];

const STATUS_FILTER_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todos os status" },
  { value: "scheduled", label: "Agendado" },
  { value: "confirmed", label: "Confirmado" },
  { value: "completed", label: "Concluído" },
  { value: "cancelled", label: "Cancelado" },
  { value: "no_show", label: "Não Compareceu" },
];

export const ConversaBookingsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments } = useRouter();

  const rawSub = parseAppRouteSegments(segments).subSegment;
  const activeSubPage =
    rawSub === "disponibilidade"
      ? "disponibilidade"
      : rawSub === "conectores"
        ? "conectores"
        : "compromissos";

  const [bookings, setBookings] = useState<ConversaBookingItem[]>([]);
  const [holidays, setHolidays] = useState<Array<{ date: string; name: string }>>([]);
  const [loading, setLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create booking form
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newSpecialist, setNewSpecialist] = useState("Especialista Principal");
  const [newStartsAt, setNewStartsAt] = useState("2026-11-15T14:00");
  const [newEndsAt, setNewEndsAt] = useState("2026-11-15T15:00");
  const [newProvider, setNewProvider] = useState("google_meet");
  const [submitting, setSubmitting] = useState(false);

  // Availability local state
  const [autoConfirmAi, setAutoConfirmAi] = useState(true);
  const [bufferMinutes, setBufferMinutes] = useState("15");
  const [googleCalSync, setGoogleCalSync] = useState(true);
  const [outlookSync, setOutlookSync] = useState(false);

  const fetchBookings = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (statusFilter !== "all") params.set("status", statusFilter);
      const res = await AXIOS_INSTANCE.get<ConversaBookingItem[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/bookings?${params.toString()}`
      );
      setBookings(res.data);
    } catch (err) {
      console.error("Erro ao carregar compromissos:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, statusFilter]);

  useEffect(() => {
    fetchBookings();
  }, [fetchBookings]);

  useEffect(() => {
    const yearMatch = newStartsAt.slice(0, 4);
    const year = /^\d{4}$/.test(yearMatch) ? yearMatch : String(new Date().getFullYear());
    AXIOS_INSTANCE.get<Array<{ date: string; name: string }>>(
      `/api/v1/brasilapi/feriados/${year}`
    )
      .then((res) => setHolidays(res.data || []))
      .catch(() => setHolidays([]));
  }, [newStartsAt]);

  const selectedDatePrefix = newStartsAt.slice(0, 10);
  const matchingHoliday = holidays.find((h) => h.date === selectedDatePrefix);

  const handleCreateBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newTitle.trim()) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const startsIso = newStartsAt.endsWith("Z")
        ? newStartsAt
        : `${newStartsAt}:00Z`;
      const endsIso = newEndsAt.endsWith("Z") ? newEndsAt : `${newEndsAt}:00Z`;

      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/bookings`,
        {
          title: newTitle.trim(),
          specialist_name: newSpecialist.trim() || "Especialista Principal",
          starts_at: startsIso,
          ends_at: endsIso,
          meeting_provider: newProvider,
        }
      );
      setNewTitle("");
      setShowCreateForm(false);
      await fetchBookings();
    } catch (err: unknown) {
      const apiErr = err as {
        response?: { data?: { message?: string; error?: string } };
      };
      setErrorMsg(
        apiErr?.response?.data?.message ||
          "Conflito de horário detectado para o especialista selecionado."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdateStatus = async (bookingId: string, status: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/bookings/${bookingId}`,
        { status }
      );
      await fetchBookings();
    } catch (err) {
      console.error("Erro ao atualizar status do compromisso:", err);
    }
  };

  const handleDeleteBooking = async (bookingId: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/bookings/${bookingId}`
      );
      await fetchBookings();
    } catch (err) {
      console.error("Erro ao excluir compromisso:", err);
    }
  };

  if (activeSubPage === "disponibilidade") {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Regras de Disponibilidade e Slots"
          subtitle="Defina janelas de atendimento e intervalos entre reuniões."
        />
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Política Anti-Conflito e Buffer</CardTitle>
            <CardDescription>
              O motor de agendamento bloqueia automaticamente double-booking para o mesmo especialista.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-center justify-between rounded-md border border-border p-3.5">
              <div>
                <div className="text-sm font-medium text-foreground">
                  Agendamento Autônomo pela IA Concierge
                </div>
                <div className="text-xs text-muted-foreground">
                  Permite que o Agente de IA reserve slots livres diretamente durante a conversa no WhatsApp.
                </div>
              </div>
              <Switch
                checked={autoConfirmAi}
                onCheckedChange={setAutoConfirmAi}
              />
            </div>

            <div className="max-w-xs space-y-1.5">
              <label className="text-xs font-normal text-muted-foreground">
                Intervalo Mínimo entre Compromissos (minutos)
              </label>
              <ClearableInput
                value={bufferMinutes}
                onChange={(e) => setBufferMinutes(e.target.value)}
                onClear={() => setBufferMinutes("15")}
                placeholder="15"
              />
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  if (activeSubPage === "conectores") {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Conectores de Calendário (Google & Outlook)"
          subtitle="Sincronize compromissos bidirecionalmente com agendas externas."
        />
        <div className="grid gap-4 md:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Google Calendar & Google Meet</CardTitle>
              <CardDescription>
                Geração automática de links do Google Meet e bloqueio de eventos externos.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex items-center justify-between">
              <span className="text-xs text-muted-foreground">
                Sincronização OAuth 2.0 ativa
              </span>
              <Switch
                checked={googleCalSync}
                onCheckedChange={setGoogleCalSync}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Microsoft Outlook / Office 365</CardTitle>
              <CardDescription>
                Integração corporativa com Microsoft Graph Calendar e Teams.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex items-center justify-between">
              <span className="text-xs text-muted-foreground">
                Conector sob demanda
              </span>
              <Switch checked={outlookSync} onCheckedChange={setOutlookSync} />
            </CardContent>
          </Card>
        </div>
      </div>
    );
  }

  const filteredBookings = bookings.filter((b) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      b.title.toLowerCase().includes(q) ||
      b.specialist_name.toLowerCase().includes(q) ||
      (b.contact_name || "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Agenda de Compromissos"
        subtitle="Consultas, reuniões e visitas técnicas sem conflito de horário."
        primaryActionLabel="Novo Compromisso"
        primaryActionIcon={<IconPlus className="h-4 w-4" />}
        onPrimaryAction={() => {
          setErrorMsg(null);
          setShowCreateForm((v) => !v);
        }}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={fetchBookings}
            disabled={loading}
          >
            <IconRefresh className="mr-1.5 h-4 w-4" />
            Atualizar
          </Button>
        }
      />

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar por título, especialista ou cliente..."
        leftSlot={
          <div className="w-52">
            <SearchableSelect
              value={statusFilter}
              onChange={setStatusFilter}
              options={STATUS_FILTER_OPTIONS}
              placeholder="Status"
            />
          </div>
        }
      />

      {errorMsg && (
        <div className="rounded-md border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive">
          {errorMsg}
        </div>
      )}

      {showCreateForm && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Agendar Novo Compromisso</CardTitle>
            <CardDescription>
              O sistema verifica automaticamente a disponibilidade do especialista para evitar double-booking.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {matchingHoliday && (
              <div className="mb-4 rounded-md border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-600 dark:text-amber-400">
                <strong>Atenção (Feriado Nacional — BrasilAPI):</strong> A data selecionada ({matchingHoliday.date}) coincide com o feriado nacional <strong>{matchingHoliday.name}</strong>.
              </div>
            )}
            <form onSubmit={handleCreateBooking} className="grid gap-4 md:grid-cols-5">
              <div className="space-y-1.5 md:col-span-2">
                <label className="text-xs font-normal text-muted-foreground">
                  Título do Compromisso
                </label>
                <ClearableInput
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  onClear={() => setNewTitle("")}
                  placeholder="Ex.: Avaliação Clínica — Dr. Roberto"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Especialista / Agenda
                </label>
                <ClearableInput
                  value={newSpecialist}
                  onChange={(e) => setNewSpecialist(e.target.value)}
                  onClear={() => setNewSpecialist("")}
                  placeholder="Dr. Roberto"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Início (ISO)
                </label>
                <ClearableInput
                  value={newStartsAt}
                  onChange={(e) => setNewStartsAt(e.target.value)}
                  onClear={() => setNewStartsAt("2026-11-15T14:00")}
                  placeholder="2026-11-15T14:00"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Término (ISO)
                </label>
                <ClearableInput
                  value={newEndsAt}
                  onChange={(e) => setNewEndsAt(e.target.value)}
                  onClear={() => setNewEndsAt("2026-11-15T15:00")}
                  placeholder="2026-11-15T15:00"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Canal da Reunião
                </label>
                <SearchableSelect
                  value={newProvider}
                  onChange={setNewProvider}
                  options={PROVIDER_OPTIONS}
                  placeholder="Provedor"
                />
              </div>
              <div className="md:col-span-4 flex items-end justify-end gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowCreateForm(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting}>
                  {submitting ? "Verificando slot..." : "Confirmar Agendamento"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <DataTableCard>
        {filteredBookings.length === 0 ? (
          <EmptyState
            icon={<IconCalendarEvent className="h-6 w-6 text-muted-foreground" />}
            title="Nenhum compromisso agendado"
            description="Crie o primeiro agendamento ou habilite a reserva automática pelo Agente de IA."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-border bg-muted/30 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  <th className="px-4 py-3">Compromisso</th>
                  <th className="px-4 py-3">Especialista</th>
                  <th className="px-4 py-3">Início / Término</th>
                  <th className="px-4 py-3">Modalidade</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredBookings.map((b) => (
                  <tr key={b.id} className="hover:bg-muted/20">
                    <td className="px-4 py-3 font-medium text-foreground">
                      <div>{b.title}</div>
                      {b.contact_name && (
                        <div className="text-xs text-muted-foreground">
                          Cliente: {b.contact_name}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">
                      {b.specialist_name}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted-foreground">
                      <div>{new Date(b.starts_at).toLocaleString("pt-BR")}</div>
                      <div>até {new Date(b.ends_at).toLocaleTimeString("pt-BR")}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted-foreground">
                      {b.meeting_provider}
                    </td>
                    <td className="px-4 py-3 text-xs font-medium">
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            b.status === "cancelled"
                              ? "bg-rose-500"
                              : b.status === "completed" || b.status === "confirmed"
                                ? "bg-emerald-500"
                                : "bg-sky-500"
                          }`}
                        />
                        {b.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <ActionMenu>
                        <ActionMenuItem
                          icon={<IconCheck className="h-4 w-4" />}
                          label="Marcar Confirmado"
                          onClick={() => handleUpdateStatus(b.id, "confirmed")}
                        />
                        <ActionMenuItem
                          icon={<IconCheck className="h-4 w-4" />}
                          label="Marcar Concluído"
                          onClick={() => handleUpdateStatus(b.id, "completed")}
                        />
                        <ActionMenuItem
                          icon={<IconX className="h-4 w-4" />}
                          label="Cancelar Horário"
                          onClick={() => handleUpdateStatus(b.id, "cancelled")}
                        />
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          icon={<IconTrash className="h-4 w-4" />}
                          label="Excluir Registro"
                          variant="danger"
                          onClick={() => handleDeleteBooking(b.id)}
                        />
                      </ActionMenu>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    </div>
  );
};

export default ConversaBookingsView;
