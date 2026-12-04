import io

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse "decompression bomb" images

_RESAMPLE = getattr(Image, "Resampling", Image).LANCZOS
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


def process_image(uploaded, *, square=None, max_side=1600, quality=88):
    """
    Re-encode an uploaded image as a clean JPEG: fixes the orientation, drops all
    metadata (EXIF/GPS), flattens transparency on white, then either crops to a
    `square`×`square` image or shrinks it so that its longest side is `max_side`.
    """
    img = Image.open(uploaded)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        background = Image.new("RGB", img.size, (255, 255, 255))
        background.paste(img, mask=img.split()[-1])
        img = background
    else:
        img = img.convert("RGB")
    if square:
        img = ImageOps.fit(img, (square, square), _RESAMPLE)
    else:
        img.thumbnail((max_side, max_side), _RESAMPLE)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return ContentFile(buf.getvalue())


def clean_uploaded_image(f, *, max_bytes, square=None, max_side=1600):
    """Form helper: checks the real format and size, returns the processed image."""
    if not f:
        return None
    fmt = getattr(getattr(f, "image", None), "format", None)
    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("فقط تصویر JPG، PNG یا WebP مجاز است.")
    if f.size > max_bytes:
        raise ValidationError(
            f"حجم تصویر نباید بیشتر از {max_bytes // (1024 * 1024)} مگابایت باشد."
        )
    try:
        return process_image(f, square=square, max_side=max_side)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("تصویر قابل پردازش نیست.")