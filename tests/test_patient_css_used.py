"""The patient site's shared CSS carries no rule for a class nothing draws (2026-11-30).

`site_shell.py` and `templates/index.html` had kept, for months, whole blocks for
markup that was gone: the old service rows with their status dot, the initials
avatar and doctor row, the request form, the badges, the walk-in sign. A copy
nobody draws is still a copy: the next change to a row gets made in the wrong
one. Every class a rule there names must appear in some markup or script of the
app; a class built at run time from a stem is listed in DYNAMIC with the code
that builds it.
"""
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS_FILES = ("app/patient_web/site_shell.py", "templates/index.html")
# class stem -> the code that builds the full class at run time
DYNAMIC = {
    "mp-cta--w": "mp-cta--{site_studies._cta_bucket(",  # 'w0'..'w10'
    "prep-sec--": 'prep-sec--{sec["tono"]}',
    "prep-single--": 'prep-single--{sec["tono"]}',
}
_RULE = re.compile(r"^\s*(?:@media[^{]*\{\s*)?([.:#\[a-z*][^{};]*)\{")
_CLASS = re.compile(r"\.([a-zA-Z][a-zA-Z0-9_-]*)")


def _defined():
    out = {}
    for rel in CSS_FILES:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                s = line.strip()
                if not (s.startswith(".") or s.startswith(":root")):
                    continue
                m = _RULE.match(line)
                if not m:
                    continue
                for c in _CLASS.findall(m.group(1)):
                    out.setdefault(c, f"{rel}:{n}")
    return out


def _usage_text():
    files = subprocess.run(["git", "-C", ROOT, "ls-files", "app", "static", "templates", "packs"],
                           capture_output=True, text=True, check=True).stdout.split()
    chunks = []
    for rel in files:
        if not rel.endswith((".py", ".mjs", ".js", ".html", ".json")):
            continue
        try:
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                for line in fh:
                    s = line.strip()
                    if (s.startswith(".") or s.startswith(":root")) and "{" in s:
                        continue  # a CSS rule names a class, it does not draw it
                    chunks.append(line)
        except (OSError, UnicodeDecodeError):
            continue
    return "".join(chunks)


class TestPatientCssUsed(unittest.TestCase):
    def test_every_class_of_the_shared_css_is_drawn_somewhere(self):
        text = _usage_text()
        dead = []
        for cls, where in _defined().items():
            if any(cls.startswith(stem) for stem in DYNAMIC):
                continue
            if re.search(r"(?<![a-zA-Z0-9_-])" + re.escape(cls) + r"(?![a-zA-Z0-9_-])", text):
                continue
            dead.append(f"{cls} ({where})")
        self.assertEqual(dead, [], "CSS for markup nothing draws — delete the rule, or list the run-time stem in DYNAMIC")

    def test_the_dynamic_stems_are_still_built(self):
        text = _usage_text()
        for stem, code in DYNAMIC.items():
            self.assertTrue(code in text, f"no code builds {stem}… any more: drop it from DYNAMIC")


if __name__ == "__main__":
    unittest.main()
