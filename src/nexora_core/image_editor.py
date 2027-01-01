"""Safe, non-destructive local image editing for the NEXORA library."""
from __future__ import annotations

import io
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_INPUT_BYTES = 100 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_DIMENSION = 4096


class ImageEditError(ValueError):
    """An image edit request that cannot be safely completed."""


def edit_image(raw: bytes, *, width: int | None = None, height: int | None = None,
               rotation: int = 0, output_format: str = "png", quality: int = 90) -> tuple[bytes, str, str]:
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_INPUT_BYTES:
        raise ImageEditError("El archivo debe pesar entre 1 byte y 100 MB.")
    if rotation not in (0, 90, 180, 270):
        raise ImageEditError("La rotación debe ser 0, 90, 180 o 270 grados.")
    if output_format not in ("png", "jpeg", "webp"):
        raise ImageEditError("Formato de salida no permitido.")
    if not isinstance(quality, int) or isinstance(quality, bool) or not 60 <= quality <= 95:
        raise ImageEditError("La calidad debe estar entre 60 y 95.")
    for dimension in (width, height):
        if dimension is not None and (not isinstance(dimension, int) or isinstance(dimension, bool)
                                      or not 64 <= dimension <= MAX_DIMENSION):
            raise ImageEditError("Cada dimensión debe estar entre 64 y 4096 píxeles.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            source = Image.open(io.BytesIO(raw))
            if source.format not in ("PNG", "JPEG", "WEBP", "GIF"):
                raise ImageEditError("Formato de imagen de origen no compatible.")
            if source.width * source.height > MAX_PIXELS:
                raise ImageEditError("La imagen supera el límite de 16 megapíxeles.")
            source.seek(0)
            image = ImageOps.exif_transpose(source).convert("RGBA" if "A" in source.getbands() else "RGB")
            if rotation:
                image = image.rotate(-rotation, expand=True)
            target_w = width or image.width
            target_h = height or image.height
            if width is not None or height is not None:
                ratio = min(target_w / image.width, target_h / image.height)
                new_size = (max(1, round(image.width * ratio)), max(1, round(image.height * ratio)))
                if new_size[0] * new_size[1] > MAX_PIXELS:
                    raise ImageEditError("El tamaño de salida supera el límite permitido.")
                image = image.resize(new_size, Image.Resampling.LANCZOS)
            output = io.BytesIO()
            if output_format == "jpeg":
                if image.mode == "RGBA":
                    background = Image.new("RGB", image.size, "white")
                    background.paste(image, mask=image.getchannel("A"))
                    image = background
                image.save(output, format="JPEG", quality=quality, optimize=True)
                mime = "image/jpeg"
            elif output_format == "webp":
                image.save(output, format="WEBP", quality=quality, method=4)
                mime = "image/webp"
            else:
                image.save(output, format="PNG", optimize=True)
                mime = "image/png"
            result = output.getvalue()
    except ImageEditError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ImageEditError("No se pudo leer la imagen o supera los límites de seguridad.") from exc
    if not result or len(result) > MAX_INPUT_BYTES:
        raise ImageEditError("El resultado supera el límite de 100 MB.")
    return result, mime, output_format
