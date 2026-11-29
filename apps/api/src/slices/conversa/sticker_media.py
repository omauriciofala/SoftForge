"""Normalização e conversão de imagens/GIFs para figurinhas WebP 512x512 compatíveis com WhatsApp."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

from src.core.errors import AppException

MAX_STICKER_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB de entrada
MAX_STATIC_STICKER_BYTES = 100 * 1024  # 100 KB (limite recomendado WhatsApp)
MAX_ANIMATED_STICKER_BYTES = 500 * 1024  # 500 KB (limite WhatsApp figurinha animada)
STICKER_CANVAS_SIZE = 512
MAX_ANIMATED_FRAMES = 60

SUPPORTED_PIL_FORMATS = {"WEBP", "PNG", "JPEG", "GIF"}


def is_animated_webp_bytes(data: bytes) -> bool:
    """Detecta se um buffer WebP possui o chunk RIFF ANIM (figurinha animada)."""
    if len(data) < 16:
        return False
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return False
    pos = 12
    total = len(data)
    while pos + 8 <= total:
        chunk_id = data[pos : pos + 4]
        chunk_size = int.from_bytes(data[pos + 4 : pos + 8], "little")
        if chunk_id in (b"ANIM", b"ANMF"):
            return True
        pos += 8 + chunk_size + (chunk_size & 1)
    return False


def _webp_stem_filename(filename: str | None) -> str:
    raw = (filename or "").strip()
    if not raw:
        return "figurinha.webp"
    stem = Path(raw).stem.strip() or "figurinha"
    return f"{stem[:180]}.webp"


def _fit_rgba_on_canvas(frame: Image.Image, canvas_size: int) -> Image.Image:
    rgba = frame.convert("RGBA")
    if rgba.width != canvas_size or rgba.height != canvas_size:
        fitted = rgba.copy()
        fitted.thumbnail((canvas_size, canvas_size), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        offset_x = (canvas_size - fitted.width) // 2
        offset_y = (canvas_size - fitted.height) // 2
        canvas.paste(fitted, (offset_x, offset_y), fitted)
        return canvas
    return rgba


def _encode_static_webp(img: Image.Image) -> bytes:
    transposed = ImageOps.exif_transpose(img)
    canvas = _fit_rgba_on_canvas(transposed, STICKER_CANVAS_SIZE)

    best_bytes = b""
    for quality in (85, 75, 65, 50, 35, 25):
        buf = io.BytesIO()
        canvas.save(buf, format="WEBP", quality=quality, method=4, lossless=False)
        out = buf.getvalue()
        best_bytes = out
        if len(out) <= MAX_STATIC_STICKER_BYTES:
            return out

    # Fallback para resolução menor apenas se ainda exceder 100 KB
    for size in (384, 256):
        smaller = _fit_rgba_on_canvas(transposed, size)
        padded = Image.new("RGBA", (STICKER_CANVAS_SIZE, STICKER_CANVAS_SIZE), (0, 0, 0, 0))
        off = (STICKER_CANVAS_SIZE - size) // 2
        padded.paste(smaller, (off, off), smaller)
        for quality in (60, 40, 25):
            buf = io.BytesIO()
            padded.save(buf, format="WEBP", quality=quality, method=4, lossless=False)
            out = buf.getvalue()
            best_bytes = out
            if len(out) <= MAX_STATIC_STICKER_BYTES:
                return out

    return best_bytes


def _encode_animated_webp(img: Image.Image) -> bytes:
    raw_frames: list[Image.Image] = []
    raw_durations: list[int] = []

    for frame in ImageSequence.Iterator(img):
        raw_frames.append(frame.convert("RGBA"))
        dur = int(frame.info.get("duration", img.info.get("duration", 80)) or 80)
        raw_durations.append(max(20, min(dur, 2000)))

    if len(raw_frames) <= 1:
        return _encode_static_webp(raw_frames[0] if raw_frames else img)

    # Amostra uniformemente se houver muitos frames para respeitar limite de 500 KB do WhatsApp
    if len(raw_frames) > MAX_ANIMATED_FRAMES:
        step = len(raw_frames) / MAX_ANIMATED_FRAMES
        sampled_indices = [int(i * step) for i in range(MAX_ANIMATED_FRAMES)]
        frames_sel = [raw_frames[i] for i in sampled_indices]
        durations_sel = [raw_durations[i] for i in sampled_indices]
    else:
        frames_sel = raw_frames
        durations_sel = raw_durations

    best_bytes = b""
    for target_size, qualities in (
        (STICKER_CANVAS_SIZE, (72, 56, 42)),
        (384, (56, 40, 28)),
        (256, (48, 32, 22)),
    ):
        prepared: list[Image.Image] = []
        for f in frames_sel:
            if target_size == STICKER_CANVAS_SIZE:
                prepared.append(_fit_rgba_on_canvas(f, STICKER_CANVAS_SIZE))
            else:
                small = _fit_rgba_on_canvas(f, target_size)
                padded = Image.new("RGBA", (STICKER_CANVAS_SIZE, STICKER_CANVAS_SIZE), (0, 0, 0, 0))
                off = (STICKER_CANVAS_SIZE - target_size) // 2
                padded.paste(small, (off, off), small)
                prepared.append(padded)

        for quality in qualities:
            buf = io.BytesIO()
            prepared[0].save(
                buf,
                format="WEBP",
                save_all=True,
                append_images=prepared[1:],
                loop=0,
                duration=durations_sel,
                quality=quality,
                method=3,
                minimize_size=True,
            )
            out = buf.getvalue()
            best_bytes = out
            if len(out) <= MAX_ANIMATED_STICKER_BYTES:
                return out

    return best_bytes


def prepare_sticker_webp(
    raw_bytes: bytes,
    filename: str | None = None,
    content_type: str | None = None,
) -> tuple[bytes, str, bool]:
    """Valida e normaliza imagem ou GIF para figurinha WebP 512x512 (estática ou animada).

    Retorna ``(webp_bytes, webp_filename, is_animated)``.
    """
    _ = content_type
    if not raw_bytes:
        raise AppException(
            message="Arquivo de figurinha vazio.",
            status_code=400,
            code="EMPTY_STICKER_FILE",
        )
    if len(raw_bytes) > MAX_STICKER_UPLOAD_BYTES:
        raise AppException(
            message="Arquivo excede o limite de 10 MB para conversão de figurinha.",
            status_code=413,
            code="STICKER_FILE_TOO_LARGE",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            fmt = (opened.format or "").upper()
            if fmt not in SUPPORTED_PIL_FORMATS:
                raise AppException(
                    message=f"Formato '{fmt or 'desconhecido'}' não suportado. Use PNG, JPG, WebP ou GIF.",
                    status_code=400,
                    code="UNSUPPORTED_STICKER_FORMAT",
                )
            n_frames = int(getattr(opened, "n_frames", 1) or 1)
            is_anim = (fmt == "WEBP" and is_animated_webp_bytes(raw_bytes)) or n_frames > 1
            width, height = opened.size

            out_filename = _webp_stem_filename(filename)

            # Pass-through seguro para WebP já dentro dos limites nativos do WhatsApp
            max_limit = MAX_ANIMATED_STICKER_BYTES if is_anim else MAX_STATIC_STICKER_BYTES
            if fmt == "WEBP" and width <= STICKER_CANVAS_SIZE and height <= STICKER_CANVAS_SIZE and len(raw_bytes) <= max_limit:
                return raw_bytes, out_filename, is_anim

            if is_anim:
                webp_bytes = _encode_animated_webp(opened)
                return webp_bytes, out_filename, True

            webp_bytes = _encode_static_webp(opened)
            return webp_bytes, out_filename, False
    except AppException:
        raise
    except Exception as exc:
        raise AppException(
            message=f"Não foi possível processar a imagem como figurinha: {exc}",
            status_code=400,
            code="INVALID_STICKER_IMAGE",
        ) from exc
