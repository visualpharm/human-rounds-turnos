#!/usr/bin/env python3
"""check_logins.py — gate: every Human Rounds login kept in the password vault must open the live site.

Signs in to the LIVE sites with exactly what each vault item holds (the
same check as slowtok's check_login.py) and confirms the item lists
the site's address, so the password manager offers it there. Prints a verdict
per item and never a credential.

Set (9 items, found by vault id so a rename never loses one; the title must
stay the short one of its row, leading with the site and role, because the
browser plugin cuts a long one — a retitled item fails with that message):"Pinamar Admin|Doctor|Desk|Patient" (pinamar.humanrounds.org, behind the
site's Basic Auth, kept as fields of each item), "HR Admin|Doctor|Front desk|
Patient" (demo.humanrounds.org) and "HR Site Admin" (humanrounds.org/login).

    python3 scripts/check_logins.py            # all
    python3 scripts/check_logins.py --site demo|pinamar|site
    python3 scripts/check_logins.py --json     # machine-readable, for the daily watcher

Exit 0 = all open, 1 = at least one does not. Needs ~/.claude/bin/opx (service
account, no popups). Admin logins pass the Turnstile gate with the shared
automation header (vault item "Human Rounds — Turnstile Test Bypass").
"""
import base64
import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request



def _ipv4_only():
    """IPv6 is advertised on this machine but does not route: only IPv4 (set by main, never at import)."""
    gai = socket.getaddrinfo
    socket.getaddrinfo = lambda host, port, family=0, *a, **k: gai(host, port, socket.AF_INET, *a, **k)

OPX = os.path.expanduser("~/.claude/bin/opx")
BYPASS_ITEM = "Human Rounds — Turnstile Test Bypass"
PINAMAR = "https://pinamar.humanrounds.org"
DEMO = "https://demo.humanrounds.org"
SITE = "https://humanrounds.org"

# (title, vault id, site key, base url, kind, expected role, address that must be listed)
ITEMS = [
    ("Pinamar Admin", "pkiigbz4p3jnokxvpbp6onrowy", "pinamar", PINAMAR, "admin", "admin", PINAMAR + "/admin/login"),
    ("Pinamar Doctor", "5fsv2ynxyjnffxb7c3tzes74im", "pinamar", PINAMAR, "admin", "medico", PINAMAR + "/admin/login"),
    ("Pinamar Desk", "dkvnzmzqbchwgpyyaiierz6yfq", "pinamar", PINAMAR, "admin", "admisionista", PINAMAR + "/admin/login"),
    ("Pinamar Patient", "3tihsbvzyor3277gdhdz2k7kcu", "pinamar", PINAMAR, "portal", None, PINAMAR + "/test-portal/login"),
    ("HR Admin", "xcxv7dtpkqhds75x2j6l2it3ya", "demo", DEMO, "admin", "admin", DEMO + "/admin/login"),
    ("HR Doctor", "c4kudvc5jb7vvt33kwnfexcaji", "demo", DEMO, "admin", "medico", DEMO + "/admin/login"),
    ("HR Front desk", "tkmh4rm6z5jwy2eew4rti33bfu", "demo", DEMO, "admin", "admisionista", DEMO + "/admin/login"),
    ("HR Patient", "urnowfdgdx5csmobzpgjzsi7yy", "demo", DEMO, "patient", None, DEMO + "/account"),
    ("HR Site Admin", "v2tb5hi4f7nsgg7ms4ke5lywha", "site", SITE, "site", None, SITE + "/login"),
]


def opx(*args):
    r = subprocess.run([OPX, "--vault", "AI", *args], capture_output=True, text=True, timeout=90)
    if r.returncode:
        raise RuntimeError("password vault: " + (r.stderr.strip().splitlines() or ["error"])[-1][:120])
    return r.stdout


def get_item(ref):
    return json.loads(opx("item", "get", ref, "--format", "json"))


def field(it, *, purpose=None, label=None):
    for f in it.get("fields", []):
        if (purpose and f.get("purpose") == purpose) or (label and f.get("label") == label):
            return f.get("value", "")
    return ""


def current_totp(it):
    """The one-time code already inside the item JSON (no second vault call); "" when the item has none."""
    for f in it.get("fields", []):
        if f.get("type") == "OTP" and f.get("totp"):
            return str(f["totp"]).strip()
    return ""


