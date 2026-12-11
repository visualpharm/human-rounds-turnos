"""patient_web/site_shell.py — The page shell of the public site.

The shared stylesheet, footer, chat bootstrap, page icons and the frame every page is rendered in.

Split out of the old `patient_web/patient_site.py` (TASK-32). What lives in another domain module is reached
through that module (`site_catalog._services()`), looked up at CALL time, so a test patching
`site_catalog._services` patches what this module uses too. The modules form layers: an import never
points back up (`tests/test_patient_site_domain_modules.py`).
"""

import os

from app.core import i18n
from app.core import jinja_env
from app.core import paths
from app.patient_web import seo
from app.core import site_identity
from app.core import static_fingerprint
from app.core import theme

from app.patient_web import site_base


# ---------------------------------------------------------------- CSS / shell
# NOTE: the CSS block below (_PAGE_CSS) is embedded product output served
# byte-for-byte to the browser — its internal Spanish comments are page
# content, not module documentation, and are intentionally left as-is.
# It ships inside every page in every language: a new comment there names
# no button label or other visible copy (test_servicio_info looks for the
# Spanish labels in the English page).
_PAGE_CSS = """
  /* El navegador recibe el wizard ya armado, no un hueco que service.js llena
     después. La barra llega con su marca desde el servidor
     (theme.nav_brand_html) y su alto antes de que nav.js monte vive en
     human-rounds.css (#stznav:not(.stznav)), una sola regla para todas las
     páginas. */
  /* Primer paso del wizard, server-rendered. service.js usa estas mismas
     clases al rehidratarlo; esta parte del CSS tiene que estar en el <head>
     porque wz-upload.js corre después del primer pintado. */
  .wz-stepper{display:flex;align-items:center;margin:0;padding:0;list-style:none;}
  .wz-st{position:relative;display:flex;align-items:center;}
  .wz-st:not(:first-child){margin-left:34px;}
  .wz-st:not(:first-child):before{content:"";position:absolute;right:100%;top:50%;transform:translateY(-50%);width:34px;height:2px;background:var(--border);}
  .wz-st-n{box-sizing:border-box;flex:none;width:31px;height:31px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:var(--panel);border:2px solid var(--border);color:var(--text-3);font:700 var(--fs-body) var(--font);}
  .wz-st.on .wz-st-n{background:var(--accent);border-color:var(--accent);color:#fff;}
  .wz-uploadzone{border:1px solid var(--border-strong);background:var(--panel);border-radius:20px;padding:30px 22px;display:flex;flex-direction:column;align-items:center;text-align:center;gap:10px;cursor:pointer;}
  .wz-uploadzone:hover,.wz-uploadzone:focus-visible{outline:none;border-color:var(--hover-bd-strong);}
  .wz-cam{width:64px;height:64px;border-radius:50%;background:var(--accent-soft);display:flex;align-items:center;justify-content:center;color:var(--accent-hover);}
  .wz-up-h{display:inline-flex;align-items:center;justify-content:center;min-height:52px;max-width:100%;box-sizing:border-box;padding:0 24px;font-size:var(--fs-block);}
  .wz-up-sub{font-size:var(--fs-body);color:var(--text-2);}
  .wz-up-paste{display:none;font-size:var(--fs-body);color:var(--text-3);margin-top:2px;}
  .wz-up-desk{display:none;}
  @media(hover:hover) and (pointer:fine){.wz-up-paste{display:block;}.wz-up-desk{display:inline;}.wz-up-touch,.wz-up-sub{display:none;}}
  .wz-altcard{display:inline-block;margin-top:18px;cursor:pointer;}
  .wz-altcard-txt{display:inline;}
  .wz-altcard-t{font-size:var(--fs-body);color:inherit;}
  .wz-altcard-s{display:none;}
  .wz-altcard svg{display:none;}
  /* The computer's code for the phone (order_pairing.py): same rules in service.mjs. */
  .wz-pair{display:none;}
  @media(hover:hover) and (pointer:fine){.wz-pair{display:grid;grid-template-columns:148px minmax(0,1fr);gap:20px;align-items:center;margin-top:24px;}}
  @media(hover:hover) and (pointer:fine) and (max-width:559px){.wz-pair{grid-template-columns:minmax(0,1fr);}}
  .wz-pair-qr{width:148px;height:148px;box-sizing:border-box;padding:4px;background:#fff;border:1px solid var(--border);border-radius:11px;}
  .wz-pair-qr svg{display:block;width:100%;height:100%;}
  .wz-pair-txt p{margin:0 0 8px;font-size:var(--fs-body);line-height:1.5;color:var(--text);text-wrap:pretty;}
  .wz-pair-txt p:last-child{margin-bottom:0;}
  .wz-pair-url{min-height:1.5em;}
  .wz-pair-link{overflow-wrap:anywhere;}
  /* The catalog listing stays in the content column on desktop (review
     2026-11-15, D19/P26): no full-viewport breakout, one left edge with the
     title. */
  /* La lista de links que el servidor pinta adentro del mosaico (sin JS es
     lo único que hay; tiles.mjs la reemplaza al montar). Las tablas de
     listing.mjs ya llegan dibujadas por el servidor: no reservan altura. */
  .lst-ssr{list-style:none;margin:14px 0 0;padding:0;}
  .lst-ssr li{padding:4px 0;}
  /* Reserva para el mosaico de tiles: sólo cuenta el <script> de datos
     adentro, así que `:empty` no sirve — se usa :not(:has(.tile)), que deja
     de aplicar apenas tiles.mjs dibuja la primera.
     El servidor da sólo cuentas (--tiles-n, --tiles-filas-2/-3); la altura de
     una fila es la foto (ancho de columna por su proporción) más el texto y el
     gap, con las mismas columnas que la grilla de tiles.mjs (minmax(300px,1fr),
     gap 16, .wrap 24px de lado: 2 columnas desde 664px, 3 desde 980px; hasta
     600px una sola, foto 16:9, gap 13, .wrap 16px). Texto+gap medido en el demo
     2026-11-10: 145-170px. Y el mismo margin-top que pone .tiles-grid, para que
     el mosaico no baje 14px al dibujarse. */
  [data-tiles]{margin-top:14px;}
  [data-tiles]>.lst-ssr{margin-top:0;}
  /* With scripts on, the mosaic is what the visitor gets: the link list stays
     in the DOM for crawlers but is not painted, so a plain list no longer
     flashes before the photos (no-flash, 2026-11-19). A tiles.mjs that fails
     to load gives it back (`tiles-off`, set by the module's onerror). */
  @media(scripting:enabled){[data-tiles]>.lst-ssr{visibility:hidden;}}
  .tiles-off [data-tiles]>.lst-ssr{visibility:visible;}
  [data-tiles]:not(:has(.tile)){min-height:calc(var(--tiles-n,0) * ((100vw - 32px) * 0.5625 + 160px));}
  @media(min-width:601px){[data-tiles]:not(:has(.tile)){min-height:calc(var(--tiles-n,0) * ((100vw - 48px) * 0.75 + 164px));}}
  @media(min-width:664px){[data-tiles]:not(:has(.tile)){min-height:calc(var(--tiles-filas-2,0) * ((min(100vw, 1120px) - 64px) / 2 * 0.75 + 166px));}}
  @media(min-width:980px){[data-tiles]:not(:has(.tile)){min-height:calc(var(--tiles-filas-3,0) * ((min(100vw, 1120px) - 80px) / 3 * 0.75 + 166px));}}
  /* The centers map on /centers and on a center page (centers-map.mjs draws
     it after the first paint): the frame's own height is held from the start. */
  [data-centers-map]{min-height:534px;}
  @media(max-width:600px){[data-centers-map]{min-height:574px;}}
  [data-centers-map="one"]{min-height:314px;}
  [data-centers-map="one"] .cmap{height:300px;}
  [data-centers-map] .cmap-rest{display:none;}
  .wrap{width:100%;max-width:1120px;box-sizing:border-box;margin:0 auto;padding:26px 24px 80px;}
  /* flujo enfocado (asistente de pasos): mismo ancho de página que el resto
     del sitio (1000px) — SIN logotipo ni barra, el título del proceso es el
     encabezado (wizard-design, 2026-07-10) — pero el contenido (título,
     subtítulo, todo lo que arma el wizard adentro de #svc-form-host) se
     mantiene en una columna de lectura angosta, como el resto del sitio
     (.lede/.wz-card/.prep ya usan 560-660px pese al wrap de 1000px). */
  .wrap--focus{padding-top:12px;padding-bottom:60px;}
  /* La cabecera del asistente (título, pasos, subtítulo) usa una columna ancha;
     el cuerpo con los controles se queda angosto y prolijo. */
  .svc-head,.svc-sub{width:100%;max-width:840px;box-sizing:border-box;}
  /* min-height:0 explícito: desde que el footer compartido hace de .wrap una
     columna flex, el host es un ítem flex y su mínimo automático dejaría de
     ser 0 — fuera de la reserva del horario, cada paso usa su alto natural. */
  #svc-form-host{width:100%;max-width:600px;box-sizing:border-box;min-height:0;}
  /* The shared chat bootstrap arrives in the header, before the booking host.
     This server-rendered anchor reserves the exact inline launcher footprint
     before its native module settles, so moving the launcher into normal
     booking flow cannot push help/footer after first paint. */
  .stzc-booking-launcher-anchor{display:block;min-height:0;}
  @media(max-width:1100px){.stzc-booking-launcher-anchor{min-height:76px;}}
  /* A scheduled booking knows its first task before deferred modules arrive:
     choose a time. Paint that real task so the footer never begins above a
     blank form host. The reservation is the measured first screen, not the
     full, variable appointment list. service.js ends the boot marker when it
     renders a grid, real fallback form, or recovery message; the latter two
     retain this measured geometry while their useful content is in flow. */
  #svc-form-host.svc-form-host--schedule-boot,#svc-form-host.svc-form-host--schedule-fallback,#svc-form-host.svc-form-host--schedule-recovery{max-width:none;min-height:min(600px,66vh);min-height:min(600px,66svh);}
  /* Without a skeleton (no free hour at first paint) the reservation sits
     between a two-day grid and the empty fallback (~800px). Between a tablet
     and a small laptop the chat button sits under the form (the anchor above)
     and a tall first screen shows it and the footer: 540px there, 500px above. */
  @media(min-width:600px) and (max-width:1100px){#svc-form-host.svc-form-host--schedule-boot,#svc-form-host.svc-form-host--schedule-fallback,#svc-form-host.svc-form-host--schedule-recovery{max-width:none;min-height:min(540px,66vh);min-height:min(540px,66svh);}}
  @media(min-width:1101px){#svc-form-host.svc-form-host--schedule-boot,#svc-form-host.svc-form-host--schedule-fallback,#svc-form-host.svc-form-host--schedule-recovery{min-height:min(500px,66vh);min-height:min(500px,66svh);}}
  /* With free hours the server paints the grid itself as a skeleton
     (site_page_service._schedule_skeleton): the same days, the same number of
     hours, the same boxes as service.mjs's .wz-card--slots grid, so it is the
     reservation and the grid replaces it without moving anything below. Every
     size here mirrors a rule of service.mjs — change one, change the other. */
  /* Only while the skeleton itself is inside (where :has is known): a path
     that replaces it without finishing the boot gets the reservation back. */
  @supports selector(:has(a)){#svc-form-host.svc-form-host--schedule-boot[data-skel]:has(> .svc-first-schedule[data-skel]){min-height:0;}}
  @supports not selector(:has(a)){#svc-form-host.svc-form-host--schedule-boot[data-skel]{min-height:0;}}
  .svc-first-schedule[data-skel]{display:block;}
  .wzk-sr{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0;}
  .wzk-card{box-sizing:border-box;width:100%;min-width:0;max-width:none;overflow-wrap:anywhere;background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:22px 28px 24px;margin-top:10px;animation:wzkpulse 1.6s ease-in-out infinite;}
  .wzk-blk{padding:2px 0 14px;margin-bottom:16px;}
  .wzk-blk:last-child{margin-bottom:4px;}
  .wzk-head{display:flex;align-items:baseline;flex-wrap:wrap;column-gap:10px;row-gap:2px;margin:0 0 8px;}
  .wzk-n{display:block;width:fit-content;font-weight:700;font-size:var(--fs-block);line-height:1.3;margin:0;}
  .wzk-lugar{font-size:var(--fs-body);margin:0;line-height:1.35;white-space:nowrap;max-width:100%;}
  .wzk-day{margin-top:10px;}
  .wzk-day-head{display:flex;align-items:baseline;column-gap:12px;margin:0 0 6px;}
  .wzk-day-h{font-size:var(--fs-body);font-weight:600;line-height:1.35;margin:0;}
  .wzk-seg{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-top:6px;}
  .wzk-chip{display:block;min-width:0;font-size:var(--fs-body);padding:13px 4px;border:1.5px solid var(--border);border-radius:11px;background:var(--bg);}
  .wzk-otras-row{margin-top:16px;}
  .wzk-otras{display:inline-block;font-size:var(--fs-body);line-height:1.35;}
  .wzk-txt{color:transparent;background:var(--border);border-radius:6px;-webkit-box-decoration-break:clone;box-decoration-break:clone;}
  @media(min-width:600px){.wzk-seg{grid-template-columns:repeat(auto-fill,minmax(max(100px,calc((100% + 8px) / var(--wz-cols,99) - 8.5px)),1fr));}}
  @media(max-width:600px){.wzk-card{border-radius:12px;padding:16px 12px 18px;}.wzk-n{font-size:var(--fs-block);}}
  @keyframes wzkpulse{50%{opacity:.6}}
  @media(prefers-reduced-motion:reduce){.wzk-card{animation:none;}}
  /* The host owns the measured height. The placeholder section must not add its
     own copy of it: the section's 34px top margin (.sec) would stack on top and
     the host would shrink by that much the moment the module replaces the
     section (a layout shift of the whole page below). */
  .svc-first-schedule{display:flex;align-items:flex-start;}
  /* El progreso sigue inmediatamente al H1: primero la acción actual, después
     1·2·3. No flota en la esquina ni compite con el título. */
  .svc-head{display:block;margin-top:6px;}
  .svc-head .h1--focus{margin:0;}
  #svc-steps{margin-top:var(--space-1);}
  #svc-steps:empty,.svc-sub:empty{display:none;}
  .svc-sub{font-size:var(--fs-block);line-height:1.5;color:var(--text);margin:var(--space-2) 0 var(--space-3);}
  .h1.h1--focus{margin-top:4px;font-size:var(--fs-display);}
  /* breadcrumb sobre el título del asistente (servicio · centro), texto plano —
     sin pills (responsable del producto 2026-07-12). El centro linkea a su página. */
  .svc-crumb{margin:24px 0 0;font-size:var(--fs-body);color:var(--text-2);line-height:1.4;}
  .svc-crumb a{color:var(--link,var(--accent));}
  .svc-crumb a:hover{color:var(--link-hover,var(--accent-hover));}
  .svc-crumb-sep{color:var(--text-4);margin:0 5px;}
  .svc-crumb+.h1{margin-top:var(--space-1);}
  /* El teléfono del centro queda antes del divisor del footer común. */
  .wizard-help{margin:var(--space-3) 0 0;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);max-width:min(620px,calc(100% - 180px));}
  @media(max-width:480px){.wizard-help{max-width:calc(100% - 64px);}}
  .wizard-help a{color:var(--link,var(--accent));}
  .wizard-help .help-num{color:var(--text);}
  .wizard-help a:hover{color:var(--link-hover,var(--accent-hover));}
  /* The wizard's subtitle is what the patient must read on the step (the turno
     being moved, who it is for): the main text colour, and one step gap down to
     the step's card - its own margin, not that plus the section's. */
  .svc-sub{margin:var(--space-2) 0 var(--space-3);font-size:var(--fs-block);font-weight:600;color:var(--text);letter-spacing:-.01em;}
  .svc-sub:not(:empty)+#svc-form-host>.sec:first-child{margin-top:0;}
  /* A screen that did not load says so in the main text colour, not the grey
     of the subtitle: it is the one thing on the page to read. */
  .svc-alert{margin:var(--space-2) 0 var(--space-3);font-size:var(--fs-block);font-weight:600;line-height:1.5;color:var(--text);letter-spacing:-.01em;}
  .prep{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:16px 18px;margin:20px 0 0;max-width:560px;}
  /* La misma tarjeta cuando lleva la preparación entera y no sólo la entrada al
     asistente: necesita el ancho para que las secciones entren en columnas. */
  .prep--pagina{max-width:none;padding:20px;}
  .prep--pagina .ai-line{margin-top:18px;}
  .prep-h{font-size:var(--fs-body);font-weight:700;color:var(--text);margin:0 0 10px;letter-spacing:-.01em;}
  .prep-key{font-size:var(--fs-body);line-height:1.45;color:#7a5410;font-weight:600;background:#f7f0df;border:1px solid #ecdfbd;border-radius:10px;padding:10px 13px;margin:0 0 10px;}
  .prep-nota{margin:0 0 12px;font-size:var(--fs-body);line-height:1.5;color:var(--text);max-width:640px;}
  /* La preparación se lee como la diría una persona: primero cuánta hay en
     realidad, después las listas. El resumen es la línea que evita que alguien
     lea cuatro secciones para enterarse de que no tenía que hacer nada. */
  .prep-resumen{margin:0 0 16px;font-size:var(--fs-block);line-height:1.5;color:var(--text);max-width:640px;text-wrap:pretty;}
  /* Multicolumna, no grilla: las secciones tienen largos muy distintos y una
     grilla las alinearía por fila dejando huecos. `break-inside:avoid` mantiene
     cada sección entera en su columna. */
  .prep-cols{columns:300px;column-gap:36px;}
  .prep-sec{break-inside:avoid;margin:0 0 20px;}
  .prep-sec:last-child{margin-bottom:0;}
  .prep-sec-h{margin:0 0 8px;font-size:var(--fs-block);font-weight:700;letter-spacing:-.01em;color:var(--text);}
  .prep-list{margin:0;padding:0;list-style:none;}
  .prep-list li{font-size:var(--fs-body);line-height:1.5;color:var(--text);margin:0 0 7px;padding-left:17px;position:relative;}
  .prep-list li:last-child{margin-bottom:0;}
  .prep-list li:before{content:"";position:absolute;left:3px;top:9px;width:6px;height:6px;border-radius:50%;background:var(--accent);}
  /* "No hace falta" son cosas que NO hay que hacer: viñeta en raya y texto más
     callado, para que no se lean como una instrucción más. */
  .prep-sec--no li{color:var(--text-2);}
  .prep-sec--no li:before{top:12px;left:1px;width:10px;height:2px;border-radius:1px;background:var(--text-3);}
  .prep-sec--aviso li:before{background:var(--warn,#b07d18);}
  .prep-single{margin:0;font-size:var(--fs-body);line-height:1.5;color:var(--text);}
  .prep-single--no{color:var(--text-2);}
  /* Entrada al asistente que LEE la orden (no es una guía: subís la orden y te
     dice la preparación de TUS estudios — el responsable del producto, 2026-07-12). Botón + una frase,
     no una tarjeta con párrafo (responsable del producto, 2026-07-25): la acción se ve, no se lee.
     El botón es el mismo objeto que el "Subí tu orden" de la barra —blanco,
     borde neutro, ícono de orden— porque es la misma acción; la frase de al
     lado es texto plano, sin link (accent-is-link: un solo link acá). */
  .ai-line{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:16px 0 0;}
  .ai-nota{margin:0;flex:1 1 260px;font-size:var(--fs-body);line-height:1.45;color:var(--text);text-wrap:pretty;}
  /* The section under the button already brings its own top margin: the
     table title's 26px on top of it left ~60px of nothing between «Subí tu
     orden» and «Estudios» (ui review 2026-11-15). */
  .ai-line+.sec>.lst-slot:first-child>.lst-h:first-child{margin-top:0;}
  .ai-btn{display:inline-flex;align-items:center;gap:8px;flex-shrink:0;padding:10px 16px;
    font-size:var(--fs-body);font-weight:500;color:var(--text);text-decoration:none;background:var(--panel);
    border:1.5px solid var(--border-strong);border-radius:10px;
    transition:background .12s,border-color .12s,transform .1s;}
  .ai-btn:hover{background:var(--hover-bg-soft);border-color:var(--hover-bd-strong);}
  .ai-btn:active{transform:translateY(1px);}
  .ai-btn svg{flex-shrink:0;}
  /* Consejo de espera-vs-viaje en la página de un estudio: texto, no cartel
     (ui-rules: los datos no van en pastillas). 16px = piso de legibilidad del
     skill patient-flow-design — es justo la letra chica que el paciente tiene
     que leer para elegir bien. */
  .elegir-espera{margin:14px 0 0;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);max-width:620px;}
  a.stz-link{color:var(--link,var(--accent));}
  a.stz-link:hover{color:var(--link-hover,var(--accent-hover));}
  .h1{margin:26px 0 8px;font-size:var(--fs-display);line-height:1.16;font-weight:680;letter-spacing:-.02em;text-wrap:balance;}
  .wrap>.h1:first-child{margin-top:6px;}
  h2.centers-workshops{font-size:var(--fs-block);}
  /* A page that opens with a section holding its h1 (/news, the 404 page):
     the page padding, the section's margin and the h1's own 26px stacked to
     84px of empty band under the header, 32px on every other page
     (2026-11-15). The heading starts where `.wrap>.h1:first-child` does. */
  .wrap>.sec:first-child:has(>h1:first-child){margin-top:0;}
  .wrap>.sec:first-child>h1:first-child{margin-top:6px;}
  .lede{margin:0 0 6px;font-size:var(--fs-body);line-height:1.55;color:var(--text);max-width:660px;text-wrap:pretty;}
  .subtabs{display:flex;gap:22px;margin:4px 0 0;}
  .subtabs a{display:inline-flex;align-items:center;min-height:44px;font-size:var(--fs-body);color:var(--text-2);text-decoration:none;border-bottom:2px solid transparent;}
  .subtabs+.h1{margin-top:14px;}
  .subtabs a:hover{color:var(--hover-ink,var(--text));}
  .subtabs a[aria-current="page"]{color:var(--text);border-bottom-color:var(--text);}
  .meta{margin:10px 0 0;font-size:var(--fs-body);color:var(--text-2);line-height:1.6;}
  .svc-lede{margin:4px 0 0;max-width:720px;font-size:var(--fs-block);line-height:1.5;color:var(--text-2);text-wrap:pretty;}
  .svc-section-h{margin:0 0 10px;font-size:var(--fs-block);line-height:1.3;font-weight:680;letter-spacing:-.01em;color:var(--text);}
  .svc-req{margin:0;padding-left:22px;display:flex;flex-direction:column;gap:7px;}
  .svc-req li{font-size:var(--fs-body);line-height:1.5;color:var(--text);}
  /* Dónde se atiende y Requisitos arriba, la preparación entera abajo (responsable del producto,
     2026-07-29). Las tres en columnas iguales daban una tarjeta de preparación
     angosta y larguísima al lado de dos casi vacías; ahora las dos cortas
     comparten la fila de arriba y la preparación usa todo el ancho, que es lo
     que necesita para acomodar sus secciones en columnas. */
  .svc-major-grid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:18px;align-items:start;margin-top:28px;}
  .svc-major--prep{grid-column:1/-1;}
  .svc-major{min-width:0;margin:0;padding:20px;background:var(--panel);border:1px solid var(--border);border-radius:14px;}
  .svc-major .svc-section-h{margin-bottom:14px;}
  .svc-major .svc-req{gap:10px;}
  .svc-major .prep-name{margin:-5px 0 13px;font-size:var(--fs-body);line-height:1.4;color:var(--text-2);}
  .svc-major .prep-key{margin-bottom:12px;}
  .svc-major .svc-contact{gap:10px;}
  .svc-major .sem-t{margin:24px 0 10px;font-size:var(--fs-body);}
  .svc-major .sem-grid{padding:0;border:0;border-radius:0;background:transparent;}
  .svc-major .svc-hours-note{margin-top:12px;font-size:var(--fs-body);}
  .svc-contact{display:flex;flex-direction:column;align-items:flex-start;gap:8px;font-size:var(--fs-body);line-height:1.45;}
  .svc-contact a,.svc-contact .ci-ico{display:inline-flex;align-items:center;gap:8px;}
  .svc-contact a svg,.svc-contact a img,.svc-contact .ci-ico svg{width:17px;height:17px;flex-shrink:0;opacity:.78;}
  .svc-contact-place{font-weight:650;}
  .svc-hours{max-width:720px;display:flow-root;}
  .svc-hours-note{margin:10px 0 0;max-width:720px;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);}
  /* When to come next to a walk-in is the fact the person came for: ink,
     not the side note's grey (usability round 43, J6). */
  .svc-hours-next{color:var(--text);}
  @media(max-width:860px){.svc-major-grid{grid-template-columns:1fr;max-width:720px;}.svc-major{padding:18px;}}
  .meta b{color:var(--text);font-weight:600;}
  /* Address, phone and email are key facts, not the descriptive floor: full ink
     (the 50% --text-2 tint read 3.9:1 on --bg). Links inherit it (--link:currentColor). */
  .c-contact{margin:10px 0 0;font-size:var(--fs-body);line-height:1.5;color:var(--text);}
  .c-contact .c-sep{display:inline-block;width:.35em;}
  .c-contact .c-bit:not(:last-child)::after{content:",";}
  @media (max-width:600px){.c-contact .c-bit{display:block;}.c-contact .c-sep{display:none;}.c-contact .c-bit:not(:last-child)::after{content:none;}}
  details.more{margin:18px 0 0;border:1px solid var(--border);border-radius:12px;background:var(--panel);overflow:hidden;}
  details.more>summary{cursor:pointer;list-style:none;min-height:44px;box-sizing:border-box;padding:10px 16px;font-size:var(--fs-body);font-weight:600;color:var(--text);
    display:flex;align-items:center;gap:9px;}
  details.more>summary::-webkit-details-marker{display:none;}
  /* Icons8 chevron (expand-arrow), never a typed «+»/«–» (review D39). */
  details.more>summary::before{content:"";flex-shrink:0;width:18px;height:18px;background:currentColor;
    -webkit-mask:url(/static/icons/expand-arrow-sf-regular.svg) center/contain no-repeat;mask:url(/static/icons/expand-arrow-sf-regular.svg) center/contain no-repeat;
    transform:rotate(-90deg);transition:transform .15s;}
  details.more[open]>summary::before{transform:none;}
  details.more[open]>summary{border-bottom:1px solid var(--border);}
  .more-body{padding:14px 16px 16px;display:flex;flex-direction:column;gap:9px;font-size:var(--fs-body);color:var(--text-2);line-height:1.55;}
  /* Gris + negrita al lado del valor en negro sin negrita ("Consultorio" en
     .ci-k pegado a "Servicio de imágenes" sin clase) es exactamente la
     inversión de jerarquía que el responsable del producto prohibió (PS16): la negrita gana sobre
     el color, así que la etiqueta "secundaria" terminaba leyéndose más
     fuerte que el dato. Peso regular — la misma regla que ya usa la
     variante .mp-lugar .ci-k más abajo, no un segundo tratamiento del mismo
     rótulo. */
  .ci-k{display:inline-block;min-width:78px;color:var(--text-3);font-size:var(--fs-body);font-weight:400;}
  .cartel{background:var(--accent-soft);border:1px solid color-mix(in oklch,var(--accent) 24%,transparent);border-radius:13px;
    padding:16px 18px;margin:22px 0;display:flex;gap:12px;align-items:flex-start;}
  .cartel svg{flex-shrink:0;margin-top:2px;color:var(--accent);}
  .cartel .ct-h{font-size:var(--fs-body);font-weight:680;color:var(--text);margin:0 0 4px;letter-spacing:-.01em;}
  .cartel p{margin:0;font-size:var(--fs-body);line-height:1.55;color:var(--text);}
  .note{background:var(--panel);border:1px solid var(--border);border-radius:11px;padding:13px 15px;margin:14px 0;font-size:var(--fs-body);line-height:1.55;color:var(--text-2);}
  .note b{color:var(--text);}
  .sec{margin:var(--space-4) 0 0;}
  .card{background:var(--panel);border:1px solid var(--border);border-radius:13px;overflow:hidden;}
  /* header de la página de centro: en desktop, dos columnas (texto | foto
     contenida); en mobile, una sola columna en orden de documento (Brila-style,
     no más tira full-width). Sin foto → sin grid, layout plano de siempre. */
  .centro-head{display:block;}
  .ch-photo{margin:16px 0 4px;}
  @media(min-width:701px){
    .centro-head{display:grid;grid-template-columns:1fr 40%;column-gap:40px;
      grid-template-areas:"top photo" "bottom photo";}
    .ch-top{grid-area:top;}
    .ch-photo{grid-area:photo;margin:0;}
    .ch-bottom{grid-area:bottom;}
  }
  /* foto hero de la página de centro: bloque contenido, no tira full-width */
  .hero-photo{margin:0;max-width:100%;}
  .hero-photo a{display:block;cursor:zoom-in;}
  .hero-photo img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:14px;}
  @media(min-width:701px){.hero-photo img{aspect-ratio:4/3;}}
  /* datos verificados: lista de hechos en texto plano, legible (≥16px) */
  .facts{margin:14px 0 0;padding:0;list-style:none;display:flex;flex-direction:column;gap:7px;max-width:660px;}
  .facts li{position:relative;padding-left:18px;font-size:var(--fs-body);line-height:1.5;color:var(--text);}
  .facts li:before{content:"";position:absolute;left:3px;top:9px;width:6px;height:6px;border-radius:50%;background:var(--accent);}
  /* pliegues apilados (Fotos / vecinos): juntos leen como un acordeón */
  /* stacked folds read as ONE accordion: one frame, hairlines between them
     (the product owner's meeting 2026-11-24: two accordions in a row) */
  details.more+details.more{margin-top:0;border-top-width:0;border-top-left-radius:0;border-top-right-radius:0;}
  details.more:has(+details.more){border-bottom-left-radius:0;border-bottom-right-radius:0;}
  .gal-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;}
  .gal-thumb{display:block;border-radius:10px;overflow:hidden;aspect-ratio:4/3;background:var(--bg-2);cursor:zoom-in;}
  .gal-thumb img{width:100%;height:100%;object-fit:cover;display:block;}
  @media(min-width:701px){.gal-grid{grid-template-columns:repeat(4,1fr);}}
  /* citas y consejos de vecinos (adentro de "Más información"): lista
     tipográfica plana separada por hairlines — SIN card ni barra de acento
     (ui-rules) */
  .quotes{list-style:none;margin:0;padding:0;}
  .quotes li{padding:10px 0;border-top:1px solid var(--border-soft);font-size:var(--fs-body);line-height:1.55;color:var(--text);}
  .quotes li:first-child{padding-top:0;border-top:0;}
  .consejos{margin:0;padding-left:18px;}
  .consejos li{font-size:var(--fs-body);line-height:1.6;color:var(--text);margin-bottom:6px;}
  .consejos li:last-child{margin-bottom:0;}
  /* formulario de solicitud */
  .stz-cta{display:inline-flex;align-items:center;justify-content:center;gap:8px;font-size:var(--fs-body);padding:13px 22px;}
  .f-msg{margin-top:12px;font-size:var(--fs-body);line-height:1.5;display:none;}
  .gate{background:#f7f0df;border:1px solid #ecdfbd;border-radius:12px;padding:15px 17px;margin-top:8px;font-size:var(--fs-body);line-height:1.55;color:#7a5a12;}
  .gate b{color:#5f4708;}
  .campaign-page{max-width:760px;}
  .zoo-photo{max-width:480px;margin-top:16px;}
  .zoo-gal{max-width:480px;margin-top:8px;}
  @media(min-width:701px){.zoo-gal{grid-template-columns:repeat(2,1fr);}}
  /* Informational pages (telemedicine, blood, zoonosis): ONE body size for
     lede, paragraphs and lists; a notice is the theme's text on its panel,
     never brown on yellow (demo review 2026-11-15, D10/D28). */
  .campaign-page .lede{font-size:var(--fs-body);line-height:1.55;color:var(--text);max-width:720px;}
  .campaign-page .facts li,.campaign-page .campaign-steps li{font-size:var(--fs-body);}
  .info-alert{max-width:720px;margin:18px 0 0;padding:14px 16px;border:1px solid var(--border-strong);border-radius:12px;background:var(--panel);color:var(--text);font-size:var(--fs-body);line-height:1.55;}
  .info-alert b{color:var(--text);}
  .campaign-section{margin-top:30px;max-width:720px;}
  .campaign-section h2{margin:0 0 10px;font-size:var(--fs-block);line-height:1.25;letter-spacing:-.015em;}
  .campaign-section p{margin:0 0 10px;font-size:var(--fs-body);line-height:1.55;color:var(--text);text-wrap:pretty;}
  .campaign-steps{counter-reset:steps;margin:12px 0 0;padding:0;list-style:none;display:flex;flex-direction:column;gap:12px;}
  .campaign-steps li{counter-increment:steps;position:relative;padding-left:42px;font-size:var(--fs-body);line-height:1.5;color:var(--text);}
  .campaign-steps li:before{content:counter(steps);position:absolute;left:0;top:0;width:28px;height:28px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:var(--accent-soft);color:var(--accent-hover);font-weight:700;}
  .campaign-action{margin-top:22px;display:flex;align-items:center;gap:14px;flex-wrap:wrap;}
  .campaign-action-note{margin:0;font-size:var(--fs-body);line-height:1.45;color:var(--text-2);}
  .wa-action{display:inline-flex;align-items:center;justify-content:center;gap:9px;min-height:46px;padding:11px 17px;border-radius:11px;background:#137c45;color:#fff;text-decoration:none;font-weight:680;}
  .wa-action:hover{background-image:var(--hover-fill);color:var(--btn-fg,#fff);}.wa-action img{width:21px;height:21px;filter:brightness(0) invert(1);}
  .wa-action--inline{min-height:0;padding:0;border-radius:0;background:none;color:var(--accent);font-weight:inherit;vertical-align:middle;}
  .wa-action--inline img{width:18px;height:18px;filter:none;}
  .service-announcement{max-width:720px;margin:18px 0 4px;padding:15px 17px;border:1px solid #d9b35a;border-radius:12px;background:#fff7df;color:#503b08;}
  .service-announcement h2{margin:0 0 4px;font-size:var(--fs-body);line-height:1.3;color:#3e2e08;}
  .service-announcement p{margin:0;font-size:var(--fs-body);line-height:1.5;color:#503b08;}
  .service-announcement a{color:var(--link,var(--accent-hover));}
  /* Phone: buttons keep their content width (not a full-width bar), at
     least 44px tall (demo review 2026-11-15, D28). */
  .campaign-action .stz-cta{min-height:46px;box-sizing:border-box;}
  @media(max-width:560px){.campaign-action{align-items:flex-start}.campaign-action-note{width:100%;}}
  footer.site{margin-top:52px;padding-top:24px;display:flex;flex-direction:column;gap:12px;}
  footer.site .fmision{margin:0;font-size:var(--fs-body);color:var(--text-3);line-height:1.55;}
  footer.site .flinks{display:flex;flex-wrap:wrap;gap:8px 24px;}
  footer.site a{color:var(--link,var(--accent));font-size:var(--fs-body);}
  footer.site a:hover{color:var(--link-hover,var(--accent-hover));}

  /* /news — historia de actualizaciones, columna de lectura */
  .nv-page{max-width:680px;}
  .nv-page h1{font-size:var(--fs-display);margin:26px 0 6px;}
  /* Texto de las novedades: oscuro y de 17px (lectores mayores); las viñetas
     cuelgan fuera de la columna, así fecha, párrafo y lista comparten un borde. */
  .nv h2{font-size:var(--fs-block);margin:28px 0 8px;}
  .nv ul{margin:0;padding-left:0;display:flex;flex-direction:column;gap:10px;}
  /* En el teléfono el margen de la página es angosto: la viñeta colgada quedaba
     pegada al borde de la pantalla, así que ahí la lista entra en la columna. */
  @media (max-width:600px){.nv ul{padding-left:1.15em;}}
  .nv li,.nv p{font-size:var(--fs-body);line-height:1.55;color:var(--text);text-wrap:pretty;}
  .nv p{margin:0;}
  .nv li b,.nv p b{font-weight:600;}
  /* Meses anteriores plegados: la página corta se lee y se captura entera. */
  .nv-mes{border-top:1px solid var(--border);margin-top:22px;}
  .nv-mes:last-child{border-bottom:1px solid var(--border);}
  .nv-mes+.nv-mes{margin-top:0;}
  .nv-mes>summary{display:flex;align-items:center;gap:10px;min-height:52px;cursor:pointer;list-style:none;font-size:var(--fs-block);font-weight:600;color:var(--text);}
  .nv-mes>summary::-webkit-details-marker{display:none;}
  .nv-mes>summary::before{content:"+";width:14px;text-align:center;font-weight:600;}
  .nv-mes[open]>summary::before{content:"\\2013";}
  .nv-mes[open]{padding-bottom:18px;}
  .nv-mes .nv:first-child h2{margin-top:6px;}
  /* ---- página propia del médico (/doctor/<id>) ---- */
  .mp-hero{display:flex;align-items:center;gap:20px;margin:20px 0 6px;}
  .mp-av{flex-shrink:0;width:112px;height:112px;border-radius:50%;background:var(--bg-2) center/cover no-repeat;
    border:1px solid var(--border);box-shadow:0 0 0 3px var(--panel),0 8px 22px -14px rgba(40,30,20,.28);
    display:inline-flex;align-items:center;justify-content:center;font:650 var(--fs-display)/1 var(--font);letter-spacing:-.02em;
    padding:0;appearance:none;-webkit-appearance:none;font-family:inherit;}
  .mp-av--ph{background-color:var(--av-ph,#eef0ee);background-repeat:no-repeat;cursor:zoom-in;}
  .mp-av-img{display:block;width:100%;height:100%;border-radius:50%;object-fit:cover;}
  .mp-hgroup{min-width:0;}
  .mp-h1{margin:0;font-size:var(--fs-display);line-height:1.14;font-weight:700;letter-spacing:-.02em;text-wrap:balance;}
  .mp-demo-tag{display:inline-block;vertical-align:middle;margin-left:6px;padding:3px 9px;border-radius:6px;
    background:var(--recessed,#eef0ee);color:var(--text-3);font-size:var(--fs-body);font-weight:600;letter-spacing:.04em;
    text-transform:uppercase;}
  .mp-demo-note{margin:10px 2px 0;font-size:var(--fs-body);color:var(--text-3);line-height:1.5;}
  .mp-sub{margin:8px 0 0;font-size:var(--fs-body);color:var(--text-2);line-height:1.5;}
  .mp-sub a{color:var(--link,var(--accent));}
  .mp-sub a:hover{color:var(--link-hover,var(--accent-hover));}
  /* Enlace de texto a la página del servicio del médico: referencia, no acción
     (la única acción primaria de la pantalla es la banda de turno). */
  .mp-service{margin:30px 0 0;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);}
  .mp-service a{display:inline-flex;align-items:center;min-height:44px;}
  /* banda de turno + acción — a todo el ancho, bajo el encabezado */
  .mp-band{display:flex;align-items:center;gap:16px;flex-wrap:wrap;background:var(--accent-soft);
    border:1px solid color-mix(in oklch,var(--accent) 22%,transparent);border-radius:14px;padding:16px 18px;margin:22px 0 0;}
  .mp-band--off{background:var(--bg-2);border-color:var(--border);}
  .mp-band-ico{flex-shrink:0;width:46px;height:46px;border-radius:12px;background:var(--panel);color:var(--accent);
    display:flex;align-items:center;justify-content:center;border:1px solid color-mix(in oklch,var(--accent) 22%,transparent);}
  .mp-band--off .mp-band-ico{color:var(--text-3);border-color:var(--border-strong);}
  /* The icon and both explanatory lines are one stable row. Without a flex
     share, the text could wrap below the icon at phone widths. */
  .mp-band-txt{min-width:0;flex:1 1 0;}
  /* Sentence case, full size (hr-patient review #22, 15.11): the caps label
     read as a shout above the one action. */
  .mp-band-k{font-size:var(--fs-body);font-weight:600;color:var(--accent-hover);}
  .mp-band--off .mp-band-k{color:var(--text-3);}
  .mp-band-v{margin-top:4px;font-size:var(--fs-block);font-weight:680;letter-spacing:-.01em;color:var(--text);}
  .mp-band-sub{margin-top:5px;font-size:var(--fs-body);color:var(--text-3);line-height:1.45;}
  /* walk-in abierto ahora: mismo verde que la pastilla "ya" de los listados */
  .mp-band--open{background:#e9f7ef;border-color:#a6dcbd;}
  .mp-band--open .mp-band-ico{color:#0f8a4d;border-color:#a6dcbd;}
  .mp-band--open .mp-band-k{color:var(--text);}
  /* Hay turno = BUENA noticia, no una alerta. El pote rojo/accent hacía leer
     "Turno disponible" como un error (the product owner, 2026-07-12: "it's red, like it's an
     error"). Verde de disponibilidad, el mismo de --open y de la pastilla "ya"
     de los listados. El rojo/accent queda para lo que ES accionable: el botón. */
  .mp-band--turno{background:#e9f7ef;border-color:#a6dcbd;}
  .mp-band--turno .mp-band-ico{color:#0f8a4d;border-color:#a6dcbd;}
  .mp-band--turno .mp-band-k{color:var(--text);}
  /* tema humanrounds: la banda NO se pinta (responsable del producto, 2026-09-14: "look at the
     colors… look how Linear deals with it"). Ni el verde de disponibilidad ni
     el wash del acento: papel con un filete, rótulo en gris, y la pastilla
     negra como único elemento fuerte de la banda. El verde sigue vivo en
     el otro tema (las tres reglas de arriba) y en los ESTADOS de este tema
     (--done), pero no como decoración de un bloque entero. */
  :root[data-theme="humanrounds"] .mp-band,
  :root[data-theme="humanrounds"] .mp-band--open,
  :root[data-theme="humanrounds"] .mp-band--turno{background:var(--panel);border-color:var(--border);}
  :root[data-theme="humanrounds"] .mp-band .mp-band-ico,
  :root[data-theme="humanrounds"] .mp-band--open .mp-band-ico,
  :root[data-theme="humanrounds"] .mp-band--turno .mp-band-ico{color:var(--text-3);border-color:var(--border-strong);}
  /* Gray on paper the tile read as an empty box beside the band's title
     (demo review 2026-11-16, item 22): this theme drops it on the
     next-free-slot band, the label and the button carry it. The other
     bands keep their tile, and so does the other theme. */
  :root[data-theme="humanrounds"] .mp-band.mp-band--turno .mp-band-ico{display:none;}
  :root[data-theme="humanrounds"] .mp-band .mp-band-k,
  :root[data-theme="humanrounds"] .mp-band--open .mp-band-k,
  :root[data-theme="humanrounds"] .mp-band--turno .mp-band-k{color:var(--text);}
  .mp-band-actions{margin-left:auto;display:flex;align-items:center;gap:12px;flex-wrap:nowrap;}
  /* La FORMA sigue al tema (pastilla en humanrounds), el COLOR no: las
     variantes de abajo pintan por cercanía del turno y eso es una regla de
     producto, no de marca. */
  .mp-cta{display:inline-flex;align-items:center;justify-content:center;gap:9px;min-height:56px;
    background:var(--accent);font-size:var(--fs-body);padding:0 26px;text-align:center;text-wrap:balance;}
  /* Segunda acción de la banda. «Contar el caso» sigue siendo un enlace común
     (el estilo de enlace lo pone el tema); «otros horarios» lleva --btn, abajo. */
  .mp-more{font-size:var(--fs-body);white-space:nowrap;}
  /* "Other times" is ONE look for one action (ui review 2026-11-16): the
     patient secondary button of human-rounds.css, as on the list rows
     (.lst-more), on the doctor's band, the service's band and the offer
     page. Its height follows the primary beside it. */
  .mp-more.mp-more--btn{display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;
    min-height:56px;padding:0 20px;}
  /* variantes del CTA consistentes con los botones de los listados (responsable del producto,
     2026-07-14): tinta = sin fecha conocida; w0..w10 = el mismo color por
     lejanía que la celda del listado. */
  .mp-cta--ink{background:var(--btn-bg,var(--text));}
  /* Todos los turnos son verdes (responsable del producto, 2026-10-19): la lejanía sólo vira el
     verde del tema hacia un azul, en 11 pasos de 3 días (ver _cta_bucket). */
  .mp-cta--w0{background:var(--accent);}
  .mp-cta--w1{background:color-mix(in srgb,#2c5f9e 10%,var(--accent));}
  .mp-cta--w2{background:color-mix(in srgb,#2c5f9e 20%,var(--accent));}
  .mp-cta--w3{background:color-mix(in srgb,#2c5f9e 30%,var(--accent));}
  .mp-cta--w4{background:color-mix(in srgb,#2c5f9e 40%,var(--accent));}
  .mp-cta--w5{background:color-mix(in srgb,#2c5f9e 50%,var(--accent));}
  .mp-cta--w6{background:color-mix(in srgb,#2c5f9e 60%,var(--accent));}
  .mp-cta--w7{background:color-mix(in srgb,#2c5f9e 70%,var(--accent));}
  .mp-cta--w8{background:color-mix(in srgb,#2c5f9e 80%,var(--accent));}
  .mp-cta--w9{background:color-mix(in srgb,#2c5f9e 90%,var(--accent));}
  .mp-cta--w10{background:#2c5f9e;}
  .mp-band-note{font-size:var(--fs-body);color:var(--text-2);}
  /* etiqueta "Con orden" junto al rótulo — es un DATO, no una acción: pastilla
     chica en el texto, no un bloque del tamaño de un botón al lado del CTA. */
  .mp-band-badge{display:inline-flex;align-items:center;margin-left:8px;padding:1px 8px;border-radius:7px;
    background:#f4ecd8;color:#7a5a12;border:1px solid #e6d6a8;font:700 var(--fs-body) var(--font);
    letter-spacing:.02em;text-transform:none;white-space:nowrap;vertical-align:middle;}
  /* "Cuándo atiende" (2026-11-16): one card per center, under it only the
     days the doctor works, one line per set of hours, today in bold. With
     several services each one heads its lines: above them on a phone,
     beside them where both fit (flex-wrap decides, no breakpoint). */
  .mp-agenda{margin-top:30px;}
  .mp-agenda-h{margin:0 0 12px;font-size:var(--fs-body);font-weight:650;letter-spacing:-.01em;color:var(--text);}
  .mp-ag-groups{display:grid;gap:14px;}
  .mp-ag-group{background:var(--panel);border:1px solid var(--border);border-radius:13px;padding:14px 18px 16px;}
  .mp-ag-center{margin:0;font-size:var(--fs-body);font-weight:650;line-height:1.35;}
  .mp-ag-center a,.mp-ag-office a{color:var(--link,var(--accent));}
  .mp-ag-center a:hover,.mp-ag-office a:hover{color:var(--link-hover,var(--accent-hover));}
  .mp-ag-svc{margin-top:8px;}
  .mp-ag-svc--named{margin-top:12px;display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 24px;}
  .mp-ag-office{flex:0 1 18rem;font-size:var(--fs-body);font-weight:500;line-height:1.45;color:var(--text);}
  .mp-ag-week{flex:1 1 17rem;display:grid;gap:2px;}
  .mp-ag-l{font-size:var(--fs-body);line-height:1.45;color:var(--text);}
  .mp-ag-h{font-variant-numeric:tabular-nums;white-space:nowrap;}
  .mp-ag-hoy{font-weight:700;}
  /* A phone's full-width button keeps 16px inside its rounded ends, and a
     long date wraps onto a second centred line instead of running into them
     (ui review 2026-11-16). */
  @media(max-width:600px){
    .mp-band-actions .mp-cta{padding:10px 16px;}
  }
  .mp-when-s{display:none;}
  @media(max-width:600px){.mp-when-l{display:none;}.mp-when-s{display:inline;}}
  /* The bare date only where the label would wrap beside the more-times
     button (_BAND_FIT_JS, 2026-11-18). */
  .mp-when-b{display:none;}
  .mp-cta--bare>span:not(.mp-when-b){display:none;}
  .mp-cta--bare>.mp-when-b{display:inline;}
  /* and where even that wraps (320px, Ukrainian at 390), both buttons give up
     some of their padding before the date breaks; on a phone the date also
     takes 16px and the card its right padding, its left edge stays */
  .mp-band--tight .mp-cta{padding-left:8px;padding-right:8px;}
  .mp-band--tight .mp-more.mp-more--btn{padding-left:10px;padding-right:10px;}
  @media(max-width:600px){
    .mp-band--tight .mp-cta{font-size:var(--fs-body);}
    .mp-band.mp-band--snug{padding-right:10px;}
  }
  /* dónde atiende: centro + dirección + teléfono + horario, juntos y a la vista */
  /* address, phone, room: key data in full ink; only the labels (.ci-k) stay gray (hr-patient r2 #3) */
  .mp-lugar{margin-top:30px;display:flex;flex-direction:column;gap:4px;font-size:var(--fs-body);color:var(--text);line-height:1.35;}
  .mp-lugar-c{display:flex;flex-direction:column;gap:4px;}
  .mp-lugar-c + .mp-lugar-c{margin-top:14px;}
  .mp-lugar-h{margin:0 0 4px;font-size:var(--fs-body);font-weight:650;letter-spacing:-.01em;color:var(--text);}
  .mp-lugar-h a{color:var(--link,var(--accent));}
  .mp-lugar-h a:hover{color:var(--link-hover,var(--accent-hover));}
  .mp-lugar .ci{font-size:var(--fs-body);font-weight:400;color:var(--text);}
  .mp-lugar .ci-k{min-width:auto;margin-right:12px;font:400 var(--fs-body) var(--font);color:var(--text);}
  .ci-ico{display:inline-flex;align-items:center;gap:6px;}
  .ci-ico svg,.ci-ico img{flex-shrink:0;width:14px;height:14px;opacity:.75;}
  /* sd-ref: párrafo de UN solo link, reusado por las pantallas de bloqueo/
     redirect de la entrevista previa (appointment_offer.py, interview_patient.py,
     entrevista.js) — "Mis solicitudes" / "Ver mi solicitud". */
  .sd-ref{margin-top:38px;font-size:var(--fs-body);color:var(--text-2);line-height:1.6;}
  .sd-ref a{color:var(--link,var(--accent));}
  .sd-ref a:hover{color:var(--link-hover,var(--accent-hover));}
  @media(max-width:600px){
    .wrap{padding:18px 16px 60px;}
    .wrap--focus{padding-top:10px;}
    .h1{font-size:var(--fs-display);}
    .wz-up-h{font-size:var(--fs-body);}
    .wrap>.h1:first-child,.wrap>.sec:first-child>h1:first-child{margin-top:2px;}
    /* `.h1.h1--focus`, the same weight as the 38px desktop rule: with the bare
       class the desktop size won on the phone too (2026-11-10). */
    .h1.h1--focus{font-size:var(--fs-display);line-height:1.14;margin-bottom:6px;}
    .svc-crumb{font-size:var(--fs-body);margin-top:8px;}
    .svc-sub{font-size:var(--fs-block);}
    .mp-hero{gap:15px;}
    .mp-av{width:88px;height:88px;font-size:var(--fs-display);}
    .mp-h1{font-size:var(--fs-display);}
    /* mobile: UN botón lleno (el primer turno) que toma el ancho que queda y,
       en la MISMA fila, el botón con borde de otros horarios (the product
       owner, 2026-11-18: «no pongas los botones en 2 renglones»; replaces
       2026-11-16's stack). No dos botones del mismo peso: el segundo no se
       estira ni lleva color (contraparte técnica, 19/10: «feos botones en
       dos»). */
    .mp-band-actions{margin-left:0;width:100%;gap:var(--space-1);}
    .mp-band-actions .mp-cta{flex:1 1 auto;min-width:0;}
    .mp-band-actions .mp-more{flex:none;white-space:nowrap;align-self:center;padding:10px 4px;}
    .mp-more.mp-more--btn{min-height:48px;padding:0 20px;}
  }
"""

