"""The wizard pieces live once (2026-11-30).

The booking wizard (service.mjs), the order upload (upload-order.mjs) and the
server's first paint of the schedule (site_shell.py) each carried a copy of the
same rules: the lead text, the button stack, the big buttons' size, the card,
the waiting line, the warning, the quiet note, the order photo next to a doubt;
the account forms carried two copies of their load-failure line. They now live
once in `static/root/human-rounds.css`. This test holds it: the base rule of
each piece (the bare selector, any scope in front of it) is written there and
nowhere else; a screen may still write a modifier, a descendant or a margin of
its own.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED = "static/root/human-rounds.css"
PIECES = ("wz-lead", "wz-btnstack", "wz-cta-lg", "wz-cta-sec", "wz-card", "wz-spin", "wz-warn", "wz-soft",
          "wz-err", "wz-err-img", "wz-err-img-btn", "account-load-error")
SHEETS = (
    "app/modules/turnos/service.mjs", "app/modules/turnos/upload-order.mjs", "app/modules/turnos/wz-upload.mjs",
    "app/patient_web/site_shell.py", "app/patient_web/site_page_service.py", "app/modules/turnos/preparation.py",
    "templates/account.html", "templates/account-reset.html", "static/platform/account.mjs",
    "static/platform/dependents.mjs", "static/platform/account-animals.mjs",
)
# Size and place a screen may still set on a piece (its phone padding, a wider column).
PLACE = {"margin", "margin-top", "margin-bottom", "font-size", "padding", "border-radius", "max-width",
         "max-height", "grid-template-columns", "grid-column", "grid-row", "align-items"}


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return re.sub(r'"\s*\+\s*(?://[^\n]*\n\s*)*"', "", fh.read())


def _base_rules(text, cls):
    """Declaration blocks of rules whose last compound is exactly the class."""
    pat = re.compile(r"(?:^|[\s,{>}\"'])\." + re.escape(cls) + r"\s*\{([^{}]*)\}")
    return pat.findall(text)


class TestWizardPieces(unittest.TestCase):
    def test_each_piece_is_written_in_the_shared_sheet(self):
        shared = _read(SHARED)
        for cls in PIECES:
            self.assertTrue(_base_rules(shared, cls), f".{cls} has no rule in {SHARED}")

    def test_no_screen_writes_its_own_copy(self):
        found = []
        for rel in SHEETS:
            text = _read(rel)
            for cls in PIECES:
                for body in _base_rules(text, cls):
                    props = {d.split(":", 1)[0].strip() for d in body.split(";") if ":" in d}
                    if props - PLACE:
                        found.append(f"{rel}: .{cls} {{{body.strip()[:80]}}}")
        self.assertEqual(found, [], "a screen writes its own copy of a wizard piece: it lives in human-rounds.css")


if __name__ == "__main__":
    unittest.main()
