export interface SwissPaletteTokenSpec {
  role: string;
  lightClass: string;
  lightHex: string;
  darkClass: string;
  darkHex: string;
  cssVar: string;
}

export const SWISS_PALETTE_TOKENS: SwissPaletteTokenSpec[] = [
  {
    role: "Fundo Principal",
    lightClass: "stone-50",
    lightHex: "#fafaf9",
    darkClass: "stone-950",
    darkHex: "#0c0a09",
    cssVar: "--swiss-bg",
  },
  {
    role: "Superfície Secundária",
    lightClass: "stone-100",
    lightHex: "#f5f5f4",
    darkClass: "stone-900",
    darkHex: "#1c1917",
    cssVar: "--swiss-surface",
  },
  {
    role: "Divisor e Borda",
    lightClass: "stone-200",
    lightHex: "#e7e5e4",
    darkClass: "stone-800",
    darkHex: "#292524",
    cssVar: "--swiss-border",
  },
  {
    role: "Borda de Ênfase",
    lightClass: "stone-300",
    lightHex: "#d6d3d1",
    darkClass: "stone-700",
    darkHex: "#44403c",
    cssVar: "--swiss-border-strong",
  },
  {
    role: "Texto Secundário",
    lightClass: "stone-600",
    lightHex: "#57534e",
    darkClass: "stone-400",
    darkHex: "#a8a29e",
    cssVar: "--swiss-muted",
  },
  {
    role: "Texto Primário",
    lightClass: "stone-900",
    lightHex: "#1c1917",
    darkClass: "stone-50",
    darkHex: "#fafaf9",
    cssVar: "--swiss-ink",
  },
  {
    role: "Ação Primária",
    lightClass: "stone-900",
    lightHex: "#1c1917",
    darkClass: "stone-50",
    darkHex: "#fafaf9",
    cssVar: "--swiss-accent",
  },
];

export const SWISS_DESIGN_MD_RAW = `# SoftForge 2ª Geração — Design Suíço (SWISS_DESIGN.md)

> **Sistema de Design Oficial para Frontends Independentes (\`/d/suico-design\`)**
> **Aplicação de Referência:** \`carroz.redepronta.com\` (Site Público, Autenticação e Painel da Loja)

---

## 1. Princípios do Estilo Tipográfico Internacional

1. **Rigor Geométrico e Grid de 12 Colunas:** toda composição deriva de alinhamentos explícitos em grid de 12 colunas no desktop (4 colunas no tablet e coluna única estruturada no mobile) com divisores lineares \`1px solid\`.
2. **Bordas Retas e Planos Limpos:** cantos retos (\`0px\` ou no máximo \`2px\`), zero gradientes decorativos, zero sombras difusas e zero cartões flutuantes desnecessários. A hierarquia nasce de escala tipográfica, espaçamento e contraste.
3. **Fotografia como Único Ponto de Cor:** a interface permanece estritamente monocromática na escala \`stone\`. Imagens de produtos ou veículos fornecem toda a carga cromática da página.
4. **Consistência entre Site Público e Painel:** tanto as páginas públicas quanto o painel operacional da loja cliente usam a mesma linguagem visual suíça.

---

## 2. Paleta Monocromática \`stone\` (Modo Claro e Modo Escuro)

O sistema adota **Modo Claro** como padrão inicial e oferece alternância opcional para **Modo Escuro**, persistida localmente sem alterar a arquitetura de contraste.

| Papel Visual | Token Modo Claro (Padrão) | Hex Claro | Token Modo Escuro (Opcional) | Hex Escuro |
| :--- | :--- | :--- | :--- | :--- |
| **Fundo Principal** | \`stone-50\` | \`#fafaf9\` | \`stone-950\` | \`#0c0a09\` |
| **Superfície Secundária** | \`stone-100\` | \`#f5f5f4\` | \`stone-900\` | \`#1c1917\` |
| **Divisor e Borda** | \`stone-200\` | \`#e7e5e4\` | \`stone-800\` | \`#292524\` |
| **Borda de Ênfase** | \`stone-300\` | \`#d6d3d1\` | \`stone-700\` | \`#44403c\` |
| **Texto Secundário** | \`stone-600\` | \`#57534e\` | \`stone-400\` | \`#a8a29e\` |
| **Texto Primário** | \`stone-900\` | \`#1c1917\` | \`stone-50\` | \`#fafaf9\` |
| **Ação Primária** | Fundo \`stone-900\` · Texto \`stone-50\` | \`#1c1917\` | Fundo \`stone-50\` · Texto \`stone-950\` | \`#fafaf9\` |

---

## 3. Tipografia e Métricas Tabulares

- **Fonte Editorial e Interface:** \`IBM Plex Sans\` (\`400\`, \`500\`, \`600\`, \`700\`) para títulos (\`tracking-tight\`), navegação e texto corrido (\`14px\`–\`16px\`).
- **Fonte Técnica e Numérica:** \`IBM Plex Mono\` (\`400\`, \`500\`, \`600\`) com \`font-variant-numeric: tabular-nums\` obrigatória em preços pedidos, Tabela FIPE, margens líquidas, comissões, quilometragem, ano, placas, datas e contadores de estoque.

---

## 4. Padrões de Layout — Site Público

1. **Cabeçalho Editorial (\`64px\`):** marca em caixa alta com \`tracking-widest\`, busca concisa, alternador de tema (\`Claro\` e \`Escuro\`) e ações \`Entrar\`, \`Criar Conta\` ou \`Painel\`.
2. **Faixa de Filtros em Grid 12:** campos retos de altura uniforme (\`40px\`), rótulos em \`11px uppercase tracking-wider\` e zero ícones decorativos em excesso.
3. **Card de Veículo (\`16:10\`):** borda \`1px\`, foto em destaque colorido, modelo editorial e preço em \`IBM Plex Mono\`.
4. **Ficha do Veículo e Proposta:** galeria com miniaturas lineares, tabela técnica chave-valor dividida por fios \`1px\`, referência FIPE explícita, botão direto WhatsApp e formulário estruturado com opção de troca.

---

## 5. Padrões de Layout — Painel da Loja (\`/painel\`)

1. **Sidebar Fixa Monocromática (\`224px\`):** marca da revenda, links enxutos (\`Estoque\`, \`Leads\`, \`Propostas\`, \`Vendas\`, \`Loja\`), atalho para abrir a vitrine pública e alternador de tema.
2. **Faixa de Indicadores:** métricas em linha única dividida por bordas verticais \`1px\`, rótulo curto em caixa alta e número em \`IBM Plex Mono\`.
3. **Tabelas Densas e Ações:** cabeçalho \`11px uppercase\`, linhas \`44px\`, números alinhados à direita com \`tabular-nums\`, ações diretas sem ruído visual.
4. **Formulários e Modais:** fundo reto, inputs com borda \`1px\` sem sombras difusas e botões primários sólidos em alto contraste.
`;
