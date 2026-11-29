export type EmojiCategoryId =
  | "smileys"
  | "gestures"
  | "hearts"
  | "nature"
  | "food"
  | "activities"
  | "objects"
  | "symbols";

export interface EmojiCatalogItem {
  emoji: string;
  name: string;
  keywords: string;
  category: EmojiCategoryId;
}

export interface EmojiCategoryMeta {
  id: EmojiCategoryId;
  label: string;
}

export const EMOJI_CATEGORIES: EmojiCategoryMeta[] = [
  { id: "smileys", label: "Rostos" },
  { id: "gestures", label: "Gestos" },
  { id: "hearts", label: "Corações" },
  { id: "nature", label: "Natureza" },
  { id: "food", label: "Comida" },
  { id: "activities", label: "Comemoração" },
  { id: "objects", label: "Trabalho" },
  { id: "symbols", label: "Símbolos" },
];

export const EMOJI_CATALOG_PT_BR: EmojiCatalogItem[] = [
  // Rostos
  { emoji: "😀", name: "Sorriso aberto", keywords: "feliz sorriso alegre rindo", category: "smileys" },
  { emoji: "😃", name: "Sorriso largo", keywords: "feliz contente sorriso", category: "smileys" },
  { emoji: "😄", name: "Rosto sorridente", keywords: "alegria risada feliz", category: "smileys" },
  { emoji: "😁", name: "Sorriso radiante", keywords: "dentes feliz animado", category: "smileys" },
  { emoji: "😅", name: "Sorriso nervoso", keywords: "suor alivio ufa", category: "smileys" },
  { emoji: "😂", name: "Chorando de rir", keywords: "rir gargalhada kkk engracado", category: "smileys" },
  { emoji: "🤣", name: "Rolando de rir", keywords: "muito engracado gargalhada kkk", category: "smileys" },
  { emoji: "😊", name: "Sorriso simpático", keywords: "gentil corado feliz obrigado", category: "smileys" },
  { emoji: "😇", name: "Anjinho", keywords: "inocente santo anjo bom", category: "smileys" },
  { emoji: "🙂", name: "Sorriso leve", keywords: "ok tranquilo sorriso", category: "smileys" },
  { emoji: "😉", name: "Piscadinha", keywords: "piscar combinando cumplicidade", category: "smileys" },
  { emoji: "😌", name: "Aliviado", keywords: "paz calmo tranquilo", category: "smileys" },
  { emoji: "😍", name: "Apaixonado", keywords: "amor olhos coracao amei", category: "smileys" },
  { emoji: "🥰", name: "Carinhoso", keywords: "amor fofo carinho coracoes", category: "smileys" },
  { emoji: "😘", name: "Mandando beijo", keywords: "beijo carinho amor", category: "smileys" },
  { emoji: "😋", name: "Delícia", keywords: "fome gostoso saboroso", category: "smileys" },
  { emoji: "😜", name: "Brincalhão", keywords: "lingua piscada zoeira", category: "smileys" },
  { emoji: "🤪", name: "Maluco", keywords: "doido divertido animado", category: "smileys" },
  { emoji: "😎", name: "Estiloso", keywords: "oculos legal top show", category: "smileys" },
  { emoji: "🤩", name: "Encantado", keywords: "estrela incrivel uau", category: "smileys" },
  { emoji: "🥳", name: "Festejando", keywords: "festa aniversario parabens", category: "smileys" },
  { emoji: "🤔", name: "Pensando", keywords: "duvida pensando refletindo sera", category: "smileys" },
  { emoji: "🤨", name: "Desconfiado", keywords: "suspeito sobrancelha estranho", category: "smileys" },
  { emoji: "😐", name: "Neutro", keywords: "serio sem expressao", category: "smileys" },
  { emoji: "😑", name: "Sem palavras", keywords: "entediado serio", category: "smileys" },
  { emoji: "🙄", name: "Revirando os olhos", keywords: "paciencia ironia", category: "smileys" },
  { emoji: "😏", name: "Sorriso maroto", keywords: "ironico esperto", category: "smileys" },
  { emoji: "😔", name: "Cabisbaixo", keywords: "triste chateado desculpa", category: "smileys" },
  { emoji: "😴", name: "Dormindo", keywords: "sono cansado boa noite", category: "smileys" },
  { emoji: "😷", name: "Máscara", keywords: "saude doente gripe", category: "smileys" },
  { emoji: "🤒", name: "Febre", keywords: "doente termometro", category: "smileys" },
  { emoji: "🤯", name: "Cabeça explodindo", keywords: "chocado surpreso mente", category: "smileys" },
  { emoji: "😳", name: "Corado surpreso", keywords: "vergonha surpresa", category: "smileys" },
  { emoji: "🥺", name: "Olhinhos pidões", keywords: "por favor fofo triste", category: "smileys" },
  { emoji: "😮", name: "Surpreso", keywords: "uau boca aberta espanto", category: "smileys" },
  { emoji: "😲", name: "Chocado", keywords: "espantado impressionado", category: "smileys" },
  { emoji: "😢", name: "Chorando", keywords: "triste lagrima pena", category: "smileys" },
  { emoji: "😭", name: "Chorando muito", keywords: "pranto triste socorro", category: "smileys" },
  { emoji: "😤", name: "Bufando", keywords: "bravo irritado determinado", category: "smileys" },
  { emoji: "😠", name: "Bravo", keywords: "raiva irritado zangado", category: "smileys" },
  { emoji: "😡", name: "Furioso", keywords: "muito bravo raiva vermelho", category: "smileys" },
  { emoji: "😱", name: "Aterrorizado", keywords: "medo susto grito", category: "smileys" },
  { emoji: "🤗", name: "Abraço", keywords: "abracar carinho acolhimento", category: "smileys" },
  { emoji: "🤫", name: "Silêncio", keywords: "segredo shh quieto", category: "smileys" },
  { emoji: "🤭", name: "Ops", keywords: "risadinha boca surpresa", category: "smileys" },
  { emoji: "🫡", name: "Continência", keywords: "sim senhor respeito combinado", category: "smileys" },
  { emoji: "🫠", name: "Derretendo", keywords: "calor vergonha cansaco", category: "smileys" },

  // Gestos
  { emoji: "👍", name: "Joinha", keywords: "ok sim positivo aprovado legal curti", category: "gestures" },
  { emoji: "👎", name: "Negativo", keywords: "nao reprovado ruim", category: "gestures" },
  { emoji: "👏", name: "Palmas", keywords: "parabens aplausos bravo", category: "gestures" },
  { emoji: "🙌", name: "Mãos para o alto", keywords: "viva comemorar aleluia", category: "gestures" },
  { emoji: "🙏", name: "Mãos juntas", keywords: "obrigado por favor gratidao amem", category: "gestures" },
  { emoji: "🤝", name: "Aperto de mão", keywords: "acordo fechado parceria negocio", category: "gestures" },
  { emoji: "👌", name: "Perfeito", keywords: "ok perfeito certo beleza", category: "gestures" },
  { emoji: "✌️", name: "Paz e amor", keywords: "vitoria dois paz", category: "gestures" },
  { emoji: "🤞", name: "Dedos cruzados", keywords: "sorte torcendo tomara", category: "gestures" },
  { emoji: "👋", name: "Tchau / Oi", keywords: "oi ola tchau aceno bom dia", category: "gestures" },
  { emoji: "💪", name: "Força", keywords: "foco forca treino energia", category: "gestures" },
  { emoji: "🫶", name: "Coração com mãos", keywords: "amor carinho gratidao", category: "gestures" },
  { emoji: "👆", name: "Apontando cima", keywords: "acima veja olha", category: "gestures" },
  { emoji: "👇", name: "Apontando baixo", keywords: "abaixo link aqui", category: "gestures" },
  { emoji: "👉", name: "Apontando direita", keywords: "proximo veja aqui", category: "gestures" },
  { emoji: "✍️", name: "Escrevendo", keywords: "anotando assinando contrato", category: "gestures" },
  { emoji: "👀", name: "Olhos", keywords: "olhando atento de olho observando", category: "gestures" },
  { emoji: "🧠", name: "Cérebro", keywords: "ideia inteligente pensar ia", category: "gestures" },

  // Corações
  { emoji: "❤️", name: "Coração vermelho", keywords: "amor amo coracao gostei", category: "hearts" },
  { emoji: "🧡", name: "Coração laranja", keywords: "carinho energia", category: "hearts" },
  { emoji: "💛", name: "Coração amarelo", keywords: "amizade ouro alegria", category: "hearts" },
  { emoji: "💚", name: "Coração verde", keywords: "esperanca whatsapp saude", category: "hearts" },
  { emoji: "💙", name: "Coração azul", keywords: "confianca azul", category: "hearts" },
  { emoji: "💜", name: "Coração roxo", keywords: "carinho roxo", category: "hearts" },
  { emoji: "🖤", name: "Coração preto", keywords: "preto luto estilo", category: "hearts" },
  { emoji: "🤍", name: "Coração branco", keywords: "paz puro branco", category: "hearts" },
  { emoji: "💖", name: "Coração brilhante", keywords: "amor brilho especial", category: "hearts" },
  { emoji: "💯", name: "Cem por cento", keywords: "100 perfeito total nota dez", category: "hearts" },
  { emoji: "💢", name: "Irritação", keywords: "raiva veia", category: "hearts" },
  { emoji: "💥", name: "Explosão", keywords: "bum impacto novidade", category: "hearts" },
  { emoji: "✨", name: "Brilhos", keywords: "magia novo destaque ia especial", category: "hearts" },
  { emoji: "🔥", name: "Fogo", keywords: "quente top incrivel bomba", category: "hearts" },
  { emoji: "⭐", name: "Estrela", keywords: "favorito destaque nota cinco", category: "hearts" },
  { emoji: "🌟", name: "Estrela brilhante", keywords: "sucesso destaque brilho", category: "hearts" },

  // Natureza
  { emoji: "☀️", name: "Sol", keywords: "bom dia sol calor verao", category: "nature" },
  { emoji: "🌤️", name: "Sol entre nuvens", keywords: "clima tempo bom", category: "nature" },
  { emoji: "🌧️", name: "Chuva", keywords: "chovendo tempo ruim", category: "nature" },
  { emoji: "⚡", name: "Raio", keywords: "rapido energia urgente flash", category: "nature" },
  { emoji: "🌙", name: "Lua", keywords: "boa noite madrugada sono", category: "nature" },
  { emoji: "🌈", name: "Arco-íris", keywords: "cores alegria esperanca", category: "nature" },
  { emoji: "🌸", name: "Flor de cerejeira", keywords: "flor primavera bonito", category: "nature" },
  { emoji: "🌹", name: "Rosa", keywords: "flor amor romantico", category: "nature" },
  { emoji: "🍀", name: "Trevo de 4 folhas", keywords: "sorte sucesso", category: "nature" },
  { emoji: "🌱", name: "Broto", keywords: "crescimento novo inicio", category: "nature" },
  { emoji: "🐶", name: "Cachorro", keywords: "pet dog auau", category: "nature" },
  { emoji: "🐱", name: "Gato", keywords: "pet cat miau", category: "nature" },

  // Comida
  { emoji: "☕", name: "Café", keywords: "cafe bom dia pausa energia", category: "food" },
  { emoji: "🍵", name: "Chá", keywords: "cha calma bebida", category: "food" },
  { emoji: "🍕", name: "Pizza", keywords: "almoco jantar lanche", category: "food" },
  { emoji: "🍔", name: "Hambúrguer", keywords: "lanche comida", category: "food" },
  { emoji: "🍰", name: "Bolo", keywords: "festa aniversario doce", category: "food" },
  { emoji: "🎂", name: "Bolo de aniversário", keywords: "parabens aniversario velas", category: "food" },
  { emoji: "🍻", name: "Brinde", keywords: "cerveja sexta comemorar saude", category: "food" },
  { emoji: "🥂", name: "Taças brindando", keywords: "brinde comemoracao sucesso", category: "food" },

  // Comemoração
  { emoji: "🎉", name: "Confete", keywords: "festa parabens comemorar sucesso", category: "activities" },
  { emoji: "🎊", name: "Serpentina", keywords: "festa celebracao", category: "activities" },
  { emoji: "🏆", name: "Troféu", keywords: "campeao vitoria meta batida", category: "activities" },
  { emoji: "🥇", name: "Medalha de ouro", keywords: "primeiro lugar campeao", category: "activities" },
  { emoji: "🎯", name: "Alvo", keywords: "meta foco objetivo acertou", category: "activities" },
  { emoji: "🚀", name: "Foguete", keywords: "lancamento rapido crescimento decolar", category: "activities" },
  { emoji: "🎵", name: "Música", keywords: "som audio melodia", category: "activities" },
  { emoji: "🎁", name: "Presente", keywords: "brinde oferta surpresa", category: "activities" },

  // Trabalho e Objetos
  { emoji: "📱", name: "Celular", keywords: "telefone whatsapp ligar contato", category: "objects" },
  { emoji: "💻", name: "Notebook", keywords: "computador sistema trabalho", category: "objects" },
  { emoji: "📞", name: "Telefone", keywords: "ligacao atendimento suporte", category: "objects" },
  { emoji: "📧", name: "E-mail", keywords: "mensagem email correio", category: "objects" },
  { emoji: "📄", name: "Documento", keywords: "arquivo contrato pdf nota", category: "objects" },
  { emoji: "📎", name: "Clipe", keywords: "anexo arquivo enviar", category: "objects" },
  { emoji: "📌", name: "Alfinete", keywords: "fixado importante lembrete", category: "objects" },
  { emoji: "📅", name: "Calendário", keywords: "agenda data reuniao prazo", category: "objects" },
  { emoji: "⏰", name: "Despertador", keywords: "hora prazo urgente lembrete", category: "objects" },
  { emoji: "⏳", name: "Ampulheta", keywords: "aguardando carregando tempo", category: "objects" },
  { emoji: "💰", name: "Saco de dinheiro", keywords: "valor pagamento boleto pix", category: "objects" },
  { emoji: "💳", name: "Cartão", keywords: "pagamento credito debito", category: "objects" },
  { emoji: "🧾", name: "Comprovante", keywords: "recibo nota fiscal pagamento", category: "objects" },
  { emoji: "🔒", name: "Cadeado", keywords: "seguranca privado fechado", category: "objects" },
  { emoji: "🔑", name: "Chave", keywords: "acesso senha solucao", category: "objects" },
  { emoji: "🛠️", name: "Ferramentas", keywords: "manutencao suporte tecnico ajuste", category: "objects" },
  { emoji: "📦", name: "Caixa", keywords: "entrega pedido envio pacote", category: "objects" },
  { emoji: "🚚", name: "Caminhão", keywords: "frete entrega transporte", category: "objects" },
  { emoji: "📍", name: "Localização", keywords: "endereco mapa lugar", category: "objects" },
  { emoji: "💡", name: "Lâmpada", keywords: "ideia dica solucao", category: "objects" },
  { emoji: "🔔", name: "Sino", keywords: "notificacao alerta aviso", category: "objects" },

  // Símbolos
  { emoji: "✅", name: "Confirmado", keywords: "ok pronto feito concluido certo sim", category: "symbols" },
  { emoji: "❌", name: "Erro / Cancelado", keywords: "nao erro cancelar proibido", category: "symbols" },
  { emoji: "⚠️", name: "Alerta", keywords: "atencao cuidado aviso importante", category: "symbols" },
  { emoji: "ℹ️", name: "Informação", keywords: "info detalhe ajuda", category: "symbols" },
  { emoji: "❓", name: "Interrogação", keywords: "duvida pergunta o que", category: "symbols" },
  { emoji: "❗", name: "Exclamação", keywords: "urgente atencao importante", category: "symbols" },
  { emoji: "🔴", name: "Círculo vermelho", keywords: "urgente erro parado", category: "symbols" },
  { emoji: "🟡", name: "Círculo amarelo", keywords: "pendente atencao aguardando", category: "symbols" },
  { emoji: "🟢", name: "Círculo verde", keywords: "online ativo liberado ok", category: "symbols" },
  { emoji: "🔵", name: "Círculo azul", keywords: "info azul", category: "symbols" },
  { emoji: "➡️", name: "Seta direita", keywords: "ir proximo passo", category: "symbols" },
  { emoji: "🔄", name: "Atualizar", keywords: "sincronizar repetir trocar", category: "symbols" },
];