class Session:
    def __init__(self, base, bypass, basic=None):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.headers = {"User-Agent": "hr-logins-check", "Origin": base}
        if bypass:
            self.headers["X-Turnstile-Test-Bypass"] = bypass
        if basic:
            self.headers["Authorization"] = "Basic " + basic

    def call(self, method, path, body=None, form=False):
        h = dict(self.headers)
        data = None
        if body is not None:
            if form:
                data = urllib.parse.urlencode(body).encode()
                h["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                data = json.dumps(body).encode()
                h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data, h, method=method)
        try:
            with self.opener.open(req, timeout=40) as r:
                raw = r.read()
                status = r.status
        except urllib.error.HTTPError as e:
            raw, status = e.read(), e.code
        try:
            return status, json.loads(raw or b"{}")
        except ValueError:
            return status, {}


def check(title, ref, site, base, kind, role, address, bypass):
    it = get_item(ref)
    if it.get("title") != title:
        return "the item is titled \"%s\" in the vault: rename it or this row" % str(it.get("title"))[:40]
    if not any(address in (u.get("href") or "") for u in it.get("urls", [])):
        return "the item does not list " + address + ", so the password manager will not offer it there"
    own_host = urllib.parse.urlsplit(base).hostname
    for u in it.get("urls", []):
        host = urllib.parse.urlsplit(u.get("href") or "").hostname
        if host != own_host:
            return "the item lists " + str(host) + ", another site: the password manager would offer it there"
    user, password = field(it, purpose="USERNAME"), field(it, purpose="PASSWORD")
    basic = None
    if site == "pinamar":
        bu, bp = field(it, label="Basic Auth user"), field(it, label="Basic Auth password")
        if not (bu and bp):
            return "the item has no Basic Auth fields for the site gate"
        basic = base64.b64encode((bu + ":" + bp).encode()).decode()
    s = Session(base, None if site == "site" else bypass, basic)
    if kind == "site":
        st, _ = s.call("POST", "/api/login", {"password": password})
        return "" if st == 200 else "sign-in refused (%s)" % st
    if kind == "admin":
        body = {"usuario": user, "password": password}
        st, b = s.call("POST", "/api/admin/login", body)
        if st == 401 and b.get("need_totp"):
            code = current_totp(it) or opx("item", "get", ref, "--otp").strip()
            st, b = s.call("POST", "/api/admin/login", dict(body, codigo=code))
            if st != 200 and current_totp(it):
                # the code read with the item may have aged out (30 s window): one fresh one
                code = opx("item", "get", ref, "--otp").strip()
                st, b = s.call("POST", "/api/admin/login", dict(body, codigo=code))
        if st != 200:
            return "sign-in refused (%s %s)" % (st, b.get("error") or "")
        if role and b.get("rol") != role:
            return "signed in with the wrong role (%s, expected %s)" % (b.get("rol"), role)
        return ""
    if kind == "patient":
        st, b = s.call("POST", "/api/account/login", {"dni": user, "password": password})
        if st != 200:
            st, b = s.call("POST", "/api/account/login", {"email": user, "password": password})
        if st != 200:
            return "sign-in refused (%s %s)" % (st, b.get("error") or "")
    elif kind == "portal":
        st, _ = s.call("POST", "/test-portal/login", {"next": "/", "email": user, "password": password}, form=True)
        if st >= 400:
            return "test portal refused (%s)" % st
    st, b = s.call("GET", "/api/account/me")
    if st != 200 or not (b.get("dni") or b.get("usuario") or b.get("user") or b.get("ok")):
        return "signed in, but the session was not accepted (%s)" % st
    return ""


def main(argv):
    _ipv4_only()
    only = argv[argv.index("--site") + 1] if "--site" in argv and argv.index("--site") + 1 < len(argv) else None
    if "--site" in argv and only not in {row[2] for row in ITEMS}:
        print("unknown --site (use demo, pinamar or site)")
        return 2
    as_json = "--json" in argv
    try:
        bypass = field(get_item(BYPASS_ITEM), purpose="PASSWORD")
    except Exception as exc:  # noqa: BLE001 — vault down: a verdict, not a traceback
        print("check failed: " + str(exc)[:120])
        return 1
    results = []
    for title, ref, site, base, kind, role, address in ITEMS:
        if only and site != only:
            continue
        try:
            problem = check(title, ref, site, base, kind, role, address, bypass)
        except Exception as exc:  # noqa: BLE001 — a verdict, never a traceback with values
            problem = "check failed: %s" % str(exc)[:120]
        results.append({"item": title, "site": site, "ok": not problem, "problem": problem})
    if as_json:
        print(json.dumps(results, ensure_ascii=False))
    else:
        for r in results:
            print("%-32s %s" % (r["item"], "works" if r["ok"] else "FAILS: " + r["problem"]))
    return 0 if results and all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
