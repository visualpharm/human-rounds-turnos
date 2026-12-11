"""A doctor's portrait is reduced before it is enhanced (spec stage 4, D2).

`portrait_processing.portrait` ran autocontrast, brightness and an unsharp mask on the full upload — up to
50 MP — and only then fitted it to 512 px: about 2 s of one CPU for a phone photo, where the same work on
the fitted image is a fraction of it. The enhancement must see an image no larger than the portrait (plus
a margin for the crop), and the result keeps the portrait's size and format.

Run:  python3 -m unittest discover -s tests -p test_portrait_order.py
"""
import io
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image, ImageOps  # noqa: E402

from app.patient_web import portrait_processing  # noqa: E402


def _jpeg(size):
    out = io.BytesIO()
    Image.new("RGB", size, (90, 70, 50)).save(out, format="JPEG", quality=80)
    return out.getvalue()


class PortraitOrderTest(unittest.TestCase):
    def test_the_enhancement_runs_on_the_reduced_image(self):
        seen = []
        real_filter, real_autocontrast = Image.Image.filter, ImageOps.autocontrast

        def filter_(image, *a, **k):
            seen.append(("unsharp", image.size))
            return real_filter(image, *a, **k)

        def autocontrast(image, *a, **k):
            seen.append(("autocontrast", image.size))
            return real_autocontrast(image, *a, **k)

        with patch.object(Image.Image, "filter", filter_), \
             patch.object(portrait_processing.ImageOps, "autocontrast", autocontrast):
            out = portrait_processing.portrait(_jpeg((4000, 3000)), 0, True)
        self.assertTrue(seen)
        for step, size in seen:
            self.assertLessEqual(max(size), 2 * portrait_processing.SIZE, f"{step} on {size}")
        with Image.open(io.BytesIO(out)) as im:
            self.assertEqual((im.format, im.size), ("WEBP", (portrait_processing.SIZE, portrait_processing.SIZE)))

    def test_a_small_upload_is_not_enlarged_before_the_enhancement(self):
        out = portrait_processing.portrait(_jpeg((300, 400)), 90, True)
        with Image.open(io.BytesIO(out)) as im:
            self.assertEqual(im.size, (portrait_processing.SIZE, portrait_processing.SIZE))


if __name__ == "__main__":
    unittest.main()