# The band's time button beside «Más horarios»: when its label would take a
# second line (a 320px phone, a long language), the button shows the bare
# date instead (`.mp-cta--bare`, `site_studies._book_label_html`), and if that
# still wraps both buttons of the band take less padding (`.mp-band--tight`)
# and, on a phone, the date 16px and the band's card 8px less right padding
# (`.mp-band--snug` on the card, set here, not by `:has`, which a phone older
# than Chrome 105 or Safari 15.4 drops). A 320px phone in the evening needs all
# of it: the bare date for tomorrow at 07:00 is 120px wide in Manrope 17px,
# against the 101px the button padding alone left (full CI of package 5,
# 2026-11-18). The card's left edge does not move, so the band stays on the
# page's left edge.
# Only a button beside «Más horarios» (the offer page's lone button keeps its
# verb). Measured with the full label on, again whenever the band's width
# changes (the chat panel narrows the page with no window resize) and once
# the web font is in.
_BAND_FIT_JS = """
(function(){
  function wraps(a){
    var cs = getComputedStyle(a);
    var lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.25;
    var r = document.createRange();
    r.selectNodeContents(a);
    return r.getBoundingClientRect().height > lh * 1.5 || a.scrollWidth > a.clientWidth + 1;
  }
  function fit(band){
    var a = band.querySelector(":scope>.mp-cta");
    if (!a || !a.querySelector(".mp-when-b")) return;
    var card = cardOf(band);
    a.classList.remove("mp-cta--bare");
    band.classList.remove("mp-band--tight");
    card.classList.remove("mp-band--snug");
    if (!wraps(a)) return;
    a.classList.add("mp-cta--bare");
    if (!wraps(a)) return;
    band.classList.add("mp-band--tight");
    card.classList.add("mp-band--snug");
  }
  function cardOf(band){ return (band.closest && band.closest(".mp-band")) || band.parentNode; }
  var bands = Array.prototype.slice.call(document.querySelectorAll(".mp-band-actions"));
  function all(){ bands.forEach(fit); }
  all();
  if (window.ResizeObserver) {
    // the band's card, by its border box: that width follows the page, not
    // the label it holds nor the padding the fit gives it. The fit runs on
    // the next frame, never inside the delivery: a label that rewraps changes
    // the card's height, the browser's "ResizeObserver loop" error
    var cards = bands.map(cardOf);
    var widths = [], due = [], frame = 0;
    var next = window.requestAnimationFrame || function(f){ return setTimeout(f, 16); };
    var ro = new ResizeObserver(function(entries){
      entries.forEach(function(e){
        var i = cards.indexOf(e.target);
        var bb = e.borderBoxSize && e.borderBoxSize[0];
        var w = Math.round(bb ? bb.inlineSize : e.target.getBoundingClientRect().width);
        if (i < 0 || widths[i] === w) return;
        widths[i] = w;
        if (due.indexOf(i) < 0) due.push(i);
      });
      if (!due.length || frame) return;
      frame = next(function(){
        frame = 0;
        var now = due;
        due = [];
        now.forEach(function(i){ fit(bands[i]); });
      });
    });
    cards.forEach(function(c){ ro.observe(c, {box: "border-box"}); });
  } else {
    window.addEventListener("resize", all);
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(all);
})();
"""

