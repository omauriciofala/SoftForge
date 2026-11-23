import React, { useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { PageHeader } from "@/components/ui/page-header";
import { useAuth } from "@/features/auth/AuthContext";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  IconAlertTriangle,
  IconBolt,
  IconCheck,
  IconCircleCheck,
  IconCopy,
  IconQrcode,
  IconShield,
  IconShieldLock,
} from "@tabler/icons-react";

interface Plan {
  tier: string;
  name: string;
  price_cents: number;
  max_projects: number;
  max_members: number;
  features: string[];
}

interface Subscription {
  id: string;
  workspace_id?: string | null;
  plan_tier: string;
  status: string;
  max_projects: number;
  max_members: number;
  current_period_end?: string | null;
  cancel_at_period_end: boolean;
}

interface BillingInvoiceResponse {
  id: string;
  amount_cents: number;
  status: string;
  payment_method: string;
  pix_qr_code?: string | null;
  pix_copy_paste?: string | null;
  ticket_url?: string | null;
}

interface CheckoutResponse {
  subscription: Subscription;
  invoice: BillingInvoiceResponse;
  message: string;
}

export const BillingView: React.FC = () => {
  const { user } = useAuth();
  const { activeWorkspace } = useWorkspaces();
  const [plans, setPlans] = useState<Plan[]>([]);
  const [subscription, setSubscription] = useState<Subscription | null>(null);
  const [loading, setLoading] = useState(false);
  const [checkoutLoading, setCheckoutLoading] = useState(false);
  const [billingError, setBillingError] = useState<string | null>(null);
  const [payerDocument, setPayerDocument] = useState("");
  const [pixModalData, setPixModalData] = useState<BillingInvoiceResponse | null>(null);
  const [copied, setCopied] = useState(false);

  const canManageBilling =
    !activeWorkspace ||
    activeWorkspace.role === "owner" ||
    activeWorkspace.role === "admin";

  const fetchBillingData = async () => {
    if (!activeWorkspace || !canManageBilling) return;
    setLoading(true);
    setBillingError(null);
    try {
      const [plansRes, subRes] = await Promise.all([
        AXIOS_INSTANCE.get<Plan[]>("/api/v1/billing/plans"),
        AXIOS_INSTANCE.get<Subscription>("/api/v1/billing/subscription", {
          params: { workspace_id: activeWorkspace.id },
        }).catch(() => ({ data: null })),
      ]);
      setPlans(plansRes.data || []);
      if (subRes.data) {
        setSubscription(subRes.data);
      }
    } catch (err) {
      console.error("Erro ao carregar planos de billing:", err);
      setBillingError("Não foi possível carregar os planos e assinatura no momento.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchBillingData();
  }, [activeWorkspace?.id, canManageBilling]);

  const handleCheckout = async (planTier: string) => {
    if (!activeWorkspace || !canManageBilling) return;
    setCheckoutLoading(true);
    setBillingError(null);
    try {
      const cleanDoc = payerDocument.replace(/\D/g, "");
      const res = await AXIOS_INSTANCE.post<CheckoutResponse>(
        "/api/v1/billing/checkout",
        {
          target_type: "workspace",
          workspace_id: activeWorkspace.id,
          plan_tier: planTier,
          payment_method: "pix",
          payer_email: user?.email || "financeiro@softforge.local",
          ...(cleanDoc ? { payer_cpf_cnpj: cleanDoc } : {}),
        }
      );
      setSubscription(res.data.subscription);
      setPixModalData(res.data.invoice);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Erro ao processar checkout via Pix.";
      setBillingError(msg);
    } finally {
      setCheckoutLoading(false);
    }
  };

  const copyPixCode = () => {
    const code = pixModalData?.pix_copy_paste || pixModalData?.pix_qr_code;
    if (code) {
      navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 3000);
    }
  };

  return (
    <div>
      <PageHeader
        title="Pagamentos"
        subtitle="Plano ativo do workspace, consumo de quotas e pagamentos via Pix."
        hideSliceSettings
      />

      <div className="mt-5 space-y-6">
        {!canManageBilling ? (
          <Card className="border-border">
            <CardContent className="py-8 flex items-start gap-3">
              <IconShieldLock size={20} className="text-muted-foreground shrink-0 mt-0.5" />
              <div className="space-y-1">
                <p className="text-sm font-semibold text-foreground">
                  Acesso restrito à gestão financeira
                </p>
                <p className="text-xs text-muted-foreground">
                  Apenas proprietários e administradores (<strong>owner</strong> ou{" "}
                  <strong>admin</strong>) podem visualizar e alterar planos ou cobranças deste workspace.
                </p>
              </div>
            </CardContent>
          </Card>
        ) : (
          <>
            {billingError && (
              <div className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                <IconAlertTriangle size={14} className="shrink-0 mt-0.5" />
                <span>{billingError}</span>
              </div>
            )}

            <Card className="border-border">
              <CardContent className="py-4 flex flex-col sm:flex-row sm:items-end justify-between gap-4">
                <div className="space-y-1">
                  <p className="text-xs font-medium text-foreground">
                    Dados fiscais para emissão Pix (Opcional)
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    E-mail pagador: <strong>{user?.email || "não informado"}</strong>
                  </p>
                </div>
                <div className="w-full sm:w-64 space-y-1">
                  <label
                    htmlFor="billing-payer-doc"
                    className="text-xs font-normal text-muted-foreground block"
                  >
                    CPF ou CNPJ do Pagador
                  </label>
                  <ClearableInput
                    id="billing-payer-doc"
                    value={payerDocument}
                    onChange={(e) => setPayerDocument(e.target.value)}
                    onClear={() => setPayerDocument("")}
                    placeholder="Somente números"
                  />
                </div>
              </CardContent>
            </Card>

            {/* Modal / Card de Checkout Pix */}
            {pixModalData && (
              <Card className="border-primary/50 bg-primary/5 shadow-md">
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-lg flex items-center gap-2 text-primary">
                      <IconQrcode className="h-5 w-5" />
                      Pague com Pix Instantâneo
                    </CardTitle>
                    <Button variant="ghost" size="sm" onClick={() => setPixModalData(null)}>
                      Fechar
                    </Button>
                  </div>
                  <CardDescription>
                    Escaneie o QR Code no aplicativo do seu banco ou use a chave Copia e Cola para liberação imediata.
                  </CardDescription>
                </CardHeader>
                <CardContent className="flex flex-col md:flex-row items-center gap-6">
                  <div className="bg-white p-3 rounded-lg border shadow-sm flex items-center justify-center w-48 h-48 shrink-0">
                    {pixModalData.pix_qr_code ? (
                      <img
                        src={
                          pixModalData.pix_qr_code.startsWith("data:")
                            ? pixModalData.pix_qr_code
                            : `data:image/png;base64,${pixModalData.pix_qr_code}`
                        }
                        alt="QR Code Pix"
                        className="w-full h-full object-contain"
                      />
                    ) : (
                      <div className="text-center p-4">
                        <IconQrcode className="w-16 h-16 text-primary mx-auto mb-2" />
                        <span className="text-[10px] text-muted-foreground">
                          Pix Transparente SoftForge
                        </span>
                      </div>
                    )}
                  </div>

                  <div className="space-y-3 w-full">
                    <label className="text-xs font-normal text-muted-foreground">
                      Código Copia e Cola
                    </label>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        readOnly
                        value={
                          pixModalData.pix_copy_paste ||
                          pixModalData.pix_qr_code ||
                          "00020126580014br.gov.bcb.pix0136softforge-checkout-demo"
                        }
                        className="w-full font-mono text-xs bg-background border rounded px-3 py-2"
                      />
                      <Button onClick={copyPixCode} variant="outline" className="shrink-0 gap-1.5">
                        {copied ? (
                          <IconCheck className="h-4 w-4 text-green-500" />
                        ) : (
                          <IconCopy className="h-4 w-4" />
                        )}
                        {copied ? "Copiado!" : "Copiar"}
                      </Button>
                    </div>
                    <p className="text-xs text-muted-foreground flex items-center gap-1.5">
                      <IconShield className="h-3.5 w-3.5 text-primary" />
                      Pagamento seguro e processado com baixa latência pelo gateway do framework.
                    </p>
                  </div>
                </CardContent>
              </Card>
            )}

            {loading ? (
              <div className="flex justify-center py-12">
                <div className="h-8 w-8 animate-spin rounded-full border-4 border-primary border-t-transparent" />
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                {plans.map((plan) => {
                  const isCurrent = subscription?.plan_tier === plan.tier;
                  const priceFormatted = (plan.price_cents / 100).toLocaleString("pt-BR", {
                    style: "currency",
                    currency: "BRL",
                  });

                  return (
                    <Card
                      key={plan.tier}
                      className={`relative flex flex-col justify-between transition-shadow hover:shadow-md ${
                        isCurrent ? "border-primary shadow-sm" : ""
                      }`}
                    >
                      <CardHeader>
                        <div className="flex items-center justify-between gap-2">
                          <CardTitle className="text-xl font-bold">{plan.name}</CardTitle>
                          {isCurrent && (
                            <span className="text-[11px] font-semibold text-primary">
                              Plano ativo
                            </span>
                          )}
                        </div>
                        <CardDescription className="text-xs">
                          {plan.tier === "enterprise"
                            ? "Escalabilidade máxima para operações corporativas com IA."
                            : plan.tier === "pro"
                              ? "Ideal para startups e times em crescimento acelerado."
                              : "Para projetos individuais e prototipagem ágil."}
                        </CardDescription>
                        <div className="mt-4">
                          <span className="text-3xl font-extrabold tracking-tight">
                            {priceFormatted}
                          </span>
                          <span className="text-xs text-muted-foreground ml-1">/mês</span>
                        </div>
                      </CardHeader>
                      <CardContent className="space-y-4">
                        <div className="space-y-2 border-t pt-4 text-xs">
                          <div className="flex items-center gap-2">
                            <IconCheck className="h-4 w-4 text-primary shrink-0" />
                            <span>Até {plan.max_projects} Projetos simultâneos</span>
                          </div>
                          <div className="flex items-center gap-2">
                            <IconCheck className="h-4 w-4 text-primary shrink-0" />
                            <span>Até {plan.max_members} Membros na equipe</span>
                          </div>
                          {plan.features.map((feat) => (
                            <div key={feat} className="flex items-center gap-2">
                              <IconCheck className="h-4 w-4 text-primary shrink-0" />
                              <span>{feat}</span>
                            </div>
                          ))}
                        </div>
                      </CardContent>
                      <CardFooter>
                        <Button
                          className="w-full gap-2"
                          variant={isCurrent ? "outline" : "default"}
                          disabled={isCurrent || checkoutLoading}
                          onClick={() => handleCheckout(plan.tier)}
                        >
                          {isCurrent ? (
                            <>
                              <IconCircleCheck className="h-4 w-4 text-primary" />
                              Plano Atual
                            </>
                          ) : (
                            <>
                              <IconBolt className="h-4 w-4" />
                              Assinar via Pix
                            </>
                          )}
                        </Button>
                      </CardFooter>
                    </Card>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};
