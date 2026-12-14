import React, { useEffect, useState } from "react";
import { IconArrowLeft, IconCar, IconEye, IconEyeOff, IconLock, IconMail } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { updateDocumentFavicon, updateDocumentTitle, useRouter } from "@/core/router";
import { useAuth, type User } from "@/features/auth/AuthContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { carrozApi } from "./carrozApi";

const SIGNUP_SLUGS = new Set(["criar-conta", "cadastro", "registro", "register"]);

export const CarrozAuthPage: React.FC = () => {
  const { segments, navigate } = useRouter();
  const { login } = useAuth();
  const firstSegment = segments[0] || "";
  const [mode, setMode] = useState<"login" | "signup">(
    SIGNUP_SLUGS.has(firstSegment) ? "signup" : "login"
  );

  // Login state
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  // Signup self-service state
  const [fullName, setFullName] = useState("");
  const [storeName, setStoreName] = useState("");
  const [storeSlug, setStoreSlug] = useState("");
  const [whatsapp, setWhatsapp] = useState("");
  const [city, setCity] = useState("");
  const [stateUf, setStateUf] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    setMode(SIGNUP_SLUGS.has(firstSegment) ? "signup" : "login");
  }, [firstSegment]);

  useEffect(() => {
    updateDocumentTitle(mode === "signup" ? "Criar Conta — Carroz" : "Entrar — Carroz");
    updateDocumentFavicon(IconCar, "#09090b");
  }, [mode]);

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const loginRes = await AXIOS_INSTANCE.post<{ access_token: string }>("/api/v1/auth/login", {
        email: email.trim(),
        password,
      });
      const token = loginRes.data.access_token;
      localStorage.setItem("softforge_access_token", token);
      const meRes = await AXIOS_INSTANCE.get<User>("/api/v1/auth/me", {
        headers: { Authorization: `Bearer ${token}` },
      });
      login(token, meRes.data);
      navigate("/painel", { replace: true });
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Credenciais inválidas. Verifique seus dados."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignupSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await carrozApi.publicSignup({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        store_name: storeName.trim(),
        store_slug: storeSlug.trim() || undefined,
        whatsapp: whatsapp.trim() || undefined,
        city: city.trim() || undefined,
        state: stateUf.trim().toUpperCase() || undefined,
      });
      localStorage.setItem("softforge_access_token", res.access_token);
      localStorage.setItem("softforge_active_workspace_id", res.workspace_id);
      const meRes = await AXIOS_INSTANCE.get<User>("/api/v1/auth/me", {
        headers: { Authorization: `Bearer ${res.access_token}` },
      });
      login(res.access_token, meRes.data);
      navigate("/painel", { replace: true });
    } catch (err: any) {
      setErrorMsg(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Não foi possível concluir o cadastro da revenda."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-white text-neutral-950 flex flex-col">
      <header className="border-b border-neutral-200 px-6 h-16 flex items-center justify-between">
        <button
          type="button"
          onClick={() => navigate("/")}
          className="inline-flex items-center gap-2.5 text-sm font-semibold tracking-[0.18em] uppercase text-neutral-950"
        >
          <span className="inline-flex h-8 w-8 items-center justify-center bg-neutral-950 text-white">
            <IconCar size={16} stroke={1.8} />
          </span>
          CARROZ
        </button>
        <button
          type="button"
          onClick={() => navigate("/")}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-600 hover:text-neutral-950"
        >
          <IconArrowLeft size={14} />
          Vitrine
        </button>
      </header>

      <main className="flex-1 flex items-center justify-center p-6">
        <div className="w-full max-w-md border border-neutral-900 bg-white p-8">
          <div className="flex border-b border-neutral-200 mb-6">
            <button
              type="button"
              onClick={() => {
                setErrorMsg(null);
                setMode("login");
                navigate("/entrar");
              }}
              className={`flex-1 pb-3 text-xs font-semibold uppercase tracking-wider border-b-2 transition-colors ${
                mode === "login"
                  ? "border-neutral-950 text-neutral-950"
                  : "border-transparent text-neutral-400 hover:text-neutral-700"
              }`}
            >
              Entrar
            </button>
            <button
              type="button"
              onClick={() => {
                setErrorMsg(null);
                setMode("signup");
                navigate("/criar-conta");
              }}
              className={`flex-1 pb-3 text-xs font-semibold uppercase tracking-wider border-b-2 transition-colors ${
                mode === "signup"
                  ? "border-neutral-950 text-neutral-950"
                  : "border-transparent text-neutral-400 hover:text-neutral-700"
              }`}
            >
              Cadastrar
            </button>
          </div>

          <div className="mb-6">
            <h1 className="text-2xl font-semibold tracking-tight text-neutral-950">
              {mode === "login" ? "Acesso da Revenda" : "Publicar Revenda"}
            </h1>
            <p className="mt-1 text-xs text-neutral-600">
              {mode === "login"
                ? "Gerencie estoque, propostas e vendas."
                : "Sua vitrine e o painel ficam ativos imediatamente."}
            </p>
          </div>

          {errorMsg && (
            <div className="mb-4 border border-neutral-900 bg-neutral-100 px-3 py-2 text-xs text-neutral-950">
              {errorMsg}
            </div>
          )}

          {mode === "login" ? (
            <form onSubmit={handleLoginSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-neutral-700 mb-1">E-mail</label>
                <div className="relative">
                  <IconMail
                    size={15}
                    className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-400"
                  />
                  <Input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="contato@revenda.com"
                    className="pl-9 rounded-none border-neutral-300 focus-visible:ring-neutral-950"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-neutral-700 mb-1">Senha</label>
                <div className="relative">
                  <IconLock
                    size={15}
                    className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-400"
                  />
                  <Input
                    type={showPassword ? "text" : "password"}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="pl-9 pr-9 rounded-none border-neutral-300 focus-visible:ring-neutral-950"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-neutral-400 hover:text-neutral-950"
                  >
                    {showPassword ? <IconEyeOff size={15} /> : <IconEye size={15} />}
                  </button>
                </div>
              </div>

              <Button
                type="submit"
                disabled={submitting}
                className="w-full rounded-none bg-neutral-950 text-white hover:bg-neutral-800 h-10 text-xs font-semibold uppercase tracking-wider"
              >
                {submitting ? "Entrando..." : "Entrar"}
              </Button>
            </form>
          ) : (
            <form onSubmit={handleSignupSubmit} className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-neutral-700 mb-1">
                  Nome do responsável
                </label>
                <Input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Nome completo"
                  className="rounded-none border-neutral-300"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-neutral-700 mb-1">
                    Nome da revenda
                  </label>
                  <Input
                    required
                    value={storeName}
                    onChange={(e) => setStoreName(e.target.value)}
                    placeholder="Prime Motors"
                    className="rounded-none border-neutral-300"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-neutral-700 mb-1">
                    Endereço da loja
                  </label>
                  <Input
                    value={storeSlug}
                    onChange={(e) => setStoreSlug(e.target.value)}
                    placeholder="prime-motors"
                    className="rounded-none border-neutral-300"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="sm:col-span-2">
                  <label className="block text-xs font-medium text-neutral-700 mb-1">Cidade</label>
                  <Input
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    placeholder="Imperatriz"
                    className="rounded-none border-neutral-300"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-neutral-700 mb-1">UF</label>
                  <Input
                    maxLength={2}
                    value={stateUf}
                    onChange={(e) => setStateUf(e.target.value)}
                    placeholder="MA"
                    className="rounded-none border-neutral-300 uppercase"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-neutral-700 mb-1">WhatsApp</label>
                <Input
                  value={whatsapp}
                  onChange={(e) => setWhatsapp(e.target.value)}
                  placeholder="5599999998888"
                  className="rounded-none border-neutral-300"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-neutral-700 mb-1">E-mail</label>
                <Input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="contato@revenda.com"
                  className="rounded-none border-neutral-300"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-neutral-700 mb-1">Senha</label>
                <Input
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Mínimo 8 caracteres"
                  className="rounded-none border-neutral-300"
                />
              </div>

              <Button
                type="submit"
                disabled={submitting}
                className="w-full rounded-none bg-neutral-950 text-white hover:bg-neutral-800 h-10 text-xs font-semibold uppercase tracking-wider"
              >
                {submitting ? "Criando..." : "Criar"}
              </Button>
            </form>
          )}
        </div>
      </main>
    </div>
  );
};