# The list pair's fit (time + «Más horarios» on one row, the bare date where
# the verb would not fit) is ONE block of static/platform/listing.mjs, between
# its pair-fit markers: inlined here into a page whose server markup already
# holds a pair, so the row fits before the module arrives; the module runs the
# same block for the rows it draws (one run per page).
_PAIR_FIT_START, _PAIR_FIT_END = "// pair-fit:start", "// pair-fit:end"
_pair_fit_cache = []


def _pair_fit_js():
    if not _pair_fit_cache:
        path = os.path.join(paths.PROJECT_ROOT, "static", "platform", "listing.mjs")
        with open(path, encoding="utf-8") as f:
            src = f.read()
        _pair_fit_cache.append(src[src.index(_PAIR_FIT_START):src.index(_PAIR_FIT_END)])
    return _pair_fit_cache[0]


def _site_footer():
    """Render the one shared Jinja footer with legacy shell whitespace.

    The dynamic shell historically interpolated a triple-quoted fragment,
    whose leading and trailing newlines are observable in golden HTML.  The
    shared partial deliberately owns markup only; this wrapper owns that old
    shell boundary so public Jinja pages and dynamic pages have one source
    without changing their bytes.
    """
    return "\n" + jinja_env.render("_site_footer.html")


def _chat_bootstrap():
    """Render the one shared Jinja bootstrap for the native chat widget."""
    return jinja_env.render("_chat_bootstrap.html")


