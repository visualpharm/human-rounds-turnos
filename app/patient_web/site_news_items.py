"""patient_web/site_news_items.py — the news items themselves (/news and the panel's «Novedades»).

The curated list `_NEWS` and the markers that say who sees an item. Rendering, translation and
search of the items live in `site_news`; this module imports nothing, so it sits at the bottom
of the layers (`tests/test_patient_site_domain_modules.py`). Split out of `site_news` on
2026-12-07 when the list pushed that module over the size limit.
"""


# Changelog history (/news, minor footer link). Editorial, curated from the
# git log: only changes a patient or the hospital NOTICE — no spacing,
# cache-bump or minor-tweak entries (the product owner, 2026-07-15).
#
# P("…") marks a news item that was born from a hospital request (the reference-deployment counterpart
# reference deployment and his team, in the July 8/15/24 meetings) — /news/pedidos shows
# only those. It's a str subclass on purpose: everything that already treated
# the news item as plain text keeps working the same (the product owner, 2026-07-27).
#
# Three more markers decide WHO sees an item (demo review 2026-11-15); the
# data stays in the file and in the translation sweep either way, they only
# filter the public page. They compose: R(S("…")), S(P("…")).
#   S("…")  staff/panel change — never on the patient page.
#   R("…")  names the reference deployment (its domain, its programs, its
#           look): shown only where that pack is active, never on the demo
#           or another installation.
#   X("…")  stale or no longer true — hidden everywhere.
# Two more say which login feature the item describes, so an installation
# where an identity portal switched that feature off does not announce it
# (2026-11-15). The panel's own staff login needs none: those items are S.
#   D("…")  our own patient sign-up and sign-in (DNI photo, RENAPER, claims on
#           a DNI that has an account, unverified accounts, password, editing
#           the DNI) — hidden where patients sign in through the portal.
#   M("…")  the account's AI-assistant connection (MCP) — hidden where the
#           municipal gateway closes it.
_FLAGS = ("requested", "staff", "reference", "retired",
          "own_signup", "assistant_link")


class _Item(str):
    # One default per name in _FLAGS (test_novedades pins the two together).
    requested = staff = reference = retired = False
    own_signup = assistant_link = False
    # Who in the PANEL is told about a staff item (see S below); None = nobody.
    panel = None


def _mark(texto, flag):
    item = _Item(texto)
    for name in _FLAGS:
        setattr(item, name, getattr(texto, name, False))
    item.panel = getattr(texto, "panel", None)
    setattr(item, flag, True)
    return item


def P(texto):
    return _mark(texto, "requested")


def S(texto, *, to=None, area=None, key=None, link=None):
    """A staff/panel item. Without `to` it stays in the file and is never shown
    (the history). With `to` it is also announced in the panel's «Novedades»
    to the people it touches (2026-11-26, `admin_panel/staff_news.py`):
      to    the roles that see it («admin», «medico», «admisionista», «reportes»);
            a custom role slug works too; `"*"` = every role.
      area  a word of a center's slug («zoonosis»): only staff working in such a
            center, plus the admin who works in all of them, see it.
      key   a short stable id (what «read» is stored by); never reuse or rename.
      link  the panel path the «Ver» link opens (`/admin/services`)."""
    item = _mark(texto, "staff")
    if to:
        if not key:
            raise ValueError("a panel news item needs a key")
        item.panel = {"to": (to,) if isinstance(to, str) else tuple(to),
                      "area": area or "", "key": key, "link": link or ""}
    return item


def R(texto):
    return _mark(texto, "reference")


def X(texto):
    return _mark(texto, "retired")


def D(texto):
    return _mark(texto, "own_signup")


def M(texto):
    return _mark(texto, "assistant_link")


