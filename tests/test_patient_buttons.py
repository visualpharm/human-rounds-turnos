"""One primary and one secondary button on the patient site (2026-11-30).

Every patient button used to write its own fill, ink, border, radius and weight:
radii from 9 to 15px, weights from 400 to 700, some ignoring the theme's black
pill. The look now lives once, in the `:is(...)` lists of
`static/root/human-rounds.css`; each class keeps only its size and place. This
test holds both halves: every class is in each shared list (look, hover, press,
inactive), and no stylesheet of the patient site gives a listed class a look of
its own again, in a bare, compound, pseudo-class or descendant selector.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED = "static/root/human-rounds.css"
PRIMARY = ("stz-enter", "stz-cta", "mp-cta", "wz-cta-lg", "sc-cta", "req-btn-primary", "campaign-cta",
           "pf-band-cta", "an-save", "dep-save", "ms-cal-btn", "stzc-login-btn", "lst-action", "iv-primary-btn",
           "wz-up-cta")
SECONDARY = ("req-btn", "mt-sacar", "wz-cta-sec", "acc-btn2", "lst-more", "ms-feed-link", "mp-more--btn",
             "ms-cal-copy", "sc-provider")
SHEETS = (
    "app/patient_web/site_shell.py", "app/patient_web/availability_pages.py", "templates/index.html",
    "templates/account.html", "templates/oauth-consent.html", "app/modules/turnos/service.mjs",
    "app/modules/turnos/upload-order.mjs", "app/modules/turnos/wz-upload.mjs", "app/modules/intake/entrevista.css",
    "static/platform/appointment-card.mjs", "static/platform/account-requests.mjs",
    "static/platform/account-form.mjs", "static/platform/account-animals.mjs", "static/platform/dependents.mjs",
    "static/platform/account-labs.mjs", "static/platform/listing.css", "static/platform/chat-widget.mjs", SHARED,
)
# What makes a button look like a button. Size and place (padding, height,
# width, font-size, display) stay with each class.
LOOK = ("background", "background-color", "color", "border", "border-color", "border-radius", "font-weight",
        "font", "text-decoration", "transition", "opacity")
# Product rules that override the look, as (class, selector suffix, property);
# "*" = every property:
# - the booking band paints its button by how near the turno is (site_shell.py);
# - the wizard's ghost action is a quiet outline next to the main one (service.mjs).
ALLOWED = {("mp-cta", "", "background"), ("stz-cta", ".ghost", "*"), ("stz-cta", ".ghost:hover", "*")}


def _css(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        text = fh.read()
    # JS string literals split over lines: "a" +\n "b" -> ab
    text = re.sub(r'"\s*\+\s*(?://[^\n]*\n\s*)*"', "", text)
    return text.replace("{{", "{").replace("}}", "}")


def _own_rules(text, cls):
    """(suffix, declarations) of rules whose selector ends with the class, with
    any compound class, attribute or pseudo-class after it: a longer selector
    outranks the shared lists."""
    pat = re.compile(r"\." + re.escape(cls) + r"(?![\w-])((?:[.:\[][^\s{},]*)?)\s*\{([^{}]*)\}")
    return pat.findall(text)


def _shared_lists(text):
    """The selector lists of the shared rules, keyed by what follows the list."""
    out = {}
    for lst, tail in re.findall(r":is\(([^)]*)\)((?:[^{,()]|\([^)]*\))*)\s*[{,]", text):
        out.setdefault(tail, []).append(set(lst.split(",")))
    return out


class TestPatientButtons(unittest.TestCase):
    def test_every_button_class_is_in_each_shared_list(self):
        lists = _shared_lists(_css(SHARED))
        for group, names in (("primary", PRIMARY), ("secondary", SECONDARY)):
            want = {"." + n for n in names}
            self.assertTrue(any(want <= s for s in lists.get("", [])), f"the shared {group} look misses one of {names}")
            self.assertTrue(any(want <= s for t, ss in lists.items() if t.endswith(":hover") for s in ss),
                            f"the shared {group} hover misses one of {names}")
        both = {"." + n for n in PRIMARY + SECONDARY}
        self.assertTrue(any(both <= s for s in lists.get(":active", [])), "the shared press misses a button")
        # the filled-button form of the inactive rule (the outline form lists only quiet buttons)
        inactive = [s for t, ss in lists.items() if t.startswith(":is(:disabled") for s in ss if ".btn" in s]
        self.assertTrue(inactive and all(both <= s for s in inactive), "the one inactive rule misses a button")

    def test_no_patient_stylesheet_gives_a_button_its_own_look(self):
        found = []
        for rel in SHEETS:
            text = _css(rel)
            for cls in PRIMARY + SECONDARY:
                for suffix, body in _own_rules(text, cls):
                    for decl in body.split(";"):
                        prop = decl.split(":", 1)[0].strip()
                        if prop not in LOOK:
                            continue
                        if (cls, suffix, prop) in ALLOWED or (cls, suffix, "*") in ALLOWED:
                            continue
                        found.append(f"{rel}: .{cls}{suffix} {{{decl.strip()}}}")
        self.assertEqual(found, [], "a patient button writes its own look: the look lives in the shared lists")


if __name__ == "__main__":
    unittest.main()