def _booking_launcher_anchor():
    """The empty slot the chat launcher moves into on a phone; without a chat
    (no AI key) it would only leave a 72px hole under the form."""
    from app.ai import ai_health
    if not ai_health.configured():
        return ""
    return '<div id="stzc-booking-launcher-anchor" class="stzc-booking-launcher-anchor"></div>'


# Only on a page that draws the block (in <head>, via head_extra): _PAGE_CSS
# ships on every page. Typography of the home page's «Explorar el sitio»
# navigation (.browse h2 / .browse a), not a 13.5px label (the product owner's review of
# PR 55, 2026-10-15: readable text).
_INFO_RELATED_CSS = (".info-related{margin:32px 0 0;}"
                     ".info-related h2{margin:0 0 12px;font-size:var(--fs-block);line-height:1.3;font-weight:650;letter-spacing:-.01em;}"
                     ".info-related .info-list{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:0 24px;}"
                     ".info-related .info-list a{display:inline-flex;align-items:center;min-height:44px;font-size:var(--fs-body);line-height:1.4;color:var(--link,var(--accent));}"
                     ".info-related .info-list a:hover{color:var(--link-hover,var(--accent-hover));}")


def _info_related_html(path):
    """«Guías relacionadas»: the pack's informational pages this page sends its
    reader to next (sitio.json "info_related", labels from "info_links") —
    e.g. a vacunatorio's service page to /vacunacion. Empty when the pack
    names none for this path."""
    rows = site_identity.info_related(path)
    if not rows:
        return ""
    title = site_base._esc(i18n.t_or("page.info_related", "Guías relacionadas", i18n.active()))
    links = "".join(f'<li><a href="{site_base._esc(r["href"])}">{site_base._esc(r["label"])}</a></li>' for r in rows)
    return (f'\n<nav class="info-related" aria-label="{title}">'
            f'<h2>{title}</h2><ul class="info-list">{links}</ul></nav>\n')


