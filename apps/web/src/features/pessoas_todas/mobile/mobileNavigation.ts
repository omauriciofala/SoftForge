import { useCallback, useMemo } from "react";
import { useRouter } from "@/core/router";

export type PessoasMobileSection =
  "todas" | "colaboradores" | "clientes" | "fornecedores" | "contatos" | "grupos";

/** Endereços canônicos de cada página; os mesmos do computador. */
export const PESSOAS_SECTION_PATHS: Record<PessoasMobileSection, string> = {
  todas: "/pes/todas",
  colaboradores: "/pes/colab",
  clientes: "/pes/clientes",
  fornecedores: "/pes/fornec",
  contatos: "/pes/contatos",
  grupos: "/pes/grupos",
};

const PARAM_KEYS = ["lista", "grupo", "pessoa", "dados", "form"] as const;

export interface PessoasMobileLocation {
  /** `/pes/todas` abre os quadros; com `lista`, a lista de todas as pessoas. */
  lista?: string;
  grupo?: string;
  /** Pessoa com a ficha aberta. */
  pessoa?: string;
  /** Pessoa com a folha de copiar dados aberta. */
  dados?: string;
  form?: string;
}

export function buildPessoasMobilePath(
  section: PessoasMobileSection,
  location: PessoasMobileLocation = {}
): string {
  const params = new URLSearchParams();
  for (const key of PARAM_KEYS) {
    const value = location[key];
    if (value) params.set(key, value);
  }
  const query = params.toString();
  return `${PESSOAS_SECTION_PATHS[section]}${query ? `?${query}` : ""}`;
}

/** Tela acima da atual, usada quando não há de onde voltar (link direto ou página recarregada). */
export function getPessoasMobileParentPath(
  section: PessoasMobileSection,
  location: PessoasMobileLocation
): string {
  for (const key of ["form", "dados", "pessoa", "grupo", "lista"] as const) {
    if (location[key]) return buildPessoasMobilePath(section, { ...location, [key]: undefined });
  }
  return section === "todas" ? "/home" : PESSOAS_SECTION_PATHS.todas;
}

const OPENED_FROM_PESSOAS = { pessoasMobile: true };

function wasOpenedFromPessoas(): boolean {
  return Boolean((window.history.state as { pessoasMobile?: boolean } | null)?.pessoasMobile);
}

/**
 * Cada tela do celular é uma entrada do histórico, para o Voltar do aparelho e o do
 * cabeçalho levarem ao mesmo lugar.
 */
export function usePessoasMobileNavigation(section: PessoasMobileSection) {
  const { search, navigate } = useRouter();

  const location = useMemo<PessoasMobileLocation>(() => {
    const params = new URLSearchParams(search);
    return Object.fromEntries(PARAM_KEYS.map((key) => [key, params.get(key) || undefined]));
  }, [search]);

  const open = useCallback(
    (
      target: PessoasMobileLocation,
      options: { section?: PessoasMobileSection; replace?: boolean } = {}
    ) => {
      const keepsOrigin = options.replace ? wasOpenedFromPessoas() : true;
      navigate(buildPessoasMobilePath(options.section ?? section, target), {
        replace: options.replace,
      });
      if (keepsOrigin) window.history.replaceState(OPENED_FROM_PESSOAS, "");
    },
    [navigate, section]
  );

  const goBack = useCallback(() => {
    if (wasOpenedFromPessoas()) window.history.back();
    else navigate(getPessoasMobileParentPath(section, location), { replace: true });
  }, [navigate, section, location]);

  return { location, open, goBack };
}
