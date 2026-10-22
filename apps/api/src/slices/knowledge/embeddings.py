import hashlib
import math
import re

EMBEDDING_DIMENSIONS = 1536


def chunk_text(
    text: str,
    max_chunk_size: int = 500,
    overlap: int = 50,
) -> list[str]:
    """Segmenta o texto em blocos menores (chunks) preservando parágrafos e sobreposição contextual."""
    cleaned = text.strip()
    if not cleaned:
        return []

    # Divide por parágrafos primeiro
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    if not paragraphs:
        paragraphs = [cleaned]

    chunks: list[str] = []
    current_chunk = ""

    for paragraph in paragraphs:
        if len(paragraph) > max_chunk_size:
            # Parágrafo muito grande: divide por sentenças
            sentences = re.split(r"(?<=[.!?])\s+", paragraph)
            for sentence in sentences:
                if not sentence.strip():
                    continue
                if len(current_chunk) + len(sentence) + 1 <= max_chunk_size:
                    current_chunk = f"{current_chunk} {sentence}".strip()
                else:
                    if current_chunk:
                        chunks.append(current_chunk)
                        # Mantém a ponta final como sobreposição
                        current_chunk = current_chunk[-overlap:].strip() + " " + sentence.strip()
                    else:
                        chunks.append(sentence.strip())
        else:
            if len(current_chunk) + len(paragraph) + 1 <= max_chunk_size:
                current_chunk = f"{current_chunk}\n\n{paragraph}".strip()
            else:
                if current_chunk:
                    chunks.append(current_chunk)
                    current_chunk = current_chunk[-overlap:].strip() + "\n\n" + paragraph
                else:
                    chunks.append(paragraph)

    if current_chunk.strip():
        chunks.append(current_chunk.strip())

    return chunks


def generate_embedding(text: str, dim: int = EMBEDDING_DIMENSIONS) -> list[float]:
    """Gera um vetor normalizado de embedding para o texto fornecido.

    Utiliza projeção determinística normalizada L2 para ambiente local/testes sem exigir
    chaves de API externas pagas, garantindo que textos com palavras similares tenham
    alta similaridade de cosseno.
    """
    words = re.findall(r"\w+", text.lower())
    if not words:
        vec = [0.0] * dim
        vec[0] = 1.0
        return vec

    vec = [0.0] * dim
    for word in words:
        h = int(hashlib.sha256(word.encode("utf-8")).hexdigest(), 16)
        idx = h % dim
        vec[idx] += 5.0
        # Trigramas para similaridade de subpalavras/radicais
        for i in range(len(word) - 2):
            h_tri = int(hashlib.md5(word[i : i + 3].encode("utf-8")).hexdigest(), 16)
            vec[h_tri % dim] += 0.5

    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        return [round(x / norm, 6) for x in vec]

    vec[0] = 1.0
    return vec


def calculate_cosine_distance(v1: list[float], v2: list[float]) -> float:
    """Calcula a distância de cosseno entre dois vetores normalizados (0.0 = idêntico, 1.0 = ortogonal, 2.0 = oposto)."""
    dot = sum(a * b for a, b in zip(v1, v2, strict=False))
    # Para vetores com norma 1.0, a distância de cosseno é 1.0 - dot_product
    dist = 1.0 - dot
    return max(0.0, min(2.0, float(dist)))


def calculate_cosine_similarity(v1: list[float], v2: list[float]) -> float:
    """Calcula o score de similaridade de cosseno normalizado (entre 0.0 e 1.0)."""
    dist = calculate_cosine_distance(v1, v2)
    # Transforma distância (0 = idêntico) em score de similaridade (1 = idêntico)
    return round(max(0.0, 1.0 - (dist / 2.0)), 4)