def _closed_days_attr():
    """` data-closed-days="2026-11-23 …"`: the site holidays from today on,
    which hours.mjs reads so a walk-in sign the browser redraws closes on them
    exactly as the server-drawn one does (site_listing_render.walkin_state).
    Empty without any, so a site with no holidays serves the same bytes."""
    from app.patient_web import site_listing_render
    today = site_base._today_art().isoformat()
    days = sorted(d for d in site_listing_render.closed_days() if d >= today)
    return f' data-closed-days="{" ".join(days)}"' if days else ""


def _shell(title, section, body, desc="", chrome="full", contacto="",
           canonical=None, index=True, head_extra="", body_class=""):
    # chrome="focus": stepped wizard (wizard-design, 2026-07-10) — each step
    # carries ONLY the process context + what that step needs in the body.
    # Header and footer are the same as the site's; `contacto` sits right
    # before the shared footer's divider.
    #
    # chrome="chat" (2026-08-01): the pre-consult interview (modules/intake/)
    # is the only user of this today. It ships the site's OWN header and
    # footer — on a computer the conversation is a page of this site, in a
    # normal-width column, not a browser-wide app screen (the product owner, 2026-08-01:
    # "don't make the chat so wide, open it on the site — we already have all
    # HTML and design for it"). On a phone it goes back to being the whole
    # screen, and that is decided by WIDTH in entrevista.css, not here: one
    # markup, one design, two widths.
    # What never ships on this page is the floating booking assistant
    # (static/platform/chat-widget.mjs via templates/_chat_bootstrap.html) —
    # two chat surfaces stacked on one screen would confuse
    # a patient. `body_class` lets the caller pin `<body>` to 100dvh with no
    # page-level scroll on the phone (the messages pane is the only scroller).
    # The language is the request's, resolved once by routing.dispatch() —
    # `_shell()` never sees a handler (~20 call sites across five modules
    # build pages without one). Before 2026-08-04 every page built here was
    # hardcoded `<html lang="es">` with the demo bar's switcher turned off,
    # so a visitor who switched to English on the home page lost both the
    # language and the switcher itself the moment they opened a service, a
    # center or the wizard (the product owner: "the demo header isn't consistent across
    # the site — sometimes it has the language switcher, sometimes it
    # doesn't"). One resolution, every page.
    #
    # The page column is a <main> landmark (F02/F03, QA 2026-09-10): the home
    # template already wraps its column in <main class="wrap"> — every page
    # built here ships the same landmark, footer included, exactly like home.
    # No caller passes a body that already contains <main> (checked 2026-09-10),
    # so this can't duplicate the landmark anywhere.
    lang = i18n.active()
    # Tier 4 slice 6 (static_fingerprint.py): computed once, reused across
    # the three chrome variants below — same fingerprinted URL every time
    # within a single request, no reason to hash the same file three times.
    nav_js = static_fingerprint.url("platform/nav.mjs")
    chat_js = _chat_bootstrap()
    # The bar's brand ships in the HTML: the first paint never shows an empty band.
    # One theme read per response: the brand and data-theme never disagree.
    tid = theme.current()
    brand = theme.nav_brand_html(tid)
    hatch = f'\n  <p class="wizard-help">{contacto}</p>\n' if contacto else ""
    if chrome == "focus":
        # The product owner 2026-07-17: the wizard carries the site's standard bar (nav +
        # logo) — same as the rest of the pages. Chat also stays: opening it
        # compresses the wizard just like any public page.
        header = (f'<header id="stznav" data-section="{section}">{brand}</header>'
                  f'<script type="module" src="{nav_js}"></script>'
                  f'{chat_js}')
        wrap_cls = "wrap wrap--focus"
        footer = hatch + _site_footer()
    elif chrome == "chat":
        header = (f'<header id="stznav" data-section="{section}">{brand}</header>'
                  f'<script type="module" src="{nav_js}"></script>')
        wrap_cls = "wrap wrap--chat"
        footer = _site_footer()
    else:
        header = (f'<header id="stznav" data-section="{section}">{brand}</header>'
                  f'<script type="module" src="{nav_js}"></script>'
                  f'{chat_js}')
        wrap_cls = "wrap"
        footer = hatch + _site_footer()
    related = _info_related_html(canonical) if chrome == "full" and canonical else ""
    if related:
        body = body + related
        head_extra = head_extra + f"\n<style>{_INFO_RELATED_CSS}</style>"
    body_attr = f' class="{body_class}"' if body_class else ""
    if 'class="mp-when-b"' in body:
        footer = footer + f"\n<script>{_BAND_FIT_JS}</script>"
    if 'class="lst-timecell"' in body and " data-bare=" in body:
        footer = footer + f"\n<script>{_pair_fit_js()}</script>"
    document = f"""<!DOCTYPE html>
<html lang="{lang}" data-theme="{tid}"{_closed_days_attr()}>
<head>{theme._branding_style()}
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{theme.favicon()}
{seo.head(title, desc, path=canonical, index=index)}
{theme.fonts()}{head_extra}
<link rel="stylesheet" href="{static_fingerprint.url('human-rounds.css')}">
<style>{_PAGE_CSS}</style>
{i18n.bootstrap_script(lang=lang)}
{static_fingerprint.manifest_script()}
</head>
<body{body_attr}>
{header}
<main class="{wrap_cls}">
{body}
{footer}
</main>
</body>
</html>"""
    from app.ops import demo_installation
    return demo_installation.inject_html(
        document, "public", lang=lang, switchable=True).encode("utf-8")


