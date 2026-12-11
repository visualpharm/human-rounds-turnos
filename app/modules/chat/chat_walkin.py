"""When to come to a walk-in service, written by the code (usability round 38, J4).

«¿cuándo puedo llevar a Benjamín al dentista sin turno?» was answered «es sin
turno, por orden de llegada» with no day: the window was the model's to write
from the row's `ahora`, and it left it out; the next turn it invented the
closed weekdays. A turn that only looked services up and found walk-in rows
with a reading (`ahora`, `chat_tools._estado_sin_turno`: the page's own
reading, closures and the person's age group included) now prints that
reading as the service page prints it — «Próxima atención: Lun 7 cerrado;
Mié 9 de 8 a 11:30 (odontopediatría)» — and every sentence of the model that
states that service's hours or names a weekday for it goes; a sentence about
another service of the turn stays, and so do the paragraph breaks (code review
of round 38, finding 6)."""
from app.core import i18n
from app.modules.chat import chat_facts

_MAX_ROWS = 3


def _walkin_rows(tools):
    """Every tool row of a service not booked here that carries a walk-in
    reading, once per service and centre, in the tools' order."""
    filas, vistos = [], set()

    def andar(valor, hondo=0):
        if hondo > 5:
            return
        if isinstance(valor, dict):
            if (valor.get("ahora") and valor.get("nombre") and valor.get("se_pide_por_aca") is False
                    and not valor.get("cerrado")):
                clave = (str(valor.get("nombre")), str(valor.get("centro") or ""))
                if clave not in vistos:
                    vistos.add(clave)
                    filas.append(valor)
            for v in valor.values():
                if isinstance(v, (dict, list)):
                    andar(v, hondo + 1)
        elif isinstance(valor, list):
            for v in valor:
                andar(v, hondo + 1)

    for _nombre, resultado in tools or []:
        andar(resultado)
    return filas


def _phrase(fila, idioma):
    ahora = str(fila.get("ahora") or "").strip()
    if not fila.get("cerrado_ahora"):
        return ahora
    return i18n.t_or("service.walkin.next", "Próxima atención: {when}", idioma, when=ahora)


def _chosen(tools, pedido="", escrito=""):
    """The walk-in rows whose window the answer prints: only on a turn that
    looked services up and did nothing else, the rows the message or the
    answer names (the one row when it found one), up to three."""
    if not chat_facts._only_lookups(tools):
        return []
    filas = _walkin_rows(tools)
    if not filas:
        return []
    nombradas = [f for f in filas if chat_facts._named(f.get("nombre"), escrito, pedido)]
    if not nombradas and len(filas) == 1:
        nombradas = filas
    if len(nombradas) > 1:
        nombradas = [f for f in nombradas if chat_facts._named(f.get("centro"), escrito, pedido)] or nombradas
    return nombradas[:_MAX_ROWS]


def _service_names(tools):
    """The names of every service row of the tools (a row that says whether
    it is booked here), once each."""
    nombres = []

    def andar(valor, hondo=0):
        if hondo > 5:
            return
        if isinstance(valor, dict):
            if "se_pide_por_aca" in valor and valor.get("nombre"):
                nombre = str(valor.get("nombre"))
                if nombre not in nombres:
                    nombres.append(nombre)
            for v in valor.values():
                if isinstance(v, (dict, list)):
                    andar(v, hondo + 1)
        elif isinstance(valor, list):
            for v in valor:
                andar(v, hondo + 1)

    for _nombre, resultado in tools or []:
        andar(resultado)
    return nombres


def _about_the_walkin(frase, propios, ajenos):
    """True when a sentence with hours or weekdays is about the walk-in
    service whose window replaces it: it names that service (its whole name
    or a part of it, «Pediatría: Demanda espontánea»), or names no other
    service of the turn at all. A sentence about another service («Pediatría
    da turnos el martes…») is that service's and stays (code review of round
    38, finding 6). A part of the walk-in's name that IS another service's
    name counts as that other service."""
    otros = [n for n in ajenos if chat_facts._named(n, frase)]
    planos = {chat_facts._norm(n) for n in otros}
    suyos = [p for p in propios if chat_facts._named(p, frase) and chat_facts._norm(p) not in planos]
    return bool(suyos) or not otros


def window_line(tools, pedido="", escrito="", idioma=None):
    """The walk-in window of the rows this turn found (`_chosen`), or ""."""
    elegidas = _chosen(tools, pedido, escrito)
    if not elegidas:
        return ""
    if len(elegidas) == 1:
        return _phrase(elegidas[0], idioma)
    lineas = []
    for f in elegidas:
        lugar = " — ".join(filter(None, (str(f.get("nombre") or ""), str(f.get("centro") or ""))))
        lineas.append(f"{lugar}: {_phrase(f, idioma)}")
    return "\n".join(lineas)


def with_window(texto, linea, tools=None, pedido="", escrito=None):
    """`texto` without the model's hours and weekdays of the walk-in service
    the window is for (`_about_the_walkin`: a sentence about another service
    of the turn stays), `linea` where the first of them was, else before a
    closing question, else at the end. The paragraph breaks stay (code
    review of round 38, finding 6)."""
    import re
    from app.modules.chat import chat_agent
    escrito = texto if escrito is None else escrito
    elegidas = [str(f.get("nombre") or "") for f in _chosen(tools, pedido, escrito)]
    propios = []
    for nombre in elegidas:
        propios += [nombre] + [p.strip() for p in nombre.split(":") if len(p.strip()) >= 4]
    enteros = {chat_facts._norm(n) for n in elegidas}
    ajenos = [n for n in _service_names(tools) if chat_facts._norm(n) not in enteros]
    salida, primero = [], None
    for renglon in str(texto or "").split("\n"):
        if not renglon.strip():
            salida.append("")
            continue
        quedan = []
        for frase in chat_facts.sentences(renglon):
            dias = chat_agent._days_named(chat_agent._sin_dias_del_mes(frase))
            if (chat_facts._hours_in(frase, False) or dias) and _about_the_walkin(frase, propios, ajenos):
                if primero is None:
                    primero = len(salida) + (1 if quedan else 0)
                continue
            quedan.append(frase)
        if quedan:
            salida.append(" ".join(quedan))
    while salida and not salida[-1].strip():
        salida.pop()
    if primero is None:
        primero = len(salida)
        if salida and salida[-1].rstrip().endswith(("?", "？")):
            primero -= 1
    partes = ["\n".join(salida[:primero]).strip(), linea, "\n".join(salida[primero:]).strip()]
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(p for p in partes if p))