_NEWS = [
    ("8 de diciembre de 2026", [
        'Entre opciones parecidas del mismo centro, el <b>buscador</b> muestra primero la de turno más cercano.',
        'Una palabra de tiempo como «días» ya no trae resultados de <b>diabetes</b>.',
        'Al crear tu cuenta, la lista de <b>localidades</b> y las pistas de código postal y teléfono son las de tu zona.',
    ]),
    ("7 de diciembre de 2026", [
        'En la página de un <b>médico</b>, el día extra con fecha aparece bajo el servicio y el centro donde se reserva, y se dice una sola vez.',
        'El comprobante de un turno <b>confirmado</b> trae la misma preparación que el de la solicitud enviada.',
        'Si buscás algo de la <b>tiroides</b>, el buscador te lleva primero a Endocrinología.',
        'Después de subir la <b>orden</b>, el paso siguiente te dice que la recibimos.',
        'Una <b>sala</b> con nombre se escribe sola, y «consultorio» va solo delante de un número.',
        'En la página de un <b>médico</b>, el horario muestra su semana habitual: un día cerrado solo esta semana ya no lo borra si vuelve a abrir más adelante.',
        'La página de un grupo sin turno muestra la nota de la <b>primera entrevista</b> debajo de los requisitos, sin repetirla.',
        'Si <b>Mis turnos</b> no puede actualizarse, la lista sigue a la vista con un «Reintentar».',
        'El <b>buscador</b> ya no esconde las demás opciones cuando la primera no tiene turno.',
        'Una letra suelta, como la B de <b>hepatitis</b> B, ya no achica los resultados de la búsqueda.',
        'En <b>Cancelados</b>, el último turno que cancelaste aparece primero.',
        'Al <b>cancelar</b> un pedido, te decimos que dejamos de avisarte si se libera un turno antes.',
        S('El día de un <b>médico</b> con agendas abiertas y nadie anotado dice que no hay turnos aprobados para hoy.'),
    ]),
    ("6 de diciembre de 2026", [
        'En la página de un servicio, cada <b>médico</b> muestra su próximo turno de ese servicio en ese centro, y no el de otro centro.',
        'La <b>atención sin turno</b> nombra cada día cerrado antes de la próxima apertura, y si son tres días o más lo dice como «cerrado hasta» esa fecha.',
        'La página de <b>donación de sangre</b> muestra el centro que la hace, con su dirección y su horario propio, no el horario general del hospital.',
        'Trabajo social deja de recibir la guía de <b>salud mental</b>.',
        'El título de un turno <b>pendiente</b> dice que el centro lo confirma.',
        'En <b>Mis turnos</b>, un pedido que cancelaste antes de que lo aprobaran aparece en <b>Cancelados</b> si el día que pediste todavía no pasó.',
        'Si sacás un turno para <b>otra persona</b> de tu cuenta, la tarjeta, el email, WhatsApp y el asistente piden el <b>DNI</b> de esa persona y el tuyo. Si el turno es tuyo, seguís viendo <b>Tu DNI</b>.',
        'La guía de un <b>estudio</b> que exige orden la pide sin condiciones, y los minutos de llegada son los del propio servicio.',
        'En el listado, la <b>atención sin turno</b> nombra todas las franjas del día.',
        'Si escribís el nombre completo de un <b>centro</b>, sus servicios aparecen primero.',
    ]),
    ("5 de diciembre de 2026", [
        'El <b>buscador</b> entiende mejor lo que escribís: «médico de adultos» te lleva a Clínica médica de adultos, <b>DIU</b> o implante encuentran Planificación familiar, y palabras como «por», «sobre» o «entre» ya no desvían la búsqueda.',
        'Si te mandaron a un servicio («me dijeron traumatólogo»), el buscador lo pone <b>primero</b>, antes que el lugar donde ya estuviste.',
        'Si no tenés la orden, la búsqueda te ofrece primero los servicios que <b>no la piden</b>, y «No tengo la orden» te propone uno abierto en ese centro antes que Medicina general.',
        'Cuando un servicio todavía no abrió su agenda, el <b>chat</b> y WhatsApp te dicen desde cuándo se habilitan los turnos y cierran con «Contanos tu caso».',
        'La guía de <b>qué llevar</b> es la misma en la página del servicio, el asistente, la tarjeta de Mis turnos, el email y WhatsApp, y no trae la línea de otra especie (perro o gato).',
        'En <b>Mis turnos</b>, los turnos cancelados que todavía no pasaron van a <b>Cancelados</b>, y «Tu DNI» aparece una sola vez.',
        'El calendario de <b>cualquier profesional</b> ya no dice que no atiende un día que está en verde, y al cambiar un turno pedido con cualquier profesional se abren todos los del servicio.',
        'Al elegir otra fecha en el calendario se ve su <b>título</b>, y la atención sin turno de un servicio va primero en el lugar que abre antes.',
        'El primer paso para quien entra por primera vez se llama <b>Crea tu cuenta o ingresa</b>.',
        S('El botón <b>Descargar</b> de Pacientes de hoy vuelve a exportar la lista, y el nombre del paciente con el enlace del HSI ya no se corta en la cola.'),
    ]),
    ("28 de noviembre de 2026", [
        'En <b>Mis turnos</b>, el contador de turnos coincide con la lista, y el comprobante de cada turno trae la <b>dirección</b> del centro, el nombre del profesional y el enlace para volver a Mis turnos.',
        'El comprobante te dice si el turno <b>no pide orden</b>, y si tu orden no se reconoce, seguís con el servicio que elegiste.',
        'Si buscás por un síntoma como la angustia, el buscador te lleva a <b>Psicología</b>, y una búsqueda sin resultados te orienta a Medicina general.',
        'En el <b>buscador</b>, cada médico muestra su especialidad.',
        'En un turno de agenda compartida, la página te avisa que el <b>profesional</b> lo asigna el centro.',
        'Al agregar una persona a cargo podés elegir <b>nieto</b> o sobrino entre los vínculos.',
        'En <b>Centros</b> ya se ve el mapa, y la lista de cobertura se lee bien en el celular.',
        S('<b>Pacientes de hoy</b> del médico: en el celular cada paciente es un bloque con el triaje junto al nombre e «Iniciar consulta» a la derecha; en la tableta la tabla ocupa todo el panel.',
          to="medico", key="pacientes-hoy-medico-movil", link="/admin/pacientes"),
        S('La <b>consulta</b> se lee como SOAP: arriba la alarma y la queja del paciente, y los diagnósticos y estudios que sugiere la lectura van primeros en sus listas.',
          to="medico", key="consulta-soap"),
        S('En el celular, <b>Novedades</b> y <b>Tu opinión</b> se abren desde Cuenta, cuyo icono lleva el contador de no leídas.',
          to="*", key="cuenta-novedades-movil"),
    ]),
    ("27 de noviembre de 2026", [
        'En <b>Mis turnos</b>, cada turno tiene <b>Cambiar día u hora</b>: elegís otro día y horario y el turno se mueve, sin cancelarlo ni pedir uno nuevo. El mismo enlace llega en el email de confirmación.',
        'Los correos de un turno para tu mascota ahora nombran al <b>animal</b>.',
        'El aviso de que ya tenés un turno nombra el servicio igual que el <b>buscador</b>.',
        'Si pedís el turno desde la computadora, podés sacar la foto de la orden con el celular escaneando un <b>código QR</b>, y seguir donde estabas.',
        'En la página de cada centro, cada <b>servicio</b> lleva a su propia página.',
        'Al agregar una persona a cargo, entre los vínculos podés elegir <b>Madre</b> o Padre.',
        'Al pedir un turno de Zoonosis se ofrecen solo los animales de la <b>especie</b> que atiende ese servicio.',
        S('Al terminar <b>Cerrar días</b> se ve a quién se avisó y a quién hay que llamar, con su teléfono.',
          to=("admin", "admisionista"), key="cerrar-dias-avisos", link="/admin/solicitudes"),
        S('El texto de <b>Cartel</b> que nadie reescribió ahora cambia solo cuando cambia la forma de atención del servicio.',
          to="admin", key="cartel-segun-atencion", link="/admin/services"),
        S('<b>Crear turno</b> queda abierto mientras guarda y confirma paciente, servicio, centro y médico; al dar de alta un paciente podés anotar su teléfono.',
          to=("admin", "admisionista"), key="crear-turno-confirmacion", link="/admin/pacientes"),
        S('La lista de <b>Médicos</b> muestra y filtra todos los centros de cada uno, y las fichas de servicios y médicos enlazan a su página pública.',
          to="admin", key="medicos-por-centro", link="/admin/doctors"),
        S('Los <b>horarios</b> de un médico o de un servicio rigen desde una fecha: debajo de las horas dice «Cambio válido a partir del», el cambio programado se ve y se cancela, y los turnos que quedan fuera del nuevo horario se mueven con el asistente de Cerrar días.',
          to=("admin", "admisionista"), key="horarios-desde-fecha", link="/admin/doctors"),
        'En el turno de Zoonosis, si tu animal ya figura como <b>castrado</b>, el paso del animal lo dice y te muestra las dos salidas; <b>Mis animales</b> tiene botones y campos propios.',
        'Desde <b>Mis animales</b> podés pedir el turno de cada uno, y si ya tiene uno lo ves ahí con lo que tenés que llevar.',
        'En Mis turnos y en los correos, el turno de tu mascota dice su nombre y trae la <b>preparación</b> para animales, no la de personas.',
        'Si tu mascota tiene menos de dos años, podés cargar su edad en <b>meses</b>.',
        'El buscador también entiende frases como «me duele una muela desde anoche», y las <b>palabras cortas</b> ya no traen resultados de más: «tos» no muestra «adultos».',
        'Al terminar de pedir un turno, la página te dice por qué <b>medio</b> te vamos a avisar.',
        'En el paso <b>Subí tu orden</b> ya podés leer cómo prepararte para el estudio.',
        'En <b>Otras fechas</b>, el calendario empieza en la semana del primer día con lugar.',
        'Para <b>retirar o entregar</b> resultados ya no te mostramos indicaciones de ayuno ni te hablamos de la orden.',
        'La <b>entrevista previa</b> reconoce más señales de alarma, como dolor de pecho con falta de aire o debilidad de medio cuerpo, en castellano y en inglés, y te indica ir a la guardia.',
        'Podés usar el sitio mejor con el <b>teclado</b>: el primer Tab ofrece «Saltar al contenido».',
        S('Con el <b>teclado</b>, las ventanas del panel retienen el Tab, se cierran con Escape y te devuelven al botón que las abrió.',
          to="*", key="teclado-panel"),
        S('En <b>Crear turno</b>, cada servicio sugerido muestra su primer día y horario libre.',
          to=("admin", "admisionista"), key="crear-turno-primer-libre", link="/admin/pacientes"),
        S('En los horarios de un médico que atiende en varios centros se ve arriba su <b>semana</b> en cada uno, y los cierres pasados quedan plegados.',
          to="admin", key="semana-por-centro", link="/admin/doctors"),
        S('La ficha del paciente muestra la <b>fecha de nacimiento</b> sin abrir la edición.',
          to=("admin", "admisionista"), key="ficha-nacimiento", link="/admin/pacientes"),
        S('<b>Zoonosis</b>: si buscás a alguien que no tiene turno en el día que estás viendo, te decimos qué otro día viene. El peso del animal se ve junto a sus datos.'),
    ]),
    ("26 de noviembre de 2026", [
        S('<b>Zoonosis</b>: nueva pantalla <b>Animales</b> con los animales, sus dueños y sus visitas, y <b>preguntas antes de la castración</b> que podés editar. Quien reserva ve «Para Toto · Cambiar» y puede continuar con un animal ya cargado.',
          to=("admin", "admisionista"), area="zoonosis", key="zoonosis-animales", link="/admin/animales"),
        S('Ya no hace falta cargar un «técnico» ni una «enfermería» para que la gente saque turno: <b>se saca turno directo al servicio</b>, con el horario del servicio. Los servicios que antes se apoyaban en esa fila usan ahora su propio horario.',
          to="admin", key="servicio-sin-tecnico", link="/admin/services"),
        S('Nueva pantalla <b>Tu opinión</b> para el personal: un campo para contar qué falta o qué mejorar; llega al equipo de Human Rounds.',
          to="*", key="tu-opinion", link="/admin/opinion"),
        S('Al <b>invitar a un médico</b> ya no hace falta escribir su email: el médico lo completa en el enlace. El mensaje queda listo para copiar desde el primer clic y el médico entra directo a <b>Pacientes de hoy</b>.',
          to=("admin", "medico"), key="invitar-medico-enlace", link="/admin/users"),
        S('<b>Zoonosis</b>: en cada reserva de castración se ve el animal (especie, raza, sexo, edad y peso) antes de aprobarla.',
          to=("admin", "admisionista"), area="zoonosis", key="zoonosis-animal", link="/admin/solicitudes"),
        'El turno de <b>castración</b> en Zoonosis se pide en línea, a tu nombre; la vacunación antirrábica sigue siendo sin turno.',
        'En <b>Mis animales</b> queda cargado tu perro o gato: lo elegís al pedir el turno y su nombre aparece en la confirmación y en Mis turnos.',
        'Antes de una castración te hacemos unas <b>preguntas</b> sobre tu animal; si ya figura como castrado, te mostramos cómo corregirlo o escribir al centro.',
        'El <b>buscador</b> del inicio entiende una frase dicha con tus palabras, como «un médico para gente grande».',
        'En el teléfono, las <b>pestañas</b> de Mi cuenta se ven todas, en varias filas.',
        'En los servicios que se confirman solos, al pedir el turno ya te decimos que <b>queda confirmado</b>.',
        'Al agregar un <b>hijo a cargo</b>, si falta un dato o está mal, te decimos cuál antes de enviar.',
        R('Si tocás <b>Ingresar</b> en el inicio, llegás directo a Mis turnos.'),
        'Las variantes de un servicio se leen con su <b>nombre corto</b>, como «Salud de la mujer», en las páginas de los centros, el buscador y los pasos del turno.',
        S('<b>Cerrar días</b> ahora abre un asistente que reparte los turnos afectados, muestra cómo se avisa a cada paciente y permite resolver los casos sin lugar antes de confirmar. Un médico puede tener días cerrados propios dentro de la agenda de un servicio.',
          to=("admin", "admisionista"), key="cerrar-dias-asistente", link="/admin/solicitudes"),
        S('El panel tiene la pantalla <b>Novedades</b>, con los cambios que te tocan y la cuenta de los que todavía no leíste.',
          to="*", key="novedades-panel", link="/admin/novedades"),
        S('La ficha de un paciente activo tiene <b>Crear turno</b> con la persona ya elegida, las sugerencias se recorren con las flechas y Servicios encuentra un subtipo por su grupo.',
          to=("admin", "admisionista"), key="crear-turno-desde-ficha", link="/admin/pacientes"),
        S('Nuevo reporte <b>Turnos del año</b>: los turnos aprobados por servicio y por mes, con el total.',
          to=("admin", "reportes"), key="turnos-del-anio", link="/admin/reportes"),
        S('<b>Zoonosis</b> y el hospital quedan separados: cada equipo ve solo sus centros, turnos y personas. Los turnos de Zoonosis no pasan por HSI.'),
    ]),
    ("25 de noviembre de 2026", [
        'Si el mostrador <b>cancela o reprograma</b> tu turno, te llega un aviso por WhatsApp.',
        'Si un turno se borra en HSI, se <b>cancela solo</b> y se le avisa al paciente; el mostrador lo ve como «Cancelado en HSI».',
        S('Desde la tarjeta del turno se puede <b>reprogramar</b> (respeta capacidad, asistencia y sobreturno) y <b>cancelar</b> desde el calendario del médico. Los turnos de una agenda cerrada se reprograman <b>en grupo</b> con una sola confirmación.'),
        S('El <b>Historial de cambios</b> de los datos del paciente está en la tarjeta del turno, la agenda del médico y la ficha del paciente, con <b>Restaurar</b>.'),
        S('La tarjeta del calendario del médico abre cualquier turno, nombra el servicio y muestra el email de la cuenta del paciente.'),
        S('La <b>búsqueda</b> usa una sola regla en todo el panel y en los listados: empieza por cada palabra, en cualquier orden y sin acentos.'),
        S('En <b>Crear turno</b> y <b>Nuevo paciente</b> hay dos botones, <b>Escanear DNI</b> y <b>Foto del DNI</b>; la pistola de código de barras carga el DNI al instante.',
          to=("admin", "admisionista"), key="escanear-dni", link="/admin/pacientes"),
        S('El <b>sexo</b> se completa solo según el nombre de pila; se puede corregir.'),
        S('La extensión de HSI (0.8.0) suma <b>Cargar todos en HSI</b> desde Pacientes de hoy, con barra de avance y pausa.'),
        S('Los médicos reciben un <b>enlace de invitación</b> de un solo uso con el mensaje listo para copiar, y pueden dar turnos a sus pacientes.'),
        S('Si una agenda se cierra, los turnos se pasan a otro día <b>todos juntos</b>, con una sola confirmación.',
          to=("admin", "admisionista"), key="reprogramar-en-grupo", link="/admin/solicitudes"),
    ]),
    ("24 de noviembre de 2026", [
        'En las listas, un <b>anexo</b> se muestra bajo el nombre del hospital al que pertenece, en una segunda línea.',
        'Los servicios <b>sin turno</b> dicen «por llegada» una sola vez, junto al título del grupo, y cada fila muestra a qué hora abre y a qué hora cierra hoy, con un enlace a todos los horarios.',
        'La especialidad de cada médico lleva al <b>servicio</b> donde atiende, no a la especialidad en general.',
        R('Donde antes decía «Turno en admisión», ahora dice qué hacer: <b>pedí el turno en persona</b> en el centro.'),
        'En las listas, la columna <b>Especialidad</b> se oculta cuando todas las filas son de la misma especialidad; «Con orden» se dice una sola vez y <b>Filtros</b> muestra cuántos aplicaste.',
        'En <b>Mis turnos</b>, el menú y el título aparecen de entrada y las tarjetas se llenan en su lugar, sin una pantalla completa de «Cargando».',
        'Las <b>fotos de los médicos</b> ya no desaparecen de las listas cuando un médico se actualiza.',
        S('Cada turno de la <b>agenda del médico</b> muestra si ya está cargado en HSI, y la ficha de una carga que falló trae el nombre y el DNI completos.'),
        S('Se suma el botón <b>Ayuda</b> en el panel, con el chat de soporte.'),
    ]),
    ("23 de noviembre de 2026", [
        S('En <b>Centros</b> se sacaron el buscador y los filtros, y los dos íconos de cada centro van en la línea del título.'),
        S('En el <b>Registro de IA</b>, cada instrucción editable se nombra por su título.'),
        S('En la ficha del médico, la pestaña se llama <b>Entrevista previa</b>.'),
    ]),
    ("22 de noviembre de 2026", [
        S('<b>Entrevista previa</b> se llama igual en todo el panel; antes algunas pantallas decían «Captura de síntomas». La pantalla abre en la lista.'),
        S('En <b>Ajustes</b>, «Datos e idiomas» tiene un solo <b>Guardar</b> al final de la pantalla, no uno por sección, y el título dice Ajustes en todas las pestañas.'),
        S('En <b>Solicitudes</b>, la búsqueda ignora las tildes y el médico se busca escribiendo, sin un filtro aparte.'),
        S('Una <b>solicitud</b> abierta ya no propone «Sin turnos por ahora» junto a un horario libre, y dice el contacto una sola vez.'),
        S('Quien puede editar un <b>servicio</b> ya no es enviado a pedírselo al administrador.'),
        S('Los <b>horarios de un médico</b> se leen con la misma frase que el hospital usa para un servicio: «Lunes a viernes de 8 a 12 h».'),
        S('En <b>Reportes</b>, cada cifra se dice una sola vez, en el titular; el embudo de Gestión empieza en «Pidieron turno», como Recorrido.'),
        S('El <b>Registro de IA</b> impreso lleva el año, las fechas van en palabras y ya no muestra nombres de archivos.'),
        S('Las palabras de búsqueda del médico y del servicio se llaman igual: <b>Palabras clave</b>.'),
        S('En <b>Mis turnos</b>, en el teléfono, el primer ícono de contacto queda alineado con el borde del nombre.'),
        S('En <b>Pacientes</b>, «Agregar persona a cargo» va en la línea del nombre, junto a «Editar datos».'),
    ]),
    ("20 de noviembre de 2026", [
        'La página de cada <b>área</b> junta sus servicios por grupo: Medicina general una vez, con sus centros debajo y sus variantes como subtítulos; después la siguiente especialidad, y el resto en «Otros servicios».',
        'En la página de cada área, una sola <b>búsqueda</b> filtra todas las secciones.',
        'En la página de cada área, si un servicio no tiene turno, la <b>sugerencia</b> de otro lugar es el mismo servicio, no otro distinto.',
        S('En <b>Pacientes de hoy</b>, todo cambio de un turno del día (cancelar, turno nuevo, aprobar, mover, corregir datos, confirmar, la sincronización con HSI) aparece en los otros puestos sin recargar, y la ficha abierta se actualiza sola.'),
        S('En <b>Solicitudes</b> están todas las pendientes, aunque haya muchas resueltas, con «Ordenar» por más recientes o más antiguas; con lector de pantalla la cantidad de pendientes se dice primero, y Derivar se filtra por servicio, centro o médico.'),
        S('Los avisos de la cola del día ya no impiden borrar un <b>médico</b>, tampoco cuando su turno pasó a otro médico.'),
        S('Con <b>lector de pantalla</b>, los avisos del panel se escuchan desde el primero, también cuando se repiten, y una acción que falla devuelve el foco a su botón.'),
    ]),
    ("19 de noviembre de 2026", [
        'En las listas, un servicio sin turnos se lee en dos líneas («Sin turnos, se habilitan…» y «Hay turno con…»). El enlace abre la reserva <b>con ese médico</b>, titulada «Turno con…» y con su foto.',
        'En el teléfono, el enlace <b>«Hay turno con…»</b> o «Hay turno en…» va sin la fecha para no pasar de dos líneas, y al tocarlo no tapa la línea «Sin turnos, se habilitan…».',
        R('En el <b>mapa de centros</b>, el CAPS Móvil aparece en su parada actual, con la fecha; los nombres, los puntos y las direcciones llevan a la página del centro en este sitio, no a Google Maps.'),
        'En una computadora compartida, la <b>foto de tu cuenta</b> ya no pasa a la persona que entra después.',
        'Las páginas del sitio cargan <b>más rápido</b>, en especial las de cada centro y servicio.',
        'La <b>búsqueda</b> ya no dice «No encontramos nada» mientras carga: espera los resultados.',
        D('En <b>Mi cuenta</b>, con la sesión abierta, ya no aparece «Crear cuenta» por un momento.'),
        'En la <b>portada</b>, al tocar un ejemplo o escribir una búsqueda, los ejemplos y «Más buscadas» se van enseguida, sin esperar los resultados.',
        S('Al cargar o importar un <b>médico</b>, el nombre tiene que ser el de una persona: si ponen un cargo («Técnica/o»), el panel lo rechaza y dice cómo corregirlo junto al campo.'),
    ]),
    ("18 de noviembre de 2026", [
        'En las listas, el turno y <b>«Más horarios»</b> van en una sola fila, también en el teléfono y en el chat.',
        'En un servicio que pide orden, <b>«Más horarios»</b> te deja elegir primero el horario; la orden la subís después.',
        'En un <b>feriado</b>, el cartel de los servicios sin turno ya no dice «Abre hoy»: te muestra el próximo día que abre.',
        'Si dos <b>médicos</b> atienden en la misma franja, tu pedido queda con el médico que ya tiene abierto ese día, y no vuelve rechazado.',
        'Si el día que elegiste todavía no está habilitado, te decimos cuándo abre la <b>agenda</b> y te ofrecemos el próximo horario libre, sin mandarte a la admisión.',
        R('Si entrás con el <b>portal</b>, los límites de consultas seguidas (al reservar un horario, buscar, consultar tu cobertura, subir la orden o usar el chat) cuentan solo lo que hacés vos, no lo de todos los que entran por el portal.'),
        'En la computadora, las <b>listas</b> también quedan quietas al terminar de cargar en un día sin turnos para hoy.',
        'En el <b>chat</b>, las listas de horarios conservan su formato después de recargar la página.',
        S('En el panel, si un empleado corrige en el <b>portal</b> el CUIT con el que validó su cuenta, su acceso sigue a la persona correcta.'),
        'Si al pedir un turno una parte de la página no carga, se reintenta sola y, si no se logra, te ofrece <b>Recargar la página</b>; una página abierta de antes sigue funcionando.',
        S('En las tablas del panel, lo que se repite en todas las filas se dice <b>una sola vez</b> arriba, y el médico y el servicio van en una línea.'),
    ]),
    ("17 de noviembre de 2026", [
        'Las <b>listas</b> de médicos y servicios aparecen completas desde la primera carga y ya no se mueven cuando termina de cargar la página.',
        'En <b>japonés</b> y <b>chino</b>, la fecha corta muestra el mes, el día y el día de la semana.',
        'En el teléfono, el botón de la franja del sitio muestra la <b>fecha corta</b> y queda en una sola línea.',
        S('En <b>Crear turno</b>, si los horarios no cargan, el modal lo avisa y ofrece <b>Recargar</b>.'),
        S('En el panel, cuando algo no carga aparece una sola línea, «No se pudo cargar.», con <b>Recargar</b>.'),
        S('En las tablas del panel, una fecha corta queda en una línea y la tabla entra sin desplazamiento lateral.'),
        S('En los campos con lista del panel, <b>Escape</b> cierra la lista sin cerrar la ventana.'),
        'En la tarjeta de <b>horarios</b>, las horas de cada día se reparten a todo el ancho de la tarjeta, en columnas iguales.',
        S('En <b>Reportes</b>, el día en curso se dibuja punteado en lugar de caer a cero, y «De dónde llegan» cuenta cada origen una sola vez por visita.'),
    ]),
    ("16 de noviembre de 2026", [
        'Si ya enviaste el pedido de un turno y volvés a entrar desde <b>otro dispositivo</b>, ese horario figura tomado: no se crea un segundo pedido sobre el mismo turno.',
        'Un horario que estás por confirmar en otro dispositivo sigue apareciendo como <b>primer horario</b> en el botón del servicio, igual que en la grilla.',
        'En el <b>horario semanal</b> de los servicios y de cada médico, las horas se escriben con dos cifras: «09:00» y no «9:00».',
        'En la página de cada médico, la <b>agenda</b> de cada servicio lleva a pedir el turno con ese médico ya elegido.',
        'La nota de <b>PAMI</b> en la página de un servicio también reconoce la cobertura escrita «INSSJP» o «Jubilados y pensionados».',
        'Con el <b>chat</b> abierto queda un solo botón de chat a la vista.',
        R('En el sitio del Hospital de Pinamar, cada <b>servicio</b> está en su sección: Traumatología y kinesiología reúne sus cinco servicios y Ginecología y obstetricia incluye Obstetricia.'),
        R('La <b>búsqueda</b> del sitio del Hospital de Pinamar encuentra los servicios también por las palabras de todos los días: «lactancia», «dar la teta» o «médico clínico».'),
        S('En <b>Pacientes de hoy</b>, la lista aparece completa desde la primera carga, con la línea de HSI, y ya no salta cuando termina de cargar.'),
        S('En el panel, si una pantalla tarda más de ocho segundos, aparece «La carga tarda más de lo normal» con <b>Recargar</b>, y la pantalla sigue cargando en vez de quedar en error.'),
        'Un <b>horario que ya pasó</b> no se puede pedir. Cuando un pedido no sale, el aviso dice el motivo y, cuando conviene, el próximo horario libre («hoy, 17:00»).',
        R('En el sitio del Hospital de Pinamar, si un servicio da el turno en la <b>admisión</b> de un centro, lo dice —«Turno en admisión de…»— con el centro como enlace, en el listado, en el servicio y en la página del médico.'),
        'En <b>Cuándo atiende</b> se ven solo los días en que el médico atiende, y los fines de semana se leen «sábados» y «domingos».',
        'Dentro de los próximos seis días, el horario dice el <b>día de la semana</b> y el número, sin el mes: «Sacar el vie 20, 15:20». «Más horarios» es un botón con borde, y la página deja lugar al botón del chat.',
        'En los listados, la tarjeta de cada médico se lee en renglones y el botón lleno es el <b>horario</b>.',
        S('En <b>Crear turno</b>, el calendario llega a todos los días de la ventana, abre con una sola hora marcada, muestra las horas de cada médico bajo su nombre y en el celular el botón entra en una línea.'),
        S('En <b>Pacientes de hoy</b>, un día sin turnos ofrece «Ver horarios libres».'),
        S('En <b>Reportes</b>, los ejes siguen el período elegido y Recupero y Recorrido se leen en tablas.'),
        'Un servicio que se pide con <b>orden médica</b> ya no dice «No hay turnos disponibles».',
    ]),
    ("15 de noviembre de 2026", [
        R('La barra de arriba del sitio del Hospital de Pinamar dice su <b>nombre</b>, «Turnos de salud pública en Pinamar», el mismo que ves en la pestaña del navegador.'),
        'En las listas de médicos y en la página de cada centro, el primero es el que tiene el <b>turno más pronto</b>. Si una fila no tiene turnos, te propone el siguiente paso: el turno más cercano con otro médico de la especialidad, en otro centro, o contarnos tu caso.',
        'En <b>Mi cuenta</b>, si la carga tarda, ves un aviso y el formulario aparece apenas llega la respuesta, en vez de quedarse trabado.',
        S('El permiso de <b>asistente</b> ya no ve las entrevistas previas ni los casos en Chats: quedan para el administrador y para quienes ven a todos los pacientes.'),
        S('En el panel, los números se muestran con un <b>mismo formato</b>; en Médicos, la ocupación va en porcentaje y se ve quién está sin cuenta.'),
        'En <b>Mi cuenta</b>, los pedidos que esperan respuesta tienen su propia sección, el contador de «Mis turnos» cuenta solo los vigentes y, en el teléfono, una franja arriba lleva a cada sección.',
        'El <b>horario elegido</b> se mantiene hasta «Confirmá»; y si otra persona lo tomó antes, el aviso te dice qué hora era.',
    ]),
    ("14 de noviembre de 2026", [
        D('Si te registrás con un <b>DNI que ya tiene cuenta</b>, tu pedido queda como reclamo pendiente. La mesa de entradas lo confirma o lo rechaza desde <b>Pacientes</b>.'),
        D('Una cuenta <b>sin verificar</b> no ve datos clínicos: ni turnos, ni calendario, ni resultados del laboratorio, hasta que se confirme que es de su titular.'),
        S('En el panel, cambiar la <b>contraseña</b> o el <b>autenticador</b> pide la contraseña actual, y al cambiar el autenticador se cierran las otras sesiones abiertas.'),
    ]),
    ("13 de noviembre de 2026", [
        'El día se ofrece <b>completo</b>, hasta la última hora de la agenda, y no se recorta más a unos pocos horarios por día.',
        'Si buscás algo en la página de un <b>centro</b> y no hay resultados, te ofrecemos la misma búsqueda en todos los centros.',
        'La tarjeta de <b>Demanda espontánea</b> y su página abren con una sola descripción, nombran los lugares donde se atiende y se leen en una lista más clara.',
        S('En los reportes, las <b>obras sociales</b> se juntan aunque estén escritas con otras mayúsculas, espacios o acentos: «Medife» y «Medifé» cuentan como una sola.'),
    ]),
    ("11 de noviembre de 2026", [
        'Si el hospital da un turno <b>directamente en su sistema</b>, esa hora ya no aparece disponible acá: el sitio y el asistente no se la ofrecen a otro paciente.',
    ]),
    ("2 de noviembre de 2026", [
        S('En <b>Pacientes</b>, la columna «Turnos» cuenta los turnos otorgados y lleva a la ficha, que ahora lista cada turno con día, servicio, lugar y estado.'),
        S('Las cuentas <b>sin nombre</b> dicen «Sin nombre» y quedan al final; las que no pidieron ningún turno ya no llenan la lista de recientes.'),
    ]),
    ("30 de octubre de 2026", [
        R('Si entrás con el <b>portal</b>, tu cuenta nace con el nombre que figura en el portal, y en Pacientes ya no aparece un «—» en su lugar.'),
        'Al <b>soltar un horario</b> que estabas por confirmar, se cancela la renovación en curso y no se vuelve a reservar solo.',
        S('En el panel, una <b>respuesta lenta</b> se muestra como «Cargando…» y no como una alerta de error; y si la sesión venció, el panel lo avisa en vez de quedar mudo.'),
    ]),
    ("29 de octubre de 2026", [
        'En <b>Mi cuenta</b>, el link de la barra dice siempre «Mi cuenta», tengas o no un turno por delante; «Mis turnos» sigue dentro de la cuenta.',
        R('Las direcciones de los <b>centros</b> llevan a Google Maps en todas las pantallas y en los correos. El <b>CAPS Móvil</b> muestra hasta cuándo está en cada lugar y se actualiza solo al vencer.'),
        R('En tu cuenta, el botón <b>«Ver resultados del laboratorio»</b> te lleva al laboratorio con un enlace seguro que vence a los 5 minutos. La lectura de la IA y el nombre del estudio se muestran en el idioma de la página.'),
        S('En el panel, se pueden <b>importar médicos</b> desde un CSV o un Excel: cada fila crea un médico con su cuenta y su invitación.'),
        'Un <b>médico</b> puede tener una segunda especialidad, que se ve en su página y en los filtros.',
        S('En la cola del panel, una fila cancelada dice <b>quién canceló</b>: «por el paciente», «por el centro» o «Cancelada».'),
        S('Al <b>derivar a otro centro</b>, la mesa de entradas ve los horarios del servicio nuevo y la tarjeta muestra el centro.'),
        R(S('En el panel, con el portal de salud.pinamar.gob.ar, <b>«Cerrar sesión»</b> sale por el portal. Y si la sesión del portal vence con la página abierta, volvés al ingreso del portal y regresás a la misma pantalla.')),
    ]),
    ("28 de octubre de 2026", [
        S('Cada <b>médico</b> puede tener su propia ventana de reserva en cada centro, que se impone a la del servicio y a la del sitio.'),
    ]),
    ("27 de octubre de 2026", [
        R('El sitio del Hospital de Pinamar estrena <b>nombre</b>, «Turnos de salud pública en Pinamar»: lo ves en la pestaña del navegador, en el chat, en los correos y en los términos y la privacidad.'),
    ]),
    ("24 de octubre de 2026", [
        'En <b>Confirmá</b>, el teléfono que escribís es el de ese turno: el de tu cuenta solo cambia si tildás «Guardar también en mi cuenta».',
        'Si elegís la <b>orden médica</b> mientras el asistente todavía está cargando, ya no se pierde: llega al asistente.',
        'Un médico que atiende un solo estudio (por ejemplo Ergometría) ya no figura en los otros servicios de su centro. Y cuando se cierra un servicio sin horario propio, también se cierran las agendas de sus <b>médicos</b>, así no se ofrecen fechas que ya estaban dadas.',
        'Un turno sacado por la web con confirmación automática guarda el <b>médico</b> del horario que elegiste.',
        S('En el panel, «Crear turno» deja elegir <b>quién atiende</b> cuando el servicio tiene varios médicos, y ya no permite cargar un turno fuera de la agenda del médico: fuera de su ventana solo puede darlo el propio médico.'),
        S('En «Crear turno», si no podés dar de alta al paciente, «Crear paciente» te explica <b>por qué</b> y qué hacer. Sin médico elegido, el botón te lleva a elegirlo.'),
        S('En «Solicitudes», debajo del servicio se lee <b>qué intentó sacar</b> el paciente: día y hora, centro y médico. Ya no aparece la fecha de recepción que se confundía con la del turno, y un médico deshabilitado conserva sus solicitudes.'),
        S('En «Pacientes de hoy», el filtro de centros ofrece <b>todos los centros</b> de la cuenta.'),
        S('En «Médicos», «Ver los turnos» lista solo los turnos por venir que cuenta el aviso, y el aviso se lee en rojo.'),
        S('En la consulta, el médico lee la <b>entrevista</b> sin marcas del asistente, y «Mis pacientes» muestra la hora del hospital en la última entrevista y el próximo turno.'),
        'Un <b>botón deshabilitado</b> se ve inactivo en todo el sitio y el panel, así se distingue de uno que se puede tocar.',
    ]),
    ("23 de octubre de 2026", [
        R('En el sitio del Hospital de Pinamar, los pacientes entran con su <b>cuenta del portal</b> de salud.pinamar.gob.ar: la cuenta se vincula o se crea sola con el DNI del portal.'),
        'Si <b>cancelás</b> un turno desde tu cuenta, el horario queda libre enseguida para otras personas, en vez de quedar oculto hasta su hora.',
        'Cuando no podemos abrir tu cuenta o un día todavía no está habilitado, el aviso te indica un <b>lugar concreto</b> adonde ir, en vez de «tu centro de salud».',
        'En tu cuenta queda registrado <b>quién abrió tus datos de salud</b>. En el panel, cada médico ve solo a sus pacientes, y la jefatura o la auditoría pueden ver a todos con un permiso especial.',
        S('El <b>resumen con IA</b> de un paciente solo lo pueden pedir los médicos de ese paciente, y un rol creado en el panel con «atención médica» queda acotado a su médico.'),
        S('En el panel, «Crear turno» y «Solicitudes» ofrecen solo a los <b>médicos</b> que atienden ese servicio, nunca a uno de otra especialidad. Los médicos y servicios deshabilitados ya no aparecen.'),
        S('En el panel, «Crear turno» y «Aprobar» llegan a <b>tres meses</b> de la agenda del médico, y el filtro de médicos de «Solicitudes» muestra el nombre de cada uno.'),
        S('En la <b>consulta</b> de la entrevista previa queda una sola vigente: al reabrirla se ve lo emitido, y el enlace de una receta reemplazada muestra el aviso y lleva al documento nuevo.'),
        S('En el panel, al <b>archivar un paciente</b> que tiene turnos por venir, se muestran esos turnos y se cancelan con tu confirmación, en vez de quedar sueltos.'),
        S('En el panel, no se puede <b>deshabilitar un médico</b> que tiene turnos por venir: «Ver los turnos» abre las solicitudes de ese médico para reasignarlas o cancelarlas, y recién después se deshabilita.'),
        S('En la ficha del <b>médico</b>, el teléfono del turno es el de la solicitud, y si la cuenta tiene otro se ve aparte, con la aclaración de a quién pertenece cada uno.'),
        S('El rol de <b>gestor de agendas</b> ve en cada ficha de médico solo lo que su permiso le deja abrir, sin pantallas que terminen en «No tenés permiso».'),
    ]),
    ("22 de octubre de 2026", [
        X('La barra del sitio del Hospital de Pinamar ahora dice <b>«Portal de turnos de salud en Pinamar»</b>, y la portada tiene un título y una bajada nuevos, a pedido de la oficina de prensa.'),
        R('Todas las páginas llevan al pie el aviso del <b>Decreto 1116/26</b> y el número de <b>Urgencias: 107</b>.'),
        'Los servicios que se atienden sin turno, por orden de llegada, están juntos en una página de <b>«Demanda espontánea»</b>, con una tabla por centro.',
        R('En la lista de especialidades, <b>Vacunas</b> aparece primero y <b>«Otras especialidades»</b> queda al final.'),
        'La portada tiene una tarjeta de <b>Telemedicina</b> con el botón «Consultá por telemedicina», y se sacó el título «Buen vecino».',
        '<b>Zoonosis</b> tiene una sola página, y los centros pueden mostrar su <b>WhatsApp</b>. Cuando te trabás en un paso, la ayuda te lleva a la línea de WhatsApp del hospital.',
        'En la ficha de cada centro, el <b>Vacunatorio</b> te lleva directo a la página de su servicio.',
    ]),
    ("18 de octubre de 2026", [
        'Cuando un servicio no tiene turnos, quedan dos opciones: cuándo vuelve a haber turnos y <b>«Contanos tu caso»</b>. Si no podés esperar, escribí tu caso y el hospital te contacta.',
        'En el buscador, <b>«urgencias»</b> y <b>«emergencia»</b> te llevan a la guardia, y <b>«hospital»</b> te muestra el hospital con su dirección. El demo también tiene la guardia del hospital.',
        S('En el panel, <b>«Mis pacientes»</b> busca por DNI o por nombre, y la frase del horario de cada servicio se entiende mejor.'),
    ]),
    ("17 de octubre de 2026", [
        X('Cuando un servicio no tiene turnos, ahora dice <b>«Ahora no hay turnos»</b> y te ofrece tres opciones: cuándo vuelve a haber turnos, el teléfono del centro si no podés esperar y «Contanos tu caso», que la mesa de entradas lee en la cola.'),
        'En el teléfono, el menú de <b>Mi cuenta</b> marca la pestaña en la que estás y siempre ofrece «Mis turnos» cuando tenés solicitudes.',
        S('La foto de un <b>centro</b> que se sube desde el panel ahora se ve en la portada, en la lista de centros y en la ficha del centro.'),
        R('Sumamos la especialidad <b>Clínica médica</b>, pedida por el hospital para marcar a sus profesionales como especialistas.'),
        R('En el sitio del hospital, la barra de arriba muestra el <b>logotipo</b> del hospital, y el pie de página quedó más compacto, con las especialidades en una sola frase.'),
    ]),
    ("16 de octubre de 2026", [
        R('El sitio del Hospital de Pinamar estrena su <b>identidad visual</b>: letra Fira Sans en todas las páginas y barra de navegación verde con el texto y el logo en blanco, a pedido de la oficina de prensa del hospital.'),
        'En la búsqueda, aparece siempre una fila <b>«Subí tu orden»</b> que te lleva directo a cargar la orden médica.',
        'Al <b>subir la orden</b>, el aviso de que la lee una IA se muestra una sola vez, y la pista para pegar la imagen ya no menciona solo un atajo de teclado.',
    ]),
    ("15 de octubre de 2026", [
        S('En el panel, si una <b>preferencia</b> de Apariencia no se puede guardar, se reintenta una vez, vuelve al valor anterior y te avisa, en vez de perderse en silencio.'),
        S('En el panel, la ficha del <b>médico</b> que entra por primera vez ya no muestra límites de turnos que no se guardaban, y «Guardar y empezar» no da por guardado un formulario incompleto. Si el email de invitación no sale, la contraseña generada se muestra una sola vez para pasarla en mano.'),
        'Cuando un servicio ya no tiene <b>turnos libres</b>, el asistente te lo dice en el paso de preferencia y te cuenta cuál es el paso siguiente, en vez de prometerte un turno que no existe.',
    ]),
    ("14 de octubre de 2026", [
        'Si entrás desde la fila de un <b>médico</b> con cierre o sin turnos libres, ya no te ofrecemos los horarios de otros médicos del servicio: el asistente te pide la franja y el centro te confirma la fecha, como dice el listado.',
        'Antes de cada charla con el <b>asistente de IA</b> te avisamos que es una IA, y el chat pide confirmación de una persona antes de avanzar. En la entrevista previa, los datos personales se filtran antes de llegar a la IA.',
        S('En el panel, el médico que entra por primera vez <b>revisa sus datos</b>, su foto y su agenda en una guía corta, y tiene una pantalla «Mis agendas». «Solicitudes» salió de su menú.'),
        S('El panel sumó <b>copias de seguridad cifradas</b>: un único archivo con todo, enviado a un almacenamiento externo, con verificación y restauración de prueba desde Sistema.'),
        S('En el panel, el <b>historial clínico de HSI</b> se puede consultar en solo lectura, a pedido, por el administrador y por el médico asignado. No se guarda ni se pasa por la IA.'),
        S('En el panel, guardar un <b>médico</b> cuyo horario lo define el servicio ya no da error, y el editor de un <b>centro</b> muestra la foto guardada y permite quitarla.'),
        S('En las <b>agendas</b>, guardar un servicio ya no ofrece reiniciar a los médicos si su horario no cambió, y el reinicio solo toca a los médicos de ese servicio y de su centro.'),
    ]),
    ("13 de octubre de 2026", [
        S('En el panel, el horario de un servicio tiene ahora <b>un solo dueño</b>: o el servicio, o sus médicos. Al cambiarlo te pedimos confirmación, así no quedan dos horarios que se pisan.'),
        S('Ahora se puede definir con cuántos <b>días de anticipación</b> se saca un turno, por médico, por servicio o por centro. Y en Pacientes de hoy, el calendario marca los días que tienen turnos.'),
        S('Los <b>médicos</b> pueden entrar al panel con una invitación por enlace personal o con usuario y contraseña. Reciben un email al crearles la cuenta, pueden recuperar la contraseña y entrar con su email.'),
        'La <b>verificación</b> «no soy un robot» ya no aparece de entrada en los formularios: solo se pide cuando hace falta.',
        S('En el panel, al <b>guardar</b> un formulario, ningún error pasa en silencio: si la sesión venció o algo no se pudo guardar, te lo avisa.'),
    ]),
    ("9 de octubre de 2026", [
        S('En el panel, al dar de alta un <b>paciente nuevo</b> ahora se piden la fecha de nacimiento y el sexo, que son los datos que HSI necesita. También se lo puede dar de alta desde «Crear turno», sin salir de la pantalla.'),
        S('El <b>lector de DNI</b> de la mesa completa de una vez el número, el apellido, el nombre, la fecha de nacimiento y el sexo, en «Crear turno» y en la ficha de paciente nueva. Antes, con algunos lectores, el dato llegaba cortado.'),
        'En la página de cada <b>médico</b>, el servicio que tiene marcado en su horario es el que manda: ya no aparece «Con orden» ni se saca el turno en otro servicio del mismo grupo.',
    ]),
    ("8 de octubre de 2026", [
        'En la portada, debajo de todo, hay ahora un bloque con enlaces a <b>Médicos</b>, <b>Centros</b> y cada especialidad. En el teléfono se muestran las primeras y el resto se despliega.',
        'La ficha de cada <b>médico</b> enlaza a la página del servicio donde atiende.',
        S('En el panel, el <b>DNI</b> es ahora una columna de Pacientes de hoy: con un clic se copia sin puntos para pegarlo en HSI, y el buscador también encuentra por DNI.'),
    ]),
    ("7 de octubre de 2026", [
        R('Sumamos páginas con información útil, siempre con sus fuentes: <b>vacunación</b> (calendario nacional y bonaerense), vacuna antigripal, chip anticonceptivo, salud reproductiva, certificado único de discapacidad y pensión por discapacidad.'),
        'Cada guía de <b>preparación</b> para un estudio (ayuno, qué llevar, qué avisar) tiene ahora su propia página, con los centros donde hacerlo.',
    ]),
    ("6 de octubre de 2026", [
        'En la página de cada médico, «<b>Cuándo atiende</b>» ahora muestra la semana entera por centro: los días con el mismo horario van juntos, los que no atiende se ven en gris y te marcamos qué día es hoy.',
    ]),
    ("3 de octubre de 2026", [
        X('El menú de arriba quedó más corto: los <b>talleres</b> ahora están junto a los centros (pestañas «Centros» y «Talleres»), el chat es un solo botón «Chat» y el selector de idioma ya no lleva caja.'),
    ]),
    ("2 de octubre de 2026", [
        'Arreglamos un caso en el que el botón de <b>chat</b> no se veía en algunas pantallas porque quedaba escondido dentro del menú: ahora el botón flotante vuelve a estar a mano.',
    ]),
    ("24 de septiembre de 2026", [
        'Arreglamos un caso en el que dos personas podían quedarse con el mismo <b>horario</b> web al confirmar a la vez: ahora se lo queda una sola y la otra vuelve a quedar pendiente.',
        S('En el panel, cuando corregís el <b>DNI</b> de un paciente, su historia clínica y su cuenta lo acompañan al DNI nuevo en vez de quedar con el viejo.'),
    ]),
    ("15 de septiembre de 2026", [
        S('En el panel, cuando un centro tiene un solo <b>médico</b>, la Cola de hoy ya no te hace elegirlo de una lista: vas directo a su agenda del día.'),
    ]),
    ("13 de septiembre de 2026", [
        X('Ajustamos el tamaño de <b>letra</b> en todo el sitio y en el panel: ya no queda texto chiquito difícil de leer, ni en las tarjetas, los formularios o los menús.'),
    ]),
    ("12 de septiembre de 2026", [
        S('En el panel, el <b>calendario</b> de la agenda ahora se lee bien en el celular: encabezados más claros y la grilla se acomoda sola sin pisarse.'),
        S('Los <b>botones</b> y casillas del panel ahora son más grandes y fáciles de tocar en el celular, y las pestañas se pueden deslizar cuando no entran todas juntas.'),
        S('Si tu sesión del panel venció, ahora te lleva directo a la pantalla de <b>login</b> en vez de mostrarte un error.'),
    ]),
    ("11 de septiembre de 2026", [
        'El <b>chat</b> ahora conversa completo en el idioma que elijas: si le escribís en portugués, italiano, francés, alemán, ruso, ucraniano, japonés o chino lo reconoce desde el primer mensaje, y te nombra especialidades, centros y secciones del sitio en ese mismo idioma.',
        'En ruso y ucraniano, el chat ya no te decía mal la <b>fecha</b> de un turno; ahora sale correcta.',
        'Empezar una charla nueva con «<b>Nuevo chat</b>» ahora abre una conversación de verdad, sin traerte de vuelta la charla anterior.',
        'Sumamos una pestaña para que subas tus propios <b>resultados de laboratorio</b>; el médico los ve marcados como no verificados hasta que los confirma.',
        'Al elegir para quién es el turno, ahora te preguntamos primero si es para vos o para otra persona (como un hijo o hija) antes de mostrarte el formulario; en pediatría vamos directo al formulario del chico o chica.',
        'Los mensajes de <b>error</b> del sitio ahora se muestran en tu idioma y con mejor letra.',
    ]),
    ("6 de septiembre de 2026", [
        'Arreglamos un caso en el que algunas <b>fotos</b> de médicos y centros se descargaban en vez de mostrarse en la pantalla.',
        'Arreglamos un caso en el que escribir en el buscador de la <b>portada</b> apenas se abría la página podía borrar lo que estabas tipeando.',
        S('En el panel, los <b>menús desplegables</b> ahora entran bien en el teléfono y se leen completos.'),
    ]),
    ("5 de septiembre de 2026", [
        'Arreglamos un caso en el que la agenda de algunos <b>médicos</b> podía mostrar un horario que ya no estaba disponible en vez del próximo turno real.',
        'En la búsqueda de <b>especialidades</b> y centros, un nombre largo ya no tapa el botón de «Sacar turno» en pantallas grandes.',
    ]),
    ("27 de agosto de 2026", [
        P('La <b>búsqueda</b> de la portada ahora también encuentra páginas de información — telemedicina, control de zoonosis, cómo donar sangre — además de los turnos de siempre.'),
        'Cuando hay un <b>aviso</b> vigente sobre un servicio (por ejemplo, que falta una vacuna puntual), ahora lo vas a ver arriba de la página de ese servicio, con qué falta y qué podés hacer.',
        R('En cualquier parte del sitio donde aparece el <b>107</b> (emergencias), el número ahora es un link: tocalo y tu celular llama directo.'),
        S(P('En el panel, <b>Pacientes</b> muestra primero a quienes tuvieron contacto reciente en vez de todo el padrón entero, y el botón de «Crear turno» y el panorama del día ya están también en Pacientes de hoy.')),
        S(P('Un profesional con rol médico ya puede subir o cambiar su propia <b>foto</b> de perfil desde el panel, sin depender de que otra persona lo haga.')),
        S('Arreglamos la pantalla para activar la verificación en dos pasos (<b>2FA</b>) para que entre bien en la pantalla del celular.'),
    ]),
    ("18 de agosto de 2026", [
        'Al elegir para quién es el turno, ahora aparece el nombre de quien tiene la <b>cuenta</b> abierta (en vez de solo «Yo»), y podés cambiar a otra cuenta ahí mismo si estás usando una computadora o un teléfono compartido, sin perder el horario que ya habías elegido.',
        'En el celular, el <b>chat</b> ya no queda tapado por el teclado: la ventana se acomoda sola para que siempre veas lo que estás escribiendo.',
        'Las listas que te manda el asistente por <b>WhatsApp</b> (por ejemplo, varias especialidades disponibles) ahora se ven prolijas, una debajo de la otra, en vez de amontonadas en el mismo renglón.',
    ]),
    ("9 de agosto de 2026", [
        'En la página de cada <b>médico</b>, el horario de atención agrupa los turnos por centro y consultorio, en vez de repetir esos datos en cada franja.',
        'En la página de un <b>servicio</b>, si la especialidad y el servicio se llaman igual, el camino de arriba ya no repite el mismo nombre dos veces.',
    ]),
    ("8 de agosto de 2026", [
        'El <b>chat</b> te muestra el saludo apenas lo abrís, sin esperar a que cargue tu historial de conversaciones anteriores.',
        'Las tarjetas de «Más buscadas» en la <b>portada</b> ahora suman una flechita que deja claro que llevan a otra pantalla.',
    ]),
    ("7 de agosto de 2026", [
        'El <b>chat</b> ya no puede mostrarte un horario inventado: si te ofrece un turno, es porque lo encontró de verdad en la agenda.',
        'Sumamos un botón de <b>chat</b> flotante, fijo en la pantalla, para abrirlo desde cualquier página sin ir al menú.',
        'El paso a <b>WhatsApp</b> desde el chat ahora vive junto a adjuntar una foto y dictar por voz, en la misma barra donde escribís.',
        R('Los <b>enlaces</b> de todo el sitio ahora se distinguen solo por color, sin subrayado, y el que ya visitaste se ve distinto al que todavía no.'),
    ]),
    ("6 de agosto de 2026", [
        S('Las <b>tablas</b> del panel de gestión (Pacientes, Mis turnos, Usuarios, Médicos, Reportes, HSI, Entrevista previa) comparten ahora la misma vista compacta y prolija de Solicitudes, sin desbordar en el celular.'),
        'En la <b>entrevista previa</b>, cuando una pregunta ya se contesta tocando un botón, el texto no repite las opciones de nuevo.',
        'El <b>chat</b> dejó de repetirse: los horarios que te ofrece aparecen una sola vez, cada uno con el centro donde es y listo para tocar.',
        'Los horarios que te muestra el chat ahora se agrupan por día y dicen arriba de todo a qué <b>especialidad</b> pertenecen, para que no haya dudas de si son de traumatología general o de otro servicio.',
        'Cuando el chat te nombra una <b>especialidad</b>, un servicio o un centro, ese nombre ahora te lleva a su página.',
        'Tu pestaña de <b>laboratorio</b> ahora te cuenta cada informe: qué estudio fue, la fecha en palabras y una lectura en una línea, escrita con cuidado — los números solos no explican nada.',
        'Nueva vista de <b>evolución</b>: tus valores a lo largo del tiempo en gráficos con su banda de referencia, empezando por los que conviene mirar.',
        'Algunos resultados delicados no se muestran en la web: vas a ver «Tu <b>médico</b> tiene tus resultados» y un acceso directo para sacar turno y verlos con él.',
        'Arreglamos un caso en el que el chat mencionaba horarios reales pero no los dejaba elegir con un toque: ahora siempre aparecen como <b>turnos</b> para reservar.',
        'Si le contás al chat un cuadro agudo del mismo día —tos, fiebre, un dolor fuerte, un golpe— ahora te dice primero que corresponde ir a la <b>guardia</b> o a demanda espontánea, antes de ofrecerte un turno programado.',
    ]),
    ("5 de agosto de 2026", [
        'Ahora podés leer todo el sitio en <b>inglés</b>: el buscador, la reserva de turnos, los mails y los WhatsApp te hablan en el idioma que elegiste.',
        S('El <b>panel de gestión</b> también quedó completo en inglés, pantalla por pantalla, para quien del personal lo prefiera.'),
        'La <b>portada</b> carga mucho más rápido: las fotos de los médicos pasaron a ser una sola imagen, y mientras cargan aparece un esqueleto en vez de dejar un hueco vacío.',
        X('Arriba de la portada quedan seis <b>especialidades</b> destacadas con foto, y el listado de abajo ya no repite las mismas.'),
        P('La barra de <b>navegación</b> queda fija arriba al hacer scroll, así el chat está a mano desde cualquier punto de la página.'),
        'Rediseñamos tu pestaña de <b>laboratorio</b>: los resultados se agrupan por informe, y arreglamos un error que dejaba un «Cargando…» flotando en la pantalla.',
        'En «Mis <b>solicitudes</b>» arreglamos un error que borraba el cartel de «¿Cancelar el turno?» a mitad de clic.',
        'El sitio estrenó una nueva paleta de <b>colores</b>, más prolija en toda la pantalla; de paso corregimos que el logo no apareciera en la barra de arriba.',
        S('Activar la verificación en dos pasos (<b>2FA</b>) es más simple: los avisos te llevan directo al botón, y la pantalla muestra primero el código QR para escanear con la cámara.'),
        S('En el panel, la <b>cola</b> de Solicitudes pasó de una pila de tarjetas a una lista más densa con el detalle al costado, para revisar más pedidos de un vistazo.'),
        S('La fila de cada paciente en la consola del médico ahora muestra lo que todavía no sabe —cada cuánto viene, el color de <b>triage</b>, la entrevista previa— en vez de repetir el mismo consultorio en cada renglón.'),
        S(P('Como pidió la contraparte técnica, el médico ya puede dar un <b>hueco</b> libre de su propia agenda con un clic sobre la fila, para ofrecerlo a quien llegó sin turno.')),
        S('La pantalla de <b>Pacientes</b> del panel ahora entra bien en el teléfono, y el filtro por estado dejó de mostrarse cortado.'),
        R('Actualizamos las fotos de DIABET-PIN y del Consultorio Móvil en el directorio de <b>centros</b>.'),
    ]),
    ("4 de agosto de 2026", [
        'Mientras el asistente busca turnos, el chat te va contando qué está <b>haciendo</b> — leyendo tu consulta, buscando en la agenda, revisando disponibilidad — en vez de quedarse en silencio.',
        'Si la conexión se corta mientras el asistente contesta, el chat <b>reintenta</b> solo y te trae la respuesta igual.',
        'Los <b>ejemplos</b> que sugiere el buscador ahora salen de lo que el hospital ofrece de verdad: cada uno encuentra algo, ninguno te deja en una página vacía.',
        S(P('Unificamos el diseño del <b>panel</b> de gestión: el menú, el encabezado y los botones son los mismos en las cerca de veinte pantallas, para que no se sienta armado por partes.')),
        S(P('La pantalla para cargar los <b>horarios</b> del médico es más compacta y clara: cada horario ahora es una sola fila, en vez de una tarjeta larga por cada uno.')),
        'Si tu <b>búsqueda</b> en la portada no encuentra nada, ahora te sugerimos el término más parecido del catálogo — como cuando te corrigen un error de tipeo.',
        'Arreglamos un problema que hacía que el sitio se viera con la <b>tipografía</b> del sistema en vez de la nuestra desde hacía unos días.',
    ]),
    ("3 de agosto de 2026", [
        'La <b>política de privacidad</b> ahora cuenta con todas las letras qué pasa con tus datos cuando interviene la inteligencia artificial: en qué servidores se procesa, qué sale y qué no.',
        'Cuando usás el chat o cuando el médico arma el resumen de tu historia, tu <b>nombre</b>, tu documento, tu teléfono y tu domicilio se reemplazan antes de salir: el servicio que responde ve el contenido, no quién sos.',
        'La <b>foto de la orden</b> sí se manda tal cual, porque leerla entera es justo lo que hay que hacer para poder darte el turno. También está explicado en la política.',
        'Los <b>términos y condiciones</b> se rehicieron y suman una sección sobre inteligencia artificial: nunca diagnostica ni decide, y lo que devuelve siempre lo revisa una persona.',
        'Sumamos una pestaña de <b>resultados de laboratorio</b> a tu cuenta, con tus valores clasificados igual que en el resumen que arma el médico antes de tu consulta.',
        'Ahora es una sola <b>conversación</b> con el asistente, la sigas por la web o por WhatsApp: lo que ya contaste en un canal aparece en el otro, sin repetirlo.',
        'Si la charla con el asistente se estira, ahora guarda <b>memoria</b> de lo primero que contaste en vez de olvidarlo.',
        'Los mails de turno aprobado y de recordatorio ahora tienen un link para sumarlo directo a tu <b>calendario</b>.',
        'La pantalla de después de reservar tu turno ahora dice «Confirmado: te esperamos» en vez de sonar a un reto, y suma un botón para <b>contarle</b> al médico cómo te sentís.',
        'El link del mail para contarle al médico cómo te sentís ahora te lleva directo al chat, sin pedirte <b>iniciar sesión</b>.',
        D('Si entrás sin cuenta a «Mis turnos» o a tu perfil, ahora vas directo a <b>identificarte</b> con tu documento, sin una pantalla extra en el medio.'),
    ]),
    ("2 de agosto de 2026", [
        'El recordatorio del día anterior ahora te pregunta si vas a poder venir, y <b>confirmás</b> con un solo toque desde el mail, sin entrar a tu cuenta.',
        'Si contestás que no vas a poder venir, damos de baja el turno en el momento y queda <b>disponible</b> para otra persona. Si después cambiás de idea, el mismo link te deja avisarnos.',
        'Podés seguir la charla por <b>WhatsApp</b> cuando quieras: el chat tiene el paso a WhatsApp arriba, desde que lo abrís, y se lleva lo que ya venías contando.',
        'Las respuestas del asistente se leen más cómodas: los <b>horarios</b> y los centros ya no van apretados adentro de un recuadro gris.',
        'Si ya estás con tu cuenta abierta en la web, un código de WhatsApp no te vuelve a pedir tu <b>identidad</b>: también te habilita a reservar desde ese teléfono.',
        'El asistente del chat ahora te contesta de a poco, como si estuviera <b>escribiendo</b>, en vez de mostrar la respuesta entera de golpe.',
        'Antes de tu consulta, el resumen que arma el médico ahora también muestra tarjetas con tus últimos valores clínicos (por ejemplo presión o glucemia) y si están dentro de lo <b>esperado</b>.',
        'Desde «Mis turnos», contar o actualizar tus <b>síntomas</b> para el médico se abre ahora en un panel al costado, sin salir de la página.',
        D(R('En Pinamar, para autorizarte ahora te identificás con tu documento a través de <b>RENAPER</b> (el sistema nacional), en vez de subir una foto del DNI.')),
    ]),
    ("1 de agosto de 2026", [
        'Los <b>nombres</b> de los profesionales ya no se muestran en mayúsculas: se escriben como se escribe un nombre.',
        'Ahora podés agregar un turno al <b>calendario</b> aunque el hospital todavía no lo haya confirmado, para bloquear el horario que pediste.',
        'En kinesiología podés tener hasta <b>diez turnos</b> a la vez, porque el tratamiento son varias sesiones. En el resto de los servicios sigue siendo uno por vez.',
        'Si ya hiciste la entrevista previa y querés <b>agregar algo</b>, ahora también podés hacerlo desde «Mis turnos», no solo desde el detalle de la solicitud.',
        'En la entrevista previa ya podés <b>adjuntar una foto</b> (por ejemplo, de una zona de la piel o de un estudio) y dictar tu respuesta por voz, además de escribirla.',
        'Cuando el asistente te hace una pregunta de sí o no (en la entrevista previa o en el chat del sitio), ahora podés tocar la <b>respuesta</b> en vez de escribirla.',
        X('El <b>menú</b> tiene las dos acciones juntas: «Subí tu orden» y «Chateá con IA», que abre el asistente sin salir de la página. En el celular las dos viven adentro del menú.'),
        'La entrevista previa deja en claro que no reemplaza la <b>consulta</b> ni da consejos médicos: lo que contás lo lee el médico durante la consulta.',
        'La entrevista previa ahora es un <b>chat</b> de verdad: burbujas, el médico virtual «escribiendo…», y la conversación queda a la vista cuando termina.',
        'La entrevista previa ahora ocupa toda la <b>pantalla</b>: nada de menú ni de pie de página compitiendo con la charla, solo vos y el chat.',
        'Al escanear el QR de la puerta ya no hace falta escribir nombre y apellido: entrás con tu <b>cuenta</b>, o solo con tu DNI.',
        'Si contás algo urgente mientras esperás en el consultorio, el chat te indica avisar al <b>personal</b> o golpear la puerta — ya no te manda a la guardia estando adentro del hospital.',
        'Los <b>mails</b> que te enviamos ahora se leen mejor: párrafos claros y un botón para la acción principal.',
        'Te ofrecemos la <b>entrevista previa</b> también en el mail de confirmación, en «Mis turnos» y con un recordatorio el día anterior al turno si todavía no la hiciste.',
        'Si algo cambió después de hacer la entrevista previa, podés <b>contarlo de nuevo</b>: desde el detalle de tu solicitud, «Contanos si algo cambió» reabre el chat sin perder lo que ya habías dicho.',
        'Al confirmar tu turno con orden médica, ahora ves la <b>foto de tu orden</b> antes de mandarla, para revisar que sea la correcta.',
        'Antes de tu consulta, el médico ahora arma un <b>resumen</b> automático con lo que ya sabemos de vos (motivo, medicación a confirmar, antecedentes), para no repetir todo de nuevo en el consultorio.',
        S('Si la entrevista previa detecta algo urgente, el personal ahora recibe una <b>alerta</b> destacada para atenderlo más rápido.'),
        'Al revisar tu orden médica, el asistente ahora también controla que tenga <b>fecha</b> y la firma o matrícula del médico; si falta algo, una persona del hospital la revisa antes de aprobarla.',
        'Desde «Mis turnos» ahora podés cancelar un turno o anotarte para que te avisemos si se libera uno antes, directamente desde la <b>tarjeta</b>, sin entrar a otra pantalla.',
        'La entrevista previa ahora te contesta en el mismo <b>idioma</b> en el que le escribís, no siempre en español.',
        'Si ya contaste tu medicación, alergias o antecedentes en una entrevista previa anterior, ahora no te los vuelve a preguntar de cero: te los <b>confirma</b>.',
        'Cuando el chat te sugiere un turno disponible, ahora es un <b>enlace</b> que te lleva directo a reservarlo.',
    ]),
    ("31 de julio de 2026", [
        'Sumamos la <b>entrevista previa</b>: después de reservar tu turno, un chat con inteligencia artificial te hace algunas preguntas sobre tu consulta, para que el médico llegue con más información.',
        S('En «Pacientes de hoy», el personal ve un color de <b>triage</b> y un resumen cuando el paciente ya completó la entrevista previa, con un botón para iniciar la consulta.'),
        S('Nueva consola de <b>consulta</b> para el médico: arma diagnósticos, estudios y medicación, y genera la receta y la orden ya listas para imprimir.'),
        'Quien llega sin haber hecho la entrevista puede completarla escaneando el <b>QR</b> de la puerta del consultorio.',
        S('Quien administra el panel ahora puede editar las <b>preguntas</b> de la entrevista previa y las instrucciones que arma la inteligencia artificial para la receta y la orden.'),
        'Si subís una orden médica emitida en otra provincia o país, te avisamos y te ofrecemos un turno con Medicina general para conseguir una <b>orden</b> válida en este centro.',
        'Los mails y los mensajes de WhatsApp que te enviamos ahora muestran siempre el <b>nombre</b> correcto de este sistema.',
        S('Corregimos un color que hacía parecer un error a algo positivo (por ejemplo, que solés venir a tus turnos); ahora se ve en <b>verde</b>.'),
    ]),
    ("30 de julio de 2026", [
        'El <b>dictado por voz</b> del chat quedó fijo en español, para que no se transcriba mal ni se traduzca lo que decís.',
        'El ícono del <b>micrófono</b> ya no se esconde por las dudas: sigue disponible hasta que el navegador rechaza el permiso de verdad.',
    ]),
    ("29 de julio de 2026", [
        R('Sumamos las instrucciones de <b>preparación</b> a los 120 servicios del catálogo (antes solo estaban en los que piden orden): vacunación, consulta, odontología y salud mental ya no aparecen sin indicaciones.'),
        'Corregimos la zona horaria del sitio: un turno de mañana ya no aparecía por error marcado como de <b>hoy</b>.',
        'El ícono de <b>micrófono</b> del chat ya no aparece si el navegador no permite dictado por voz.',
    ]),
    ("28 de julio de 2026", [
        'Al pedir un turno con orden, el <b>asistente</b> ahora cuenta bien cuántos pasos faltan (ya no dice «paso 1 de 4» si en realidad quedan menos) y solo ofrece cambiar de centro cuando existe otro realmente equivalente.',
        'La pantalla de <b>Confirmá</b> ahora arranca mostrando el turno elegido (fecha, hora y consultorio, con «Cambiar» al lado de cada dato) y ya no hay un cronómetro corriendo: te guardamos el lugar en silencio y solo avisamos, en el botón, si falta menos de un minuto.',
        'Unificamos cómo se guarda y se muestra tu <b>teléfono</b> en todo el sitio; esto corrigió casos en los que el WhatsApp del recordatorio no llegaba a algunos celulares.',
        'El asistente de <b>chat</b> se mantiene enfocado en salud y turnos (no contesta temas ajenos) y sus respuestas incluyen enlaces directos a los servicios o centros que menciona.',
        'Si se corta la conexión justo después de reservar un turno por el chat, ya no se duplica: el asistente recupera la <b>solicitud</b> que ya se había creado.',
        'En la lista de horarios para elegir turno, cada <b>médico</b> ahora muestra su propia especialidad y su propio link «Otras fechas» (antes era uno solo, compartido).',
        S('Las <b>instrucciones</b> que sigue la inteligencia artificial para leer órdenes y responder por chat se pueden editar en español desde el panel de gestión, sin depender de una actualización técnica.'),
        S('El panel de gestión ahora recuerda qué secciones del <b>menú</b> tenías abiertas y en qué pantalla estabas la última vez que entraste.'),
        'Los filtros del sitio (por ejemplo Área) ya no recortan el texto de la opción elegida cuando es larga, ni en el celular ni en el panel de gestión.',
        S('Quienes no tienen la verificación en dos pasos (<b>2FA</b>) activada ya no ven el campo de código al entrar al panel de gestión.'),
        S('Corregimos la vista previa del <b>logo</b> en Configuración, que no mostraba el emblema real que se ve en el sitio.'),
        'El sitio carga bastante más rápido, sobre todo en el <b>celular</b>.',
        S(P('Sumamos un puntaje de <b>asistencia</b> por paciente para el personal de admisión: mide qué tan probable es que la persona venga a su turno, según su historial, sin castigar a quien saca muchos turnos legítimos.')),
        S(P('La lista de <b>Pacientes</b> del panel de gestión suma filtros (estado, asistencia, edad, cobertura) y cada paciente se puede contactar por WhatsApp con un clic.')),
    ]),
    ("27 de julio de 2026", [
        S(P('Quien administra el panel ahora puede pedirle a un usuario que <b>configure de nuevo</b> su verificación en dos pasos (2FA) en su próximo ingreso — para cuando alguien cambia o pierde el teléfono.')),
        'Al elegir horario, el asistente muestra todos los <b>días</b> con turnos de una y el calendario queda abajo, para saltar a otra fecha sin perder la lista.',
        S('El <b>menú</b> del panel de gestión se reagrupó en Atención, Organización y Sistema, con Pacientes y Reportes junto al trabajo del día.'),
        P('Si tu <b>orden</b> es rechazada, el aviso por mail y WhatsApp ahora te dice qué hacer: por ejemplo, te ofrece un turno con Medicina general para sacar una orden nueva, con el horario ya elegido en el link.'),
        'Mejoramos el <b>buscador</b> del sitio: encuentra estudios que antes no aparecían (papanicolaou, hemograma, TSH, entre otros) y avisa con claridad cuando un estudio pedido no se hace en el hospital.',
        'Revisamos que los horarios de un médico correspondan al <b>servicio</b> que estás pidiendo, para no ofrecerte por error el turno de otra especialidad.',
        S(P('El personal del hospital ahora ve, en el horario de cada médico, a qué <b>consultorio</b> y centro corresponde.')),
        S(P('En «Pacientes de hoy», los horarios <b>libres</b> del día se pueden mostrar (apagado de fábrica, con un check) para ofrecerlos a quien llegó sin turno.')),
        S(P('Se puede anotar un turno con solo un nombre o una nota, sin tener la <b>ficha</b> del paciente a mano.')),
        S(P('El DNI se puede <b>escanear</b> en la mesa de admisión, con el lector de código de barras o con una foto.')),
        S(P('Una cuenta del panel de gestión se puede limitar a uno o más <b>centros</b> de salud.')),
        P('Un servicio por orden de llegada puede abrir su turno a distancia el <b>mismo día</b>, para sacarlo antes y ser atendido esa misma jornada.'),
        S('Mejoramos la <b>accesibilidad</b> de «Pacientes de hoy» para el personal que usa lector de pantalla.'),
        'Al elegir el horario del turno, ahora se indica en qué <b>consultorio</b> vas a ser atendido.',
        S('Arreglamos que el panel de gestión mandara a la pantalla de <b>ingreso</b> a alguien que ya tenía la sesión iniciada.'),
        'Al pedir un turno con el horario ya elegido, el asistente llega directo a Confirmá, sin pantallas intermedias que <b>titilaban</b>.',
        S(P('Sumamos el ingreso con <b>passkeys</b> (huella, cara o PIN del dispositivo) al panel de gestión, sin contraseña ni código.')),
        S('Cada usuario del panel de gestión ya puede editar su propio <b>email</b> desde Cuenta.'),
        S(P('Rediseñamos «Pacientes de hoy»: ahora es una sola tabla del día, con el buscador primero (también busca por fecha).')),
        D(R('Si entrás con RENAPER durante el pedido de turno, ya no te vuelve a pedir la <b>orden</b> ni el horario que habías elegido.')),
        'Si el horario que habías elegido ya no está disponible, ahora te avisamos por qué en vez de mandarte de nuevo a elegir sin <b>explicación</b>.',
    ]),
    ("26 de julio de 2026", [
        P('Si tocás «Más horarios» desde la página de un <b>médico</b>, el asistente de turno te lo sigue mostrando primero a él, en vez de la lista completa.'),
        'En los servicios sin turno (por orden de llegada), la página ya no repite el mismo <b>horario</b> dos veces: queda una sola grilla semanal, más clara.',
        'Corregimos que un horario con solo la hora de <b>inicio</b> pareciera tener también una hora de cierre que en realidad no existía.',
        'El selector de turnos por <b>calendario</b> ahora muestra dos meses a la vez, con más lugar para elegir el horario.',
    ]),
    ("25 de julio de 2026", [
        S(P('El panel de gestión suma un perfil de acceso exclusivo para <b>reportes</b>: solo ve los informes y estadísticas, sin acceso a las solicitudes.')),
        S(P('Un servicio, médico o centro con turnos ya dados ya no se borra del catálogo: se <b>deshabilita</b> y deja de ofrecerse para turnos nuevos, sin perder el historial de los turnos que ya tiene.')),
        S(P('En «Pacientes de hoy», el personal ahora ve si el paciente <b>confirmó</b> su asistencia al recordatorio del día anterior.')),
        S(P('El color y el <b>logo</b> del sitio ahora se pueden cambiar desde el panel de gestión, sin depender de una actualización técnica.')),
        S(P('Sumamos una sección «<b>Cuenta</b>» al panel de gestión: cualquier usuario cambia su contraseña y activa la verificación en dos pasos (2FA) sin depender de otra persona, con aviso si todavía falta hacerlo.')),
        S('El <b>menú</b> del panel de gestión se reorganizó en grupos (Atención, Catálogo, Personas, Gestión) para encontrar cada sección más rápido, y sumó «Cerrar sesión» directo ahí.'),
        'Los <b>filtros</b> del buscador (Área, Para) ya no se amontonan: entran en una sola línea en cualquier tamaño de pantalla.',
        '«Subí tu orden» pasa a ser un <b>botón</b> bien visible en el menú, en vez de una tarjeta de texto.',
    ]),
    ("24 de julio de 2026", [
        'Rediseñamos la página «<b>Acerca de</b>» del sitio.',
        P('En las páginas de especialidad, cada médico ahora muestra su <b>especialidad</b> puntual (antes solo se veía en Médicos), y ajustamos cómo se acomodan estas listas en tablet y celular.'),
        S('Nueva sección «Hoja de ruta» en el panel de gestión, con el estado y los próximos pasos del <b>proyecto</b>.'),
        R(S(P('Sumamos cuatro <b>reportes</b> nuevos al panel de gestión: Recupero de costos, SUMAR+, Estadística mensual y Capacidad y temporada.'))),
        S(P('Nueva sección «<b>Pacientes de hoy</b>» en el panel de gestión: el personal ve los turnos del día agrupados por médico y marca «Atendió» o «No vino» con un clic, con buscador y filtro por servicio.')),
        S(P('En el editor de servicios, ahora se puede evitar que un consultorio aparezca en <b>búsquedas</b> que no le corresponden (por ejemplo, que no salga al buscar «PAP» si no lo atiende).')),
        P('Algunos turnos, los que no necesitan revisión del hospital, quedan <b>confirmados</b> al instante apenas elegís el horario, sin esperar aprobación.'),
        X(P('Los turnos ahora se pueden sacar con hasta un mes de <b>anticipación</b> como máximo.')),
        X(P('El recordatorio del día anterior también sale por <b>WhatsApp</b> y te pregunta si vas a poder venir: si contestás que no, el turno se libera solo y se le ofrece a quien esté esperando (falta habilitar el número oficial del municipio).')),
        S('En el panel de gestión, las <b>columnas</b> de cualquier tabla se ensanchan arrastrando el borde del encabezado, y cada persona se queda con el ancho que eligió.'),
        S(P('Sumamos un perfil de acceso para la mesa de <b>admisión</b>, que solo ve los turnos del día y marca presentes.')),
        R(P('Sacamos el Centro de <b>Hidroterapia</b> del catálogo, que ya no está en funcionamiento.')),
        S(P('El personal del hospital ahora puede sacar un <b>turno</b> directamente para un paciente (por DNI o nombre) desde el panel de gestión, incluido un sobreturno cuando hace falta, o desde el calendario del médico.')),
        S('En la ficha de cada paciente, se puede marcar cuál <b>cobertura</b> es la principal y editar los chicos a cargo, incluso si dependen de dos personas.'),
        S(P('El panel de gestión suma una sección de «<b>Pacientes</b>» (alta, edición y archivo), la agenda de cada médico puede indicar qué servicio atiende en cada franja, y ahora también se puede subir una foto para cada centro de salud.')),
    ]),
    ("23 de julio de 2026", [
        'Sumamos un <b>asistente</b> de chat en el sitio para buscar un servicio, ver horarios disponibles y subir tu orden sin salir de la conversación.',
        'Desde el chat podés seguir la conversación por <b>WhatsApp</b> con un link, sin tener que repetir lo que ya contaste.',
        'Al subir tu <b>orden</b> médica, ahora ves una animación mientras la leemos, y «Cómo prepararte» solo aparece cuando tenemos una indicación concreta para tu estudio.',
        'En Médicos sumamos la columna Centro, los <b>retratos</b> se ven más grandes y ya no se repite ninguno; los ejemplos de búsqueda ahora son propios de cada página.',
        S('La sección «Sistema» del panel de gestión también muestra el estado de conexión con <b>HSI</b>, cuántos turnos futuros ya están agendados ahí y los conflictos pendientes.'),
    ]),
    ("22 de julio de 2026", [
        S('Nueva sección «<b>Sistema</b>» en el panel de gestión: muestra qué está conectado (dominio, WhatsApp, email, almacenamiento, inteligencia artificial) y qué falta configurar.'),
        S('En el panel de gestión, los <b>servicios</b> del catálogo se pueden filtrar por centro y por modo (con o sin turno), y los horarios repetidos en varios días se ven agrupados como uno solo.'),
        S('El reporte de <b>Centros</b> deja las estrellas: ahora colorea cada tema según qué tan bien se habla de él y reconoce por nombre a quienes las reseñas agradecen.'),
        S('Las <b>búsquedas</b> de los pacientes pasan a tener su propio reporte, agrupadas por lo que realmente encuentran (especialidades, estudios o personas).'),
        S('Los conflictos de turnos con el sistema del hospital (<b>HSI</b>) ahora se resuelven solos en la mayoría de los casos; la sección «HSI» del panel de gestión solo muestra, en una tabla, los que necesitan que alguien decida.'),
        S('La sesión del panel de <b>gestión</b> dura 30 días y se renueva sola mientras la usás (antes duraba 12 horas).'),
        S('Los reportes de Gestión y Médicos muestran ahora la distribución real de los datos en vez de compararla con un corte inventado, y <b>Pacientes</b> suma la pirámide de edad y el mapa de coberturas.'),
    ]),
    ("21 de julio de 2026", [
        'Ajustamos las tarjetas de «<b>Mis turnos</b>»: todas tus solicitudes vigentes (aprobadas y pendientes) se ven igual, con el médico, el centro y la dirección en la misma línea.',
        S('El panel de gestión del hospital vuelve a llamarse <b>Pinamar Turnos</b> (había pasado a «Admin de Turnos» el día anterior).'),
        S('En el panel de gestión, la <b>selección</b> de varias solicitudes a la vez ya no arranca con casilleros tildados de entrada, para evitar aprobar o rechazar algo por error.'),
        S('El botón «Reintentar» del envío al sistema del hospital (<b>HSI</b>) ahora sí reintenta de verdad, y si vuelve a fallar explica el motivo real en vez de no hacer nada.'),
        S('Al sugerir un <b>médico</b> disponible para una solicitud, el panel de gestión ahora tiene en cuenta si el paciente prefiere mañana, tarde o noche.'),
        S('El reporte de <b>Gestión</b> ahora muestra cuánto tiempo llevan esperando en promedio las solicitudes pendientes, y los de Médicos y Pacientes suman un gráfico de carga y de tendencia mensual.'),
        S('En el login del panel de gestión, tocar Entrar apenas carga la página ya no rebota con un error de verificación anti-bot, y el código de <b>2FA</b> se pide en su propia pantalla.'),
    ]),
    ("20 de julio de 2026", [
        S('El panel de gestión de solicitudes para el personal del hospital pasa a llamarse <b>Admin de Turnos</b>.'),
        S('Los <b>reportes</b> ahora abren en un Resumen con una tarjeta de acceso a cada sub-reporte (Gestión, Médicos, Pacientes, Centros, Costos de IA y Panel de login).'),
        S('Sumamos un nuevo sub-reporte de <b>Centros</b>, con el análisis de las reseñas reales de Google de cada centro de salud.'),
        S('Los reportes de <b>Gestión</b> ahora muestran en qué franja y centro rendiría más una hora de atención, cuándo llega más gente y cuántas horas de personal se ahorran.'),
        S('En el panel de gestión, el horario de cada solicitud se elige de una lista simple que ya tiene en cuenta la franja que prefiere el paciente, y el botón «Resolver según <b>sugerencia</b>» aprueba o rechaza de una las solicitudes que ya la tienen.'),
        S('El <b>calendario</b> de cada médico en el panel de gestión se ve coloreado según qué tan ocupado está cada día.'),
        'Arreglamos que a veces la verificación <b>anti-bot</b> de «Subí tu orden» se trabara sin decir el motivo real de la falla.',
        'Si el análisis de tu <b>orden</b> tarda demasiado, ahora te avisamos en vez de dejarte esperando para siempre.',
    ]),
    ("19 de julio de 2026", [
        'Arreglamos que el <b>DNI</b>, la fecha de nacimiento o el teléfono se vieran cortados en los formularios de la cuenta.',
        'Rediseñamos «Mis turnos»: tu próximo turno aprobado se destaca arriba con la foto del médico, la dirección con mapa y los botones para agregarlo al <b>calendario</b>, reprogramarlo o cancelarlo; el resto de tus solicitudes se agrupa en tarjetas según su estado.',
        S('En el panel de gestión, cada dato de la solicitud aparece una sola vez, «Derivar a» y «<b>Médico</b>» se completan escribiendo (con la lista filtrada por especialidad), y un laboratorio ya no pide asignar médico.'),
        S(P('El hospital ahora puede elegir, desde su panel de Configuración y sin depender de un redeploy técnico, cómo los pacientes confirman su identidad para sacar turno (contraseña o RENAPER) y si la verificación <b>anti-bot</b> está activa.')),
    ]),
    ("18 de julio de 2026", [
        D('Arreglamos un error que podía impedir crear una cuenta nueva al <b>registrarte</b>.'),
        P('Si acumulás varias <b>ausencias</b> a turnos aprobados, tu próxima solicitud la tenés que hacer presencialmente en el hospital o el centro de salud, no por la web.'),
        S(P('El hospital ahora registra si te presentaste o no a cada turno aprobado, con el historial de quién lo marcó y cuándo.')),
        'Corregimos que a veces se mostrara en «Mis turnos» una <b>hora</b> de turno distinta a la real.',
        'Si ya elegiste un horario pero tu solicitud sigue pendiente de aprobación, también aparece en tu <b>calendario</b> (marcada como «pendiente»).',
        'Si estás en la <b>lista de espera</b>, ahora te podemos ofrecer un turno libre hasta la hora misma en que empieza (antes el corte era media hora antes).',
        'Al pedir un turno, el paso de «Confirmá» se lee como una <b>frase</b> (servicio, centro, paciente y DNI) en vez de una lista de datos sueltos, y tu DNI se escribe con puntos para que sea más fácil de leer.',
        D('La <b>contraseña</b> de tu cuenta pasa a tener un mínimo de 8 caracteres, al registrarte o al cambiarla.'),
        D('Ya podés corregir tu <b>DNI</b> desde Mi cuenta si lo cargaste mal (antes quedaba fijo).'),
        'Cada sección de Mi cuenta (Datos, Cobertura, Contacto) tiene su botón «<b>Guardar cambios</b>» con confirmación.',
        'La fecha de nacimiento de «Personas a cargo» se completa igual que la tuya: en palabras, con calendario.',
        'Si tenés una foto asociada a tu email (<b>Gravatar</b>), tu cuenta la muestra sola; y al subir o sacar tu foto de perfil, el avatar del menú se actualiza al toque.',
        'En «Mis turnos», el estado de cada solicitud se resume en una frase clara y se ve el <b>médico</b> asignado en la fila del turno.',
        'Cada solicitud en «Mis turnos» tiene el botón que corresponde (Cambiar horario, Elegir horario o Reprogramar) y «Agregar al calendario» junto a la fecha.',
        X('El menú del sitio ahora empieza con <b>Médicos</b> (antes Estudios), y «Mi cuenta» pasa a ser solo tu foto o tus iniciales.'),
        'En Estudios, el <b>centro</b> de cada fila es ahora un link directo, y «+N» muestra los demás centros donde también se hace.',
        'Médicos ya se puede filtrar por especialidad y para quién <b>atiende</b>, igual que Estudios.',
        'Las páginas de Acerca de, Privacidad y Términos ahora tienen el mismo <b>menú</b> y colores que el resto del sitio.',
        S('Si el sistema del hospital (<b>HSI</b>) está caído cuando se aprueba un turno, ahora se sincroniza solo apenas vuelve, sin que el personal tenga que reintentarlo a mano.'),
        S(P('El personal que arma las <b>agendas</b> ahora puede bloquear solo un rango de horas puntual, cerrar varios días seguidos de una vez (vacaciones, licencias) y reservar cupos internos que no se ofrecen por la web.')),
        S('El panel de gestión de solicitudes tiene una barra única con los filtros por estado y el buscador, y sugiere un <b>médico</b> disponible para asignar según el horario elegido.'),
        S('Los datos que leyó la inteligencia artificial en la orden (nombre, DNI, obra social) se pueden corregir ahí mismo si hace falta, sin rechazar la solicitud.'),
        S('El inicio de sesión del panel de gestión (personal del hospital) suma un costado con <b>humor</b> médico curado y consejos de uso, distinto cada día.'),
    ]),
    ("17 de julio de 2026", [
        'El link para agregar tu turno al <b>calendario</b> ahora te guía según tu aplicación (Google, Apple, Outlook) y copia la dirección para pegar, en vez de descargar un archivo.',
        P('Si todavía no tenés la <b>orden</b>, te mostramos todos los consultorios de Clínica y Medicina general disponibles para elegir dónde sacar el turno, no uno solo.'),
        'La <b>foto de perfil</b> de tu cuenta se ve más grande y no hace falta volver a subirla cada vez que entrás.',
        S('Sacamos la opción de avisos por <b>SMS</b>, que nunca llegaba a mandarse.'),
        'Tu fecha de <b>nacimiento</b> se muestra escrita en palabras («28 de octubre de 1978») en vez de números.',
        'Al <b>reprogramar</b> un turno, ahora solo elegís el nuevo horario — no hace falta volver a subir la orden.',
        R('Corregimos la <b>foto</b> de un médico del directorio que no le correspondía.'),
        'En Mi cuenta, «<b>Mis turnos</b>» pasa a ser lo primero que ves si ya tenés turnos, con Reprogramar y Cancelar en cada fila.',
        M('Cobertura, Contacto y el <b>Asistente de IA</b> ahora son secciones separadas dentro de Mi cuenta, en vez de estar todas juntas.'),
        S(P('El personal que arma las <b>agendas</b> ya puede editar servicios y médicos del catálogo desde el panel de gestión, sin depender de la Secretaría para cada cambio.')),
        'En la lista de <b>médicos</b> ya se ve el link «Más horarios» al lado del turno, como en el resto de las listas.',
        'Cada <b>búsqueda</b> que hacés en Médicos o Estudios queda guardada en el link, así la podés compartir o volver a abrirla tal cual.',
        'Al registrarte, tu <b>obra social</b> se muestra con el nombre que usás vos (Swiss Medical, IOMA, PAMI...) en vez del nombre completo del padrón oficial.',
        S('La cola de solicitudes del panel de gestión quedó más clara, con menos repetición y accesos rápidos para aprobar o rechazar.'),
    ]),
    ("16 de julio de 2026", [
        D('Podés agregar una <b>foto de perfil</b> a tu cuenta — recortada de tu DNI o una que subas vos.'),
        S('El panel de gestión del hospital sumó <b>Reportes</b>: turnos y demanda por especialidad, rechazos, búsquedas más frecuentes y el costo de la IA.'),
        'Si el asistente de <b>IA</b> no anda un rato, podés seguir subiendo tu orden igual — queda para que la revise el hospital a mano.',
        '<b>Talleres y grupos</b> se ven ahora como tarjetas con toda la info (horario, lugar, para quién) sin tener que entrar a otra página.',
        'Arreglamos que en el <b>celular</b> no se viera el link «Más horarios» al lado del turno.',
        'La página de cada <b>centro de salud</b> se reorganizó: fotos y consejos de vecinos arriba, y una sola lista de servicios con buscador.',
        S('El panel de gestión mejoró la ficha de cada <b>médico</b>: sus horarios, calendario de turnos aprobados y datos, todo en pestañas.'),
        P('Si cancelás un turno aprobado, se lo ofrecemos a quien esté en la <b>lista de espera</b> — y si esa oferta por email ya venció, te mostramos el próximo turno libre en vez de un error.'),
        P('Al registrarte buscamos tu <b>obra social</b> automáticamente por tu DNI (podés declarar otras a mano o tu prepaga, y cargar tu número de afiliado).'),
        'El turno que elegís en el asistente queda <b>reservado unos minutos</b> mientras completás la solicitud, para que no te lo saque otra persona.',
        D('Te podés registrar sacándole una <b>foto al DNI</b>: leemos tus datos automáticamente, frente y dorso, incluida tu dirección.'),
        S(P('Los <b>médicos</b> ya pueden iniciar sesión y ver sus propios turnos aprobados.')),
        '«<b>Subí tu orden</b>» en el menú: subís la orden que te dio tu médico y te decimos qué turno sacar y cómo prepararte — y el turno sale con la orden ya cargada.',
        P('Al enviar una solicitud te llega un <b>email con el detalle</b> (turno elegido, centro y preparación), y otro de recordatorio <b>el día antes del turno</b>.'),
        '<b>Grupos y talleres</b> pasa a ser una tarjeta de «Más buscadas» en la portada.',
        R('El buscador muestra <b>ejemplos para probar</b> (Cardiología, Ecografía, Ostende…): un toque y ves qué encuentra.'),
        'Esta página de <b>novedades</b>, linkeada desde el pie del sitio.',
        'El buscador ya entiende <b>profesiones</b>: buscá «cardiólogo» y aparece Cardiología, aunque el catálogo diga distinto.',
        R(P('Sumamos la <b>matrícula profesional</b> verificada a más médicos.')),
        R('Se dieron de baja los médicos de demostración: en el directorio quedan solo <b>profesionales reales</b>.'),
        S('El panel de gestión del hospital estrena <b>menú lateral</b> y una pantalla de inicio de sesión propia.'),
    ]),
    ("15 de julio de 2026", [
        '«<b>Más horarios</b>» lleva directo a elegir el turno; la orden se sube después.',
        'Al tocar un horario el asistente <b>avanza solo</b>, sin botón «Continuar» de más.',
        R(P('Actualizamos las agendas con la <b>planilla completa</b> de la Secretaría de Salud (versión final del 14 de julio).')),
        R(P('Se sumaron <b>nuevos servicios</b> al catálogo: nutrición, psicomotricidad, psicopedagogía y salud mental.')),
        'El listado se ve prolijo en el <b>celular</b>: cada fila queda ordenada, sin desplazar la pantalla de un lado a otro.',
        'El botón <b>Atrás</b> del navegador ya funciona bien en cualquier paso del asistente de turno.',
    ]),
    ("14 de julio de 2026", [
        '<b>Un solo botón de turno</b> en todo el sitio: dice la acción y la fecha («Sacar mañana, 13:00») y el color avisa qué tan pronto es.',
        'El turno que tocás en un listado <b>llega ya elegido</b> al asistente: no hay que volver a buscarlo.',
        'Los listados ordenan por <b>popularidad</b>: primero lo que más horas se atiende por semana.',
    ]),
    ("13 de julio de 2026", [
        X('<b>Estudios</b> pasa a ser lo primero del menú.'),
        R('Un estudio que se hace en varios centros se elige por <b>espera</b>, no por cercanía: están a 10 minutos entre sí, conviene el que atiende antes.'),
        'El turno que muestra cada página es <b>el primero, no el único</b>: al lado, «Más horarios».',
    ]),
    ("12 de julio de 2026", [
        R(P('Cargamos el <b>Detalle de turnos oficial</b> de la Secretaría de Salud: 145 prestaciones con sus profesionales, consultorios y agendas reales.')),
        P('<b>Turnos programados sin orden</b>: los servicios que no piden papeles se solicitan directo.'),
        '<b>Hijos a cargo</b>: desde tu cuenta sacás turnos pediátricos para tus hijos.',
        D('Si te olvidás la contraseña, la <b>recuperás por email</b>.'),
        P('Cada servicio tiene su <b>página informativa</b> (dónde, cuándo, preparación); el pedido de turno va aparte, paso a paso.'),
    ]),
    ("11 de julio de 2026", [
        '<b>Cómo prepararte para tu estudio</b>: subís la orden y te decimos la preparación que corresponde (ayuno, vejiga llena, estudios previos).',
        '<b>Calendario</b>: agregá tu turno aprobado a Google Calendar o al iPhone, o suscribite al feed con todos tus turnos.',
        'Tu cuenta: <b>datos editables</b> que se guardan solos.',
        S(P('El hospital puede <b>editar el contenido</b> del sitio (centros, servicios, médicos y agendas) sin tocar código.')),
    ]),
    ("10 de julio de 2026", [
        '<b>Página propia de cada médico</b>, con su foto y cuándo atiende.',
        P('Servicios sin turno: grilla semanal de atención y estado en vivo («<b>Atiende ahora</b> hasta las 12:00»).'),
        'Páginas de centros con <b>fotos, reseñas y consejos</b> de vecinos.',
        'Pedido de turno <b>rediseñado para mayores</b>: texto grande, una acción por pantalla, y la foto de la orden se puede pegar con Ctrl+V.',
    ]),
    ("9 de julio de 2026", [
        R('<b>Turnos en vivo de Mi Salud Digital</b> al elegir el horario.'),
        '<b>Espera aproximada</b> en todas las listas; con varios centros, primero el que atiende antes.',
        R('<b>Fotos reales</b> de los profesionales en el directorio.'),
    ]),
    ("8 de julio de 2026", [
        P('<b>Nace <a href="https://humanrounds.org/" target="_blank" rel="noopener">Human Rounds</a></b>, la plataforma detrás de Pinamar Turnos: los servicios del Hospital de Pinamar y los CAPS, con solicitud de turno por orden médica.'),
        P('Tu cuenta se crea con el <b>DNI</b>, la misma clave que usa el hospital.'),
        P('La orden que subís se <b>lee automáticamente</b> para que el hospital la revise más rápido.'),
        P('Los turnos aprobados quedan en la <b>historia clínica</b> del hospital.'),
    ]),
]