def _account_or_renaper(current_user, next_path):
    """Where an auth-needed patient page should send an anonymous visitor
    (2026-08-03): straight into RENAPER when that's the site's live login
    method (accounts.auth_redirect_target — None for password-mode
    installations, or when there's already a session), else `next_path`
    itself, same as before. Used by /my-requests and /request/<id> so an
    email link never stops on the account page's login/register form first."""
    try:
        from app.cuentas import accounts
        destino = accounts.auth_redirect_target(current_user, next_path)
        if destino:
            return destino
    except Exception:  # noqa: BLE001 — never break the redirect over this
        pass
    return next_path


def portal_off_features():
    """The patient-login features this installation's identity portal turned
    off, as the marker flags of `site_news` («own_signup», «assistant_link»).
    Read from the installation environment; the shell owns the site's login
    method, so the pages above it ask here instead of importing `cuentas`."""
    from app.cuentas import portal_identity
    off = set()
    if portal_identity.patient_login_enabled():
        off.add("own_signup")
    if portal_identity.municipal_patient_login():
        off.add("assistant_link")
    return off


_CAL_ICON = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
             '<rect x="3.5" y="5" width="17" height="15" rx="2.4"></rect>'
             '<line x1="3.5" y1="9.5" x2="20.5" y2="9.5"></line>'
             '<line x1="8" y1="3" x2="8" y2="6.5"></line><line x1="16" y1="3" x2="16" y2="6.5"></line></svg>')
_ARROW_ICON = ('<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
               'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
               '<line x1="5" y1="12" x2="18" y2="12"></line><polyline points="12 6 18 12 12 18"></polyline></svg>')
# map pin — marks the address as "this opens Google Maps" with no need for
# the word "Dirección" (the product owner, 2026-07-11: the label is obvious, drop it).
_PIN_ICON = ('<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
             'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="M21 10c0 6.5-9 12-9 12s-9-5.5-9-12a9 9 0 0 1 18 0z"></path>'
             '<circle cx="12" cy="10" r="3"></circle></svg>')
_PHONE_ICON = ('<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
               'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">'
               '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1'
               '-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9'
               '.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c'
               '.9.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z"></path></svg>')
# clock for the walk-in opening band (same strokes as _CAL_ICON, no appointment).
_CLOCK_ICON_LG = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
               'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
               '<circle cx="12" cy="12" r="8.5"></circle><path d="M12 7.5v4.8l3.2 1.9"></path></svg>')
