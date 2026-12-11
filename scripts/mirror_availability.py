"""Mirror another installation's PUBLIC availability onto a TEST installation's catalog.

    python3 scripts/mirror_availability.py <snapshot.json> --host <test host> [--dry-run]
    python3 scripts/mirror_availability.py --restore --host <test host>

Why: the public lists (Médicos, Servicios, Centros, search) read the next hour,
«No hay turnos · Se habilitan desde …», «Hay turno con …» and walk-in from the
schedules. To work on those templates with the real picture of the live
installation, the test site gets the same picture: the snapshot (built outside
the repo from the live site's public pages and /api/service-slots answers, no
patient data) says, per service and per doctor, which hours are free, when the
next opening is, or that nothing is loaded. This script turns it into catalog
overlay rows on the target, through the same validation as the panel:

- services take the live mode, horizon and opening time, and the live agenda
  when they run their own schedule; when the mode changes and the snapshot
  brings no «Cartel», a stock opening of the old mode becomes the new mode's
  (`cartel_for_mode`), the hours kept; a hand-written one stays;
- doctors take the live weekly windows per center («Cuándo atiende»); doctors
  the live site does not have, and services it does not list, are switched off;
- an hour the live site does not offer becomes a partial block (`bloqueado`)
  on that schedule and day — never a fake booking: nothing reaches HSI, mail,
  «Pacientes de hoy» or the reports;
- a «Se habilitan desde <day>» becomes a closure up to the day whose opening
  falls on <day>, plus an extra window on that day; «no dates» a long closure.

Every exception it adds carries `motivo: mirror_availability`. The overlay
rows it replaces are kept in an undo file in the data volume; `--restore`
puts them back (and a new run restores first), so the target returns to its
own catalog. It refuses a government installation and any host other than the
one named: it is for test installations only.
"""
import argparse
import copy
import datetime
import json
import math
import os
import re
import sys

sys.path.insert(0, os.getcwd())

MARK = "mirror_availability"
UNDO = os.path.join("data", "mirror_availability_undo.json")
LONG_CLOSURE_DAYS = 800      # past every horizon (MAX_DAYS 365) plus the opening scan (400)
SLOT_DAYS = 6                # the public grid shows the first six days with a free hour
EXTRA = {"desde": "08:00", "hasta": "12:00", "cada_min": 20}
DEFAULT_BAND = {"dias": [1, 2, 3, 4, 5], "desde": "08:00", "hasta": "12:00", "cada_min": 20}


def _guard(host):
    from app.core import config
    if config.government_installation():
        sys.exit("refused: this is a government installation")
    if (config.installation_host() or "") != host:
        sys.exit(f"refused: this installation is {config.installation_host()!r}, not {host!r}")


def _load_undo():
    if not os.path.exists(UNDO):
        return None
    with open(UNDO, encoding="utf-8") as fh:
        return json.load(fh)


def restore():
    from app.core import db_catalog
    from app.patient_web import catalog
    undo = _load_undo()
    if not undo:
        print("nothing to restore")
        return 0
    for entry in undo["rows"]:
        row = entry["row"]
        if row is None:
            db_catalog.catalog_delete_row(entry["tipo"], entry["id"])
        else:
            db_catalog.catalog_upsert(entry["tipo"], entry["id"], row["doc"], borrado=row["borrado"])
    catalog.invalidate()
    os.remove(UNDO)
    print("restored", len(undo["rows"]), "catalog rows")
    return len(undo["rows"])


# «Cartel» stock openings per mode: the panel template's (static/platform/admin-content.mjs
# `cartelTemplate`) and the reference catalog's wording. Alembic revision 0058_cartel_follows_mode
# holds a frozen copy of this logic; a change here is not a change there.
_WALKIN = ("walkin", "walkin_con_orden")
_BOOKED = ("solicitud", "solicitud_con_orden")
_WHO = r"(?P<who>[^.;]+?)"
# the hours run to a full stop; a dot right before a digit («8.30 h») belongs to them
_HOURS = r"(?P<hours>[^.]+(?:\.\d[^.]*)*)"
_OPENINGS = (
    ("solicitud", re.compile(r"Pedí tu turno acá y " + _WHO + r" te lo confirma\.")),
    ("solicitud_con_orden", re.compile(
        r"Necesitás una orden de derivación\. Subí la orden acá y te confirmamos el turno;"
        r" también podés llevarla a la mesa de admisión del [^.]+\.")),
    ("solicitud_con_orden", re.compile(
        r"Necesitás una orden de derivación\. Subí la orden acá y " + _WHO
        + r" te confirma (?:la fecha d)?el turno\.")),
    ("walkin", re.compile(r"No necesitás turno\.")),
    ("walkin_con_orden", re.compile(r"Vení con tu orden médica\.")),
)
_BOOKED_HOURS = re.compile(r"Se atiende(?::\s*|\s+)(?!por (?:orden de )?llegada)" + _HOURS + r"\.(?=\s|$)")
_WALKIN_HOURS = re.compile(r"Se atiende por (?:orden de )?llegada(?::\s*" + _HOURS + r")?\.(?=\s|$)")


