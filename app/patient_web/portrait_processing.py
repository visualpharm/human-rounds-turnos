"""Local deterministic institutional portraits; never calls an AI service."""
import io

from PIL import Image, ImageEnhance, ImageOps, ImageStat, ImageFilter

SIZE = 512  # Full-size profile; avatar_sprite owns every small portrait.


def oriented(raw, rotation=0):
    if isinstance(rotation, bool) or rotation not in (0, 90, 180, 270):
        raise ValueError('invalid rotation')
    from app.core.photo_guard import decode
    image = decode(raw, max_bytes=20 * 1024 * 1024, max_pixels=50_000_000)
    return image.rotate(-rotation, expand=True)


def portrait(raw, rotation=0, enhance=True):
    image = oriented(raw, rotation)
    # The crop first, at twice the portrait's side at most: the enhancement below on a 50 MP upload took
    # seconds of CPU for a 512 px result (heavy-jobs plan, D2). A small upload is not enlarged here.
    side = min(2 * SIZE, max(SIZE, min(image.size)))
    image = ImageOps.fit(image, (side, side), method=Image.Resampling.LANCZOS, centering=(0.5, 0.3))
    if enhance:
        image = ImageOps.autocontrast(image, cutoff=0.5)
        mean = sum(ImageStat.Stat(image).mean) / 3
        if mean < 110:
            image = ImageEnhance.Brightness(image).enhance(min(1.7, 110 / max(mean, 1)))
        image = image.filter(ImageFilter.UnsharpMask(radius=1, percent=65, threshold=3))
    if image.size != (SIZE, SIZE):
        image = image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.save(output, format='WEBP', quality=90, method=4)
    return output.getvalue()