const RECENT_EMOJIS_STORAGE_PREFIX = "softforge:recent_emojis:";
const MAX_RECENT_EMOJIS = 24;

function normalizeSearchText(raw: string): string {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

export function searchEmojiCatalog(query: string): EmojiCatalogItem[] {
  const clean = normalizeSearchText(query);
  if (!clean) return EMOJI_CATALOG_PT_BR;
  const terms = clean.split(/\s+/).filter(Boolean);
  return EMOJI_CATALOG_PT_BR.filter((item) => {
    const haystack = normalizeSearchText(`${item.name} ${item.keywords} ${item.emoji}`);
    return terms.every((t) => haystack.includes(t));
  });
}

export function getRecentEmojis(scopeKey = "global"): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(`${RECENT_EMOJIS_STORAGE_PREFIX}${scopeKey}`);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? parsed.filter((v): v is string => typeof v === "string" && v.length > 0).slice(0, MAX_RECENT_EMOJIS)
      : [];
  } catch {
    return [];
  }
}

export function recordRecentEmoji(emoji: string, scopeKey = "global"): string[] {
  const clean = emoji.trim();
  if (!clean) return getRecentEmojis(scopeKey);
  const current = getRecentEmojis(scopeKey).filter((item) => item !== clean);
  const next = [clean, ...current].slice(0, MAX_RECENT_EMOJIS);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(`${RECENT_EMOJIS_STORAGE_PREFIX}${scopeKey}`, JSON.stringify(next));
    } catch {
      // ignora indisponibilidade de storage
    }
  }
  return next;
}