def cartel_for_mode(text, modo):
    """`text` with its stock opening made the one of `modo`, or None to leave it as it is: a
    hand-written text, an empty one, or one whose opening already belongs to `modo`. Who confirms
    («el hospital») is kept; across walk-in and appointments the hours sentence is reworded
    («Se atiende por orden de llegada: X.» / «Se atiende: X.») with X kept; the rest stays."""
    if modo not in _WALKIN + _BOOKED or not isinstance(text, str):
        return None
    texto = text.strip()
    for kind, rx in _OPENINGS:
        m = rx.match(texto)
        if m:
            break
    else:
        return None
    if kind == modo:
        return None
    who = (m.groupdict().get("who") or "").strip() or "el centro"
    rest = texto[m.end():].lstrip()
    if (kind in _WALKIN) != (modo in _WALKIN):
        if modo in _WALKIN and not _WALKIN_HOURS.match(rest):
            h = _BOOKED_HOURS.match(rest)
            hours = h.group("hours").strip() if h else ""
            rest = rest[h.end():].lstrip() if h else rest
            when = "Se atiende por orden de llegada" + (": " + hours if hours else "") + "."
            rest = when + (" " + rest if rest else "")
        elif modo in _BOOKED:
            h = _WALKIN_HOURS.match(rest)
            if h:
                hours = (h.group("hours") or "").strip()
                rest = rest[h.end():].lstrip()
                when = "Se atiende: " + hours + "." if hours else ""
                rest = " ".join(p for p in (when, rest) if p)
    opening = {
        "walkin": "No necesitás turno.",
        "walkin_con_orden": "Vení con tu orden médica.",
        "solicitud": "Pedí tu turno acá y " + who + " te lo confirma.",
        "solicitud_con_orden": ("Necesitás una orden de derivación. Subí la orden acá y " + who
                                + " te confirma el turno."),
    }[modo]
    nuevo = opening + (" " + rest if rest else "")
    return nuevo if nuevo != text else None


def _strip_marked(agenda_like):
    if isinstance(agenda_like, dict) and agenda_like.get("excepciones"):
        agenda_like["excepciones"] = [e for e in agenda_like["excepciones"] if e.get("motivo") != MARK]


def _hhmm(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def _mins(h):
    a, b = h.split(":")
    return int(a) * 60 + int(b)


class Mirror:
    def __init__(self, snap, now):
        from app.patient_web import catalog
        self.snap, self.now, self.today = snap, now, now.date()
        svcs, _ = catalog._merged("servicios", incluir_borrados=True, incluir_incompletos=True)
        docs, _ = catalog._merged("medicos", incluir_borrados=True, incluir_incompletos=True)
        self.svcs = {s["id"]: copy.deepcopy(s) for s in svcs if s.get("id")}
        self.docs = {d["id"]: copy.deepcopy(d) for d in docs if d.get("id")}
        self.orig_docs = copy.deepcopy(self.docs)
        self.new, self.hidden, self.touched = set(), set(), set()
        self.open_hours = {}
        # what the target lists today: deleted and incomplete rows stay out, as in the validator
        self.listed = ({str(s.get("id")) for s in catalog.services()}
                       | {str(d.get("id")) for d in catalog.doctors()})
        self.notes = {"bands_dropped": 0, "joined": 0, "split": 0, "blocks": 0, "closures": 0, "extras": 0, "conflicts": 0, "bands_added": 0, "bands_restored": 0, "own_dropped": 0, "main_first": 0, "main_untagged": 0,
                      "horizon_raised": 0, "mismatch": []}
        for d in list(self.svcs.values()) + list(self.docs.values()):
            _strip_marked(d.get("agenda"))
            for c in d.get("centros") or []:
                _strip_marked(c)

    STEPS = ("clear_future", "apply_services", "apply_doctors", "clean_tags", "ensure_members",
             "split_entries", "cover_free", "keep_main", "apply_states", "apply_free")

    def run(self):
        for step in self.STEPS:
            getattr(self, step)()

    # ---------------------------------------------------------------- helpers
    def live_docs(self):
        return [d for i, d in self.docs.items()
                if i not in self.hidden and (i in self.listed or i in self.new)]

    def touch(self, tipo, i):
        self.touched.add((tipo, i))

    def entries(self, doc, centro):
        """The doctor's own schedule objects at `centro` (what doctor_own_agendas reads)."""
        out = [c for c in doc.get("centros") or [] if c.get("centro") == centro]
        if not out and doc.get("centro") == centro and isinstance(doc.get("agenda"), dict):
            out = [doc["agenda"]]
        return out

    def service_agenda(self, s):
        if not isinstance(s.get("agenda"), dict):
            s["agenda"] = {"franjas": [], "excepciones": []}
        s["agenda"].setdefault("excepciones", [])
        return s["agenda"]

    def add_exc(self, holder, exc, kind):
        holder.setdefault("excepciones", []).append(dict(exc, motivo=MARK))
        self.notes[kind] += 1

    def agendas(self, s, doctor=None):
        """[(agenda, owner)] the way site_availability._next_opening reads them."""
        from app.modules.turnos import doctor_windows, schedule_policy
        if schedule_policy.has_schedule(s):
            return [(s["agenda"], None)]
        pool = [doctor] if doctor else schedule_policy.pool(s, self.live_docs(), keep=schedule_policy.offering)
        return [(a, m) for m in pool for a in doctor_windows.for_service(m, s)]

    @staticmethod
    def bands(agenda):
        return agenda.get("franjas") or ([agenda] if agenda.get("dias") else [])

    def day_hours(self, agenda, d):
        from app.patient_web import site_availability
        return site_availability._agenda_day_hours(self.bands(agenda), agenda.get("excepciones") or [], d, self.now)

    def opening(self, s, doctor=None):
        """site_availability._next_opening over the in-memory catalog."""
        from app.modules.turnos import booking_horizon
        agendas = self.agendas(s, doctor)
        best = None
        for agenda, owner in agendas:
            if not self.bands(agenda):
                continue
            horizonte = booking_horizon.available_days(s, owner, self.now)
            dias = booking_horizon.days_for(s, owner)
            for off in range(horizonte, horizonte + 400):
                d = self.today + datetime.timedelta(days=off)
                if best is not None and d - datetime.timedelta(days=dias - 1) >= best[0]:
                    break
                if self.day_hours(agenda, d):
                    abre, apertura = booking_horizon.opening(d, s, owner)
                    abre = max(abre, self.today)
                    if best is None or abre < best[0]:
                        best = (abre, apertura)
                    break
        if best is None:
            return {"estado": "sin_fechas"} if agendas else None
        return {"estado": "fecha", "dia": best[0].isoformat(), "hora": "" if best[1] == "00:00" else best[1]}

    def free_now(self, s, doctor=None):
        """The (dia, hora) the public grid would offer, before other people's bookings."""
        from app.patient_web import site_availability
        out = set()
        for agenda, owner in self.agendas(s, doctor):
            out |= {(t["dia"], t["hora"]) for t in site_availability._agenda_slots(
                agenda, now=self.now, service=s, doctor=owner)}
        return out

    # ---------------------------------------------------------------- steps
    def apply_services(self):
        from app.modules.turnos import schedule_policy
        named = {t["service"] for t in self.snap["targets"] if "free" in t and t["doctor"]}
        for sid, row in self.snap["services"].items():
            s = self.svcs.get(sid)
            if s is None:
                continue
            modo_before = s.get("modo")
            for k, v in row["set"].items():
                s[k] = v
            if "cartel" not in row["set"] and s.get("modo") != modo_before:
                # the live mode arrives alone: the target's stock opening follows it
                nuevo = cartel_for_mode(s.get("cartel"), s.get("modo"))
                if nuevo is not None:
                    s["cartel"] = nuevo
            if row.get("agenda"):
                keep = (s.get("agenda") or {}).get("excepciones") or []
                s["agenda"] = {"franjas": copy.deepcopy(row["agenda"].get("franjas") or []),
                               "excepciones": [e for e in keep if e.get("motivo") != MARK]}
            elif sid in named and schedule_policy.has_schedule(s):
                # the live site books it through its doctors: the target's own hours go
                s["agenda"] = {"franjas": [], "excepciones": (s.get("agenda") or {}).get("excepciones") or []}
            if s.get("modo") in ("walkin", "walkin_con_orden") and not s.get("apertura_mismo_dia"):
                s.pop("agenda", None)
            self.touch("servicios", sid)
        for sid in self.snap["hide"]["services"]:
            if sid in self.svcs:
                self.hidden.add(sid)
                self.touch("servicios", sid)

    def apply_doctors(self):
        for did, row in self.snap["doctors"].items():
            d = self.docs.get(did)
            if d is None:
                if "doc" not in row:
                    continue
                d = dict({k: v for k, v in row["doc"].items() if v}, id=did)
                self.docs[did] = d
                self.new.add(did)
            for entry in row.get("centros") or []:
                old = [c for c in d.get("centros") or [] if c.get("centro") == entry["centro"]]
                cada_old = next((b.get("cada_min") for c in old for b in self.bands(c) if b.get("cada_min")), 20)
                franjas = [dict(b, cada_min=b.get("cada_min") or cada_old) for b in entry["franjas"]]
                for b in franjas:
                    if not b.get("servicio"):
                        b.pop("servicio", None)
                if old:
                    old[0]["franjas"] = franjas
                    for extra in old[1:]:
                        d["centros"].remove(extra)
                else:
                    d.setdefault("centros", []).append({"centro": entry["centro"], "franjas": franjas,
                                                        "excepciones": []})
            self.touch("medicos", did)
        for did in self.snap["hide"]["doctors"]:
            if did in self.docs:
                self.hidden.add(did)
                self.touch("medicos", did)

    def clear_future(self):
        """The target's own coming closures and blocks are its test data, not
        the live site's: the live answers decide every day from today on."""
        today = self.today.isoformat()
        for tipo, rows in (("servicios", self.svcs), ("medicos", self.docs)):
            for i, d in rows.items():
                holders = [d.get("agenda")] + list(d.get("centros") or [])
                for h in holders:
                    if not isinstance(h, dict) or not h.get("excepciones"):
                        continue
                    keep = [e for e in h["excepciones"] if e.get("tipo") not in ("cerrado", "bloqueado")
                            or (e.get("hasta_fecha") or e.get("fecha") or "") < today]
                    if len(keep) != len(h["excepciones"]):
                        self.notes["own_dropped"] += len(h["excepciones"]) - len(keep)
                        h["excepciones"] = keep
                        self.touch(tipo, i)

    def live_services(self):
        from app.patient_web import site_availability
        return [s for i, s in self.svcs.items() if i not in self.hidden and i in self.listed
                and site_availability._offers_appointments(s)]

    def services_at(self, doctor, centro):
        """The services without a schedule of their own that book `doctor` at `centro`."""
        from app.modules.turnos import schedule_policy
        peers = self.live_docs()
        return [s["id"] for s in self.live_services() if s.get("centro") == centro
                and not schedule_policy.has_schedule(s) and schedule_policy.belongs(doctor, s, peers)]

    def clean_tags(self):
        """Drop windows tagged with a service the target no longer lists (a
        deleted one, or one switched off above): they fed no service, and the
        panel's validation refuses the row while they stay."""
        known = {i for i in self.svcs if i in self.listed} - self.hidden
        for d in self.docs.values():
            holders = list(d.get("centros") or [])
            if isinstance(d.get("agenda"), dict) and not holders:
                holders = [d["agenda"]]
            for h in holders:
                bands = h.get("franjas")
                if not bands:
                    continue
                keep = [b for b in bands if not b.get("servicio") or b["servicio"] in known]
                if len(keep) != len(bands):
                    h["franjas"] = keep
                    self.notes["bands_dropped"] += len(bands) - len(keep)
                    self.touch("medicos", d["id"])

    def ensure_members(self):
        """A doctor the live site names for a service joins its pool here too:
        its windows at that center are offered to the service as well."""
        from app.modules.turnos import schedule_policy
        live = {s["id"]: s for s in self.live_services()}
        for t in self.snap["targets"]:
            s, d = live.get(t["service"]), self.docs.get(t["doctor"] or "")
            if (s is None or d is None or t["doctor"] in self.hidden or schedule_policy.has_schedule(s)
                    or schedule_policy.belongs(d, s, self.live_docs())):
                continue
            entries = self.entries(d, s.get("centro"))
            bands = [b for e in entries for b in self.bands(e)]
            if not entries or not bands:
                if "free" not in t:   # its state needs a window that books the service
                    self.add_band(s, d, dict(DEFAULT_BAND, servicio=s["id"]))
                    self.notes["joined"] += 1
                continue
            if d["id"] in self.new:   # one service on the live site: its windows are that service's
                for b in bands:
                    b.setdefault("servicio", s["id"])
            if not schedule_policy.belongs(d, s, self.live_docs()):
                entries[0].setdefault("franjas", []).extend(
                    dict({k: v for k, v in b.items() if k != "excepciones"}, servicio=s["id"])
                    for b in bands if b.get("servicio") != s["id"])
            self.touch("medicos", d["id"])
            self.notes["joined"] += 1

    def split_entries(self):
        """One schedule object per (doctor, center, service).

        A doctor's exceptions at a center apply to every service the doctor
        does there (doctor_windows.service_schedule keeps them whole), so a
        closure that mirrors one service's «Se habilitan desde» would close
        the others too. Each service gets the doctor's windows that book it,
        tagged with it, and its own copy of the doctor's exceptions there."""
        for d in self.live_docs():
            if not d.get("centros") and isinstance(d.get("agenda"), dict) and d.get("centro"):
                a = d["agenda"]
                d["centros"] = [{"centro": d["centro"], "excepciones": list(a.get("excepciones") or []),
                                 "franjas": [{k: v for k, v in b.items() if k != "excepciones"}
                                             for b in self.bands(a)]}]
            centros = d.get("centros") or []
            for c in list(dict.fromkeys(e.get("centro") for e in centros)):
                sids = self.services_at(d, c)
                if len(sids) < 2:
                    continue
                olds = [e for e in centros if e.get("centro") == c]
                bands = [b for e in olds for b in self.bands(e)]
                exc = []
                for e in olds:
                    exc += [x for x in e.get("excepciones") or [] if x not in exc]
                dias = next((e["dias_anticipacion"] for e in olds if e.get("dias_anticipacion")), None)
                new = []
                for sid in sids:
                    fr = [dict(b, servicio=sid) for b in bands if not b.get("servicio") or b["servicio"] == sid]
                    if fr:
                        new.append({"centro": c, "franjas": fr, "excepciones": copy.deepcopy(exc)})
                rest = [b for b in bands if b.get("servicio") and b["servicio"] not in sids]
                if rest or not new:
                    new.append({"centro": c, "franjas": rest, "excepciones": copy.deepcopy(exc)})
                if dias:
                    for e in new:
                        e["dias_anticipacion"] = dias
                at = centros.index(olds[0])
                for e in olds:
                    centros.remove(e)
                centros[at:at] = new
                self.touch("medicos", d["id"])
                self.notes["split"] += 1

    def cover_free(self):
        """The live doctor page lists one week: a weekday the doctor skipped
        that week (an absence) lost its window above. Free hours on that
        weekday bring it back: the target's own window there when it had one,
        else one spanning the free hours (only when one doctor is concerned)."""
        from app.modules.turnos import doctor_windows, schedule_policy
        live = {s["id"]: s for s in self.live_services()}
        for t in self.snap["targets"]:
            s = live.get(t["service"])
            if "free" not in t or s is None or schedule_policy.has_schedule(s):
                continue
            if t["doctor"]:
                d = self.docs.get(t["doctor"])
                pool = [d] if d is not None and t["doctor"] not in self.hidden else []
            else:
                pool = schedule_policy.pool(s, self.live_docs(), keep=schedule_policy.offering)
            by_wd = {}
            for dia, hora in t["free"]:
                by_wd.setdefault(datetime.date.fromisoformat(dia).isoweekday() % 7, set()).add(hora)
            for wd, hours in sorted(by_wd.items()):
                if any(wd in (b.get("dias") or []) for m in pool
                       for a in doctor_windows.for_service(m, s) for b in self.bands(a)):
                    continue
                restored = False
                for m in pool:
                    old = self.orig_docs.get(m["id"]) or {}
                    bands = [b for e in self.entries(old, s.get("centro")) for b in self.bands(e)
                             if wd in (b.get("dias") or []) and b.get("servicio") in (None, s["id"])]
                    for b in bands:
                        self.add_band(s, m, dict(copy.deepcopy(b), dias=[wd], servicio=s["id"]))
                        restored = True
                if restored or len(pool) != 1:
                    continue
                mins = sorted(_mins(h) for h in hours)
                step = 0
                for a, b in zip(mins, mins[1:]):
                    step = math.gcd(step, b - a)
                step = step if step >= 5 else 20
                self.add_band(s, pool[0], {"dias": [wd], "desde": _hhmm(mins[0]), "hasta": _hhmm(mins[-1] + step),
                                           "cada_min": step, "servicio": s["id"]})

    def tagged_main(self, d):
        """What site_doctors._doctor_tagged_service picks on the in-memory row:
        the tagged services at the doctor's center first, a bookable one
        before a walk-in one, else the schedule's order; None when untagged."""
        from app.patient_web import site_catalog
        centros = d.get("centros") or []
        if not centros and isinstance(d.get("agenda"), dict):
            centros = [{"centro": d.get("centro"), "franjas": self.bands(d["agenda"])}]
        tagged = []
        for c in centros:
            for b in self.bands(c):
                sid = b.get("servicio")
                s = self.svcs.get(sid) if sid in self.listed and sid not in self.hidden else None
                if s is not None and s not in tagged:
                    tagged.append(s)
        here = [s for s in tagged if s.get("centro") == d.get("centro")]
        for group in (here, tagged):
            for s in group:
                if s.get("modo") not in site_catalog._NO_APPOINTMENT_MODES:
                    return s["id"]
            if group:
                return group[0]["id"]
        return None

    def main_of(self, doctor):
        """The service the live row books the doctor into, when the snapshot says."""
        return (self.snap["doctors"].get(doctor["id"]) or {}).get("main")

    def keep_main(self):
        """The live row books a doctor into one service (its main); the tags
        added above must not hand the row another one. Main's windows go
        first; when the tags still pick another service, only main stays
        named."""
        for did, row in self.snap["doctors"].items():
            d, main = self.docs.get(did), row.get("main")
            if d is None or did in self.hidden or main not in self.svcs:
                continue
            pick = self.tagged_main(d)
            if pick == main:
                continue
            if pick is None:
                # untagged: the live row infers by specialty and cluster over the
                # catalog as written, which this run changes; a tag is a stated fact
                # that outranks it, harmless where main is all the center books
                if not set(self.services_at(d, self.svcs[main].get("centro"))) <= {main}:
                    continue
            if d.get("centros"):
                d["centros"].sort(key=lambda e: not any(b.get("servicio") == main for b in self.bands(e)))
                if self.tagged_main(d) == main:
                    self.touch("medicos", did)
                    self.notes["main_first"] += 1
                    continue
            # Still another service: a window tagged with it stops naming it (an
            # untagged window still books every service the doctor is in), and
            # when nothing names main, main's center's windows name it.
            centro = self.svcs[main].get("centro")
            holders = d.get("centros") or ([d["agenda"]] if isinstance(d.get("agenda"), dict) else [])
            for e in holders:
                for b in self.bands(e):
                    if b.get("servicio") not in (None, main):
                        b.pop("servicio")
            if self.tagged_main(d) != main:
                for e in holders:
                    if (e.get("centro") or d.get("centro")) == centro:
                        for b in self.bands(e):
                            b["servicio"] = main
            self.touch("medicos", did)
            self.notes["main_untagged"] += 1

    def add_band(self, s, doctor, band):
        """A window for `s` in the doctor's schedule object that books it there."""
        mine = self.holders(s, doctor)
        if mine:
            mine[0].setdefault("franjas", []).append(band)
        else:
            doctor.setdefault("centros", []).append({"centro": s.get("centro"), "franjas": [band],
                                                     "excepciones": []})
        self.touch("medicos", doctor["id"])
        self.notes["bands_restored"] += 1

    def holders(self, s, doctor):
        """The doctor's schedule objects that book `s`."""
        from app.modules.turnos import doctor_windows
        return [h for h in self.entries(doctor, s.get("centro")) if doctor_windows.service_schedule(h, s["id"])]

    def unbooked_extra(self, s, doctor):
        """A doctor with no window for `s`, which is not the service its row books
        into: nothing to state (no window, no hour), and a window tagged `s`
        would move the row's main. When no doctor of the pool has a window,
        apply_states gives the state to the service's own schedule instead."""
        return (doctor is not None and self.main_of(doctor) not in (None, s["id"])
                and not any(self.bands(h) for h in self.holders(s, doctor)))

    def ensure_bands(self, s, doctor):
        """`_next_opening` reads only agendas with windows: give one when there is none."""
        if any(self.bands(a) for a, _ in self.agendas(s, doctor)):
            return
        if doctor is None:
            self.service_agenda(s)["franjas"] = [dict(DEFAULT_BAND)]
            self.touch("servicios", s["id"])
        else:
            band = dict(DEFAULT_BAND, servicio=s["id"])
            mine = [h for h in self.entries(doctor, s.get("centro"))
                    if all(b.get("servicio") == s["id"] for b in self.bands(h))]
            if mine:
                mine[0].setdefault("franjas", []).append(band)
            else:
                doctor.setdefault("centros", []).append({"centro": s.get("centro"), "franjas": [band],
                                                         "excepciones": []})
            self.touch("medicos", doctor["id"])
        self.notes["bands_added"] += 1

    def closure_holders(self, s, doctor):
        if doctor is None:
            self.touch("servicios", s["id"])
            return [self.service_agenda(s)]
        self.touch("medicos", doctor["id"])
        return self.holders(s, doctor)

    def apply_opening(self, t, s, doctor):
        from app.modules.turnos import booking_horizon, site_holidays
        x0 = datetime.date.fromisoformat(t["opening"]["dia"])
        hora = t["opening"].get("hora") or "00:00"
        if doctor is None:
            s["apertura_turnos"] = hora
            self.touch("servicios", s["id"])
        else:
            if self.unbooked_extra(s, doctor):
                return
            self.open_hours.setdefault(doctor["id"], {}).setdefault(hora, []).append(s["id"])
        self.ensure_bands(s, doctor)
        dmax = max(booking_horizon.days_for(s, o) for a, o in self.agendas(s, doctor) if self.bands(a))
        target = x0 + datetime.timedelta(days=dmax - 1)
        days = dmax
        while site_holidays.closures_for(target.isoformat()) and days < booking_horizon.MAX_DAYS:
            # a holiday closes every schedule that day: open the window one day wider instead
            target += datetime.timedelta(days=1)
            days += 1
        if days != dmax:
            self.widen(s, doctor, days)
        for h in self.closure_holders(s, doctor):
            if target > self.today:
                self.add_exc(h, {"desde_fecha": self.today.isoformat(),
                                 "hasta_fecha": (target - datetime.timedelta(days=1)).isoformat(),
                                 "tipo": "cerrado"}, "closures")
            self.add_exc(h, dict(EXTRA, fecha=target.isoformat(), tipo="extra"), "extras")

    def widen(self, s, doctor, days):
        """The booking window that decides `s` with `doctor` becomes `days`
        (per center for a doctor: booking_horizon.center_days reads the first
        entry there, every entry at the center gets it to stay consistent)."""
        if doctor is None:
            s["dias_anticipacion"] = days
            self.touch("servicios", s["id"])
        else:
            at = [e for e in doctor.get("centros") or [] if e.get("centro") == s.get("centro")]
            if not at and isinstance(doctor.get("agenda"), dict):
                at = [doctor["agenda"]]
            for e in at:
                e["dias_anticipacion"] = days
            self.touch("medicos", doctor["id"])
        self.notes["horizon_raised"] += 1

    def apply_closed(self, t, s, doctor):
        if self.unbooked_extra(s, doctor):
            return
        self.ensure_bands(s, doctor)
        end = self.today + datetime.timedelta(days=LONG_CLOSURE_DAYS)
        for h in self.closure_holders(s, doctor):
            self.add_exc(h, {"desde_fecha": self.today.isoformat(), "hasta_fecha": end.isoformat(),
                             "tipo": "cerrado"}, "closures")

    def apply_none(self, t, s, doctor):
        if doctor is None:
            self.service_agenda(s)["franjas"] = []
            self.touch("servicios", s["id"])
            return
        for h in self.holders(s, doctor):
            h["franjas"] = [b for b in self.bands(h) if b.get("servicio") and b["servicio"] != s["id"]]
        self.touch("medicos", doctor["id"])

    def stated(self):
        return {(t["service"], t["doctor"]): t for t in self.snap["targets"] if "free" not in t}

    def apply_states(self):
        """Each schedule that feeds a service takes the live state: the
        doctor's own when the live site gave one, else the service's."""
        from app.modules.turnos import schedule_policy
        stated = self.stated()
        own_free = {(t["service"], t["doctor"]) for t in self.snap["targets"] if "free" in t and t["doctor"]}
        self.open_hours = {}
        for s in self.live_services():
            sid = s["id"]
            if schedule_policy.has_schedule(s):
                if (sid, None) in stated:
                    self._apply(stated[(sid, None)], s, None)
                continue
            if (sid, None) in stated and "opening" in stated[(sid, None)]:
                s["apertura_turnos"] = stated[(sid, None)]["opening"].get("hora") or "00:00"
                self.touch("servicios", sid)
            for m in schedule_policy.pool(s, self.live_docs(), keep=schedule_policy.offering):
                if (sid, m["id"]) in own_free:
                    continue   # the doctor's own live answer outranks the service's
                t = stated.get((sid, m["id"])) or stated.get((sid, None))
                if t:
                    self._apply(t, s, m)
            if (sid, None) in stated and not any(self.bands(a) for a, _ in self.agendas(s)):
                self._apply(stated[(sid, None)], s, None)   # nobody's window carries it: the service's own
        for did, need in self.open_hours.items():
            hora = max(need, key=lambda h: len(need[h]))
            self.docs[did]["apertura_turnos"] = hora
            self.notes["conflicts"] += len(need) - 1

    def _apply(self, t, s, doctor):
        if "opening" in t:
            self.apply_opening(t, s, doctor)
        elif t.get("closed"):
            self.apply_closed(t, s, doctor)
        elif t.get("none"):
            self.apply_none(t, s, doctor)

    def apply_free(self):
        """Block, per schedule and day, every hour the live site does not offer.

        A doctor the live site names keeps its own free hours; the others in
        the pool take the service's (the live answer pools them unnamed)."""
        from app.modules.turnos import booking_horizon, doctor_windows, schedule_policy
        free = {}
        for t in self.snap["targets"]:
            if "free" in t:
                free[(t["service"], t["doctor"])] = {tuple(x) for x in t["free"]}
        stated = self.stated()
        live_free = {sid for sid, _ in free}
        wanted = {}   # id(holder) -> (holder, {(dia, hora): [block?, ...]})

        def want(holder, d, hours, f):
            slot = wanted.setdefault(id(holder), (holder, {}))[1]
            for h in hours:
                slot.setdefault((d, h), []).append((d, h) not in f)

        def window(f, s, owner):
            days = sorted({d for d, _ in f})
            n = booking_horizon.available_days(s, owner, self.now)
            last = self.today + datetime.timedelta(days=max(n - 1, 0))
            if days and days[-1] > last.isoformat():
                return None
            if len(days) >= SLOT_DAYS:
                last = datetime.date.fromisoformat(days[-1])
            return last

        live = {s["id"]: s for s in self.live_services()}
        for sid in live_free:
            s = live.get(sid)
            if s is None:
                continue
            if schedule_policy.has_schedule(s):
                if (sid, None) in stated:
                    continue
                f = free.get((sid, None), set()) | {x for (k, _), v in free.items() if k == sid for x in v}
                last = window(f, s, None)
                if last is None:
                    self.notes["mismatch"].append(("horizon", sid, None))
                    continue
                for d in self._days(last):
                    want(self.service_agenda(s), d.isoformat(), self.day_hours(s["agenda"], d), f)
                self.touch("servicios", sid)
                continue
            for m in schedule_policy.pool(s, self.live_docs(), keep=schedule_policy.offering):
                own = (sid, m["id"]) in free
                if (sid, m["id"]) in stated or (not own and (sid, None) in stated):
                    continue
                f = free.get((sid, m["id"]), free.get((sid, None), set()))
                last = window(f, s, m)
                if last is None:
                    self.raise_horizon(s, m, f)
                    last = window(f, s, m)
                if last is None and not own:
                    n = booking_horizon.available_days(s, m, self.now)
                    last = self.today + datetime.timedelta(days=max(n - 1, 0))
                if last is None:
                    self.notes["mismatch"].append(("horizon", sid, m["id"]))
                    continue
                holders = self.holders(s, m)
                for d in self._days(last):
                    hours = set()
                    for a in doctor_windows.for_service(m, s):
                        hours |= self.day_hours(a, d)
                    for h in holders:
                        sched = doctor_windows.service_schedule(h, sid)
                        if sched:
                            want(h, d.isoformat(), hours & self.day_hours(sched, d), f)
                self.touch("medicos", m["id"])

        for holder, slots in wanted.values():
            by_day = {}
            for (d, h), votes in slots.items():
                if all(votes):
                    by_day.setdefault(d, set()).add(h)
                elif any(votes):
                    self.notes["conflicts"] += 1
            for d, blocked in sorted(by_day.items()):
                every = sorted(self.day_hours(holder, datetime.date.fromisoformat(d)) | blocked, key=_mins)
                run = []
                for h in every + [None]:
                    if h is not None and h in blocked:
                        run.append(h)
                        continue
                    if run:
                        hasta = h if h is not None else _hhmm(min(_mins(run[-1]) + 1, 24 * 60 - 1))
                        if hasta <= run[0]:
                            hasta = _hhmm(_mins(run[-1]) + 1)
                        self.add_exc(holder, {"fecha": d, "tipo": "bloqueado", "desde": run[0],
                                              "hasta": hasta}, "blocks")
                        run = []

    def raise_horizon(self, s, m, f):
        """The live site offers a day past the target's window: open the doctor's window there."""
        from app.modules.turnos import booking_horizon
        days = sorted({d for d, _ in f})
        need = (datetime.date.fromisoformat(days[-1]) - self.today).days + 2
        if need > booking_horizon.days_for(s, m):
            self.widen(s, m, need)

    def _days(self, last):
        d = self.today
        while d <= last:
            yield d
            d += datetime.timedelta(days=1)

    def check(self):
        """What the in-memory result says next to the snapshot, target by target."""
        bad = []
        now_hhmm = self.now.strftime("%H:%M")
        for t in self.snap["targets"]:
            s = self.svcs.get(t["service"])
            doctor = self.docs.get(t["doctor"]) if t["doctor"] else None
            if s is None or (t["doctor"] and doctor is None):
                bad.append(("missing", t["service"], t["doctor"]))
                continue
            if "free" in t:
                want = {tuple(x) for x in t["free"]
                        if x[0] > self.today.isoformat() or (x[0] == self.today.isoformat() and x[1] > now_hhmm)}
                got = self.free_now(s, doctor)
                if got != want:
                    bad.append(("free", t["service"], t["doctor"], len(want - got), len(got - want),
                                sorted(want - got)[:3], sorted(got - want)[:3]))
            elif "opening" in t:
                o = self.opening(s, doctor) or {}
                exp = {"estado": "fecha", "dia": t["opening"]["dia"], "hora": t["opening"].get("hora") or ""}
                if o != exp:
                    bad.append(("opening", t["service"], t["doctor"], exp["dia"], exp["hora"],
                                "got", o.get("dia"), o.get("hora")))
            elif t.get("closed"):
                if (self.opening(s, doctor) or {}).get("estado") != "sin_fechas":
                    bad.append(("closed", t["service"], t["doctor"]))
        return bad

    def write(self, dry):
        from app.core import db_catalog
        from app.patient_web import catalog
        out, errors = [], []
        for tipo, i in sorted(self.touched):
            doc = (self.svcs if tipo == "servicios" else self.docs)[i]
            # the live site's names are mirrored as they are, not typed here:
            # the panel's person-name rule is for data entry
            norm, err = catalog.validate(tipo, doc, i in self.new, name_rule=False)
            if err:
                errors.append((tipo, i, err))
                continue
            out.append((tipo, i, norm, i in self.hidden))
        if dry or errors:
            return out, errors
        undo = {"taken_at": self.snap.get("taken_at"), "rows": []}
        for n, (tipo, i, norm, hide) in enumerate(out):
            row = db_catalog.catalog_get(tipo, i)
            was_deleted = row is not None and bool(row.get("borrado", row.get("deleted")))
            undo["rows"].append({"tipo": tipo, "id": i, "row": None if row is None else {
                "doc": row["doc"], "borrado": was_deleted}})
            # a row the target had deleted stays deleted: the mirror never brings one back
            out[n] = (tipo, i, norm, hide or was_deleted)
        os.makedirs(os.path.dirname(UNDO), exist_ok=True)
        with open(UNDO, "w", encoding="utf-8") as fh:
            json.dump(undo, fh, ensure_ascii=False)
        for tipo, i, norm, hide in out:
            db_catalog.catalog_upsert(tipo, i, norm, borrado=hide)
        catalog.invalidate()
        return out, errors


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("snapshot", nargs="?")
    p.add_argument("--host", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--restore", action="store_true")
    a = p.parse_args(argv)
    _guard(a.host)
    if a.restore:
        restore()
        return 0
    if not a.snapshot:
        p.error("snapshot required")
    with open(a.snapshot, encoding="utf-8") as fh:
        snap = json.load(fh)
    from app.patient_web import site_base
    now = site_base._now_art()
    if str(snap.get("taken_at", ""))[:10] != now.date().isoformat():
        print("warning: the snapshot is from", snap.get("taken_at"), "- today is", now.date())
    if _load_undo():
        if a.dry_run:
            print("warning: the catalog is already mirrored; a dry run reads it as it is - --restore first")
        else:
            restore()
    m = Mirror(snap, now)
    m.run()
    bad = m.check()
    out, errors = m.write(a.dry_run)
    print(json.dumps({"dry_run": a.dry_run, "rows": len(out), "new_doctors": len(m.new),
                      "hidden": len(m.hidden), **{k: v for k, v in m.notes.items() if k != "mismatch"},
                      "horizon_mismatch": m.notes["mismatch"], "errors": errors,
                      "targets_off": len(bad), "off": bad[:60]}, ensure_ascii=False, indent=1))
    # 3: written, but some targets differ from the snapshot (listed in "off")
    return 1 if errors else (3 if bad else 0)


if __name__ == "__main__":
    sys.exit(main())
