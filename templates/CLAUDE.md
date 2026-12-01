# Convenciones de interfaz (plantillas)

Se carga al trabajar en `templates/`. Las reglas generales (sin scroll, filtros en la dirección, números en español) están en
el `CLAUDE.md` de la raíz; los conceptos de dominio, en `app/CLAUDE.md`; el detalle de cada pantalla, en `docs/pantallas/`.

## `base.html` (partido en `_base/`)
`base.html` es el esqueleto: `<head>`, los `{% block %}` y los includes. Las piezas:
- **`_base/js_helpers.html`:** helpers JS comunes.
  - `fmtNum`, `urlState`, `chgPill`, `stalePill`, `extTag`, `extEur`, `sessionLabel`;
  - `rowsPerPage`/`pageOverflowRows`, `fitScroll`, `fitChartHeight`.
- **`_base/estilos.html`:** estilos comunes (píldoras, `ext-tag`, `ext-eur`, `eur-open`, globos de color…).
- **`_base/menu.html`:** la barra lateral. `_path` se define en `base.html`.
- **`_base/notificaciones.html`:** el panel de la campana.
- **`_base/js/avisos.html`:**
  - leído / no leído (`markNotificationsRead`), globos, campana y radar;
  - la cifra del día de la cartera (`/api/portfolio/day`, con `portfolio_day()`, la misma cuenta que la tarjeta
    «Mi Cartera»).
- **`_base/js/buscador_y_varios.html`:** buscador, modo oscuro, `showToast`, aviso de consumo de IA y pestañas.
  - Otro campo de empresa con el mismo buscador (nombre o ticker): `<input id="x" data-ticker-search="#xSug">` y su
    `<div id="xSug" class="search-suggestions">` dentro de un `.suggestions-container`. Elegir rellena el ticker sin
    enviar el formulario.
- **`_base/ventanas.html`:** las ventanas de noticias de la semana y del calendario.
- **En `base.html`:** el acceso «Inicio», la barra de búsqueda, el «+» de nueva operación (en la Cartera abre
  `#addOpModal`; desde otra pantalla, `/portfolio?nueva=1`) y el globo de color del pre/post-market (`[data-ext-tip]`).
- **Macros comunes:** en `_ui_macros.html` (`chg_pill`, `stale_pill`, `ext_tag`, `ext_title`, `ext_eur`) y
  `_notices.html`.

## Mercado aún sin abrir (formato estándar)
- **La píldora de la variación del día** (`chg_pill`/`chgPill`, `.chg-pill`) no lleva fondo: solo la cifra en verde o rojo, en negrita desde ±2 % (destacado sutil). Un solo estilo en `_base/estilos.html`; no hacer parches por pantalla.
- **Qué se enseña:** la variación de la última sesión, con `stale_pill` (en JS, `stalePill`).
  - Mismo color que `chg_pill`, pero apagado, con borde discontinuo, sin icono (la luna con estrellas es solo el post-market); el día, en el título (sin «ayer»/«vie» en la píldora).
  - En columnas estrechas (Contable, Seguimiento, Base de datos), `day=false`.
- **No cuenta en las cifras de hoy** (€ del día, totales).
- **Al ordenar por la variación del día:** todos juntos, por la cifra de la píldora (la de hoy o la de su última
  sesión), sin mandar al final lo que no ha abierto. Separan hoy / sin abrir la Actividad del día y la Base de datos
  (Var. % del día: primero lo que ha abierto, debajo su última sesión; cada grupo, por su cifra).

## Pre-market / post-market (EE. UU.)
- **En las tablas, la píldora es siempre la última sesión** (todas las filas, de EE. UU. o no): las mañanas antes de
  que abra EE. UU. no se mezclan precios de hoy y de ayer en la misma columna. Precio, cambio y orden, también de la sesión.
- **El pre/post-market (solo EE. UU.):**
  - **Watchlist, Base de datos y Listas:** en su columna «Pre» / «Post» (`ext_col_th`, `ext_col`), justo detrás de la
    variación; se puede ordenar por ella. Usa `ext_live`: el pre-market hasta que abre y el post-market desde el cierre
    (también el de hoy), uno u otro según la hora. Va siempre en el HTML (no cambian los índices de las columnas), oculta
    (`d-none`) si ninguna fila tiene dato (p. ej. durante la sesión de EE. UU.).
  - **Cartera (Contable):** también en su columna «Pre/Post», tras «Hoy %» (`ext_col_th`/`ext_col`).
  - **Seguimiento y Tesis:** al lado de la píldora, a la izquierda (`stale_pill(ext=…)`).
  - En la Actividad del día, el post-market solo sale desde ±2,5 % (`EXT_POST_NOTABLE_PCT`; por debajo, ni luna ni globo; el pre-market, desde ±1 %) y enseña su %, en color y justo debajo de la luna (`.mv-post-pct`, en `mover_ext`; casi no ensancha la columna de iconos).
  - Formato (`ext_tag`/`extTag`): icono (amanecer = pre-market, luna con estrellas = post-market) y el %, pequeño y en
    cursiva (fuera de horario, como `ext-eur`); en la
    columna, solo la cifra (`bare`, siempre con el color del signo; negrita desde ±3 %) y el icono en la cabecera. Sale
    desde ±1 % (`EXT_MIN_PCT`); en gris y, desde ±3 % (`EXT_STRONG_PCT`), en color y negrita (en la columna, siempre en color). Precio y hora, en el globo
    (`data-ext-tip`/`data-ext-tone`). La píldora de cerrado no lleva icono: la luna con estrellas es solo el post-market.
- **En la Actividad del día** (un ranking de lo que se mueve hoy), aparte: el pre-market de ±1 % o más tiene su propia fila
  (`lead_copy`, `EXT_BIG_PCT`, modos hoy / sin abrir), atenuada: enseña el último cierre (precio y sesión, en gris) y el
  pre-market va a la derecha, junto al icono, con su % debajo (`.mv-post-pct`, como el post-market); el globo, en toda la
  fila (`ext_title`); en Objetivo, el reloj gris marca lo que no ha abierto sin dato. Ver `docs/pantallas/portada.md`.
- **En la ficha:** siempre el dato completo junto al precio.
- **En Cartera:** Var. día € con el horario extendido; ver `docs/pantallas/cartera.md`.
- **De dónde sale:**
  - `refresh_extended_prices` usa `Ticker.history` con `prepost`, valor a valor. **No** `yf.download`, que no aguanta dos
    descargas a la vez.
  - Corre en segundo plano tras cada carga de precios, como mucho cada 4 min, en el pre-market y el post-market
    (`_wants_ext`); fuera de esas horas, solo una vez por sesión.
  - Lo guarda en `INDEX_CACHE[t]['ext']`. Una sola ventana para todo (`ext_live`): el post-market vale hasta el
    pre-market siguiente, también el fin de semana. Se lee con `ext_quote(t)` (global de Jinja; solo si no ha abierto hoy) o con
    `ext_day(t)` (la cartera).
- **No cuenta en las cifras de hoy.**

## Otros formatos
- **Precios sin decimales** en monedas sin céntimos (yen, won…: `NO_CENTS`, `price_decimals()`): 81.230 ¥. Hecho en la
  Actividad del día, Watchlist y Listas (campo `dec`).
- **Filtros en la dirección:** hechos en Watchlist, Actividad del día y Base de datos (pestaña, búsqueda, filtros, nota,
  orden y periodo). Ojo: leer la dirección al cargar ANTES del primer filtrado (el arranque guarda su estado y la pisaría).

## Plantillas grandes partidas
- La ficha (`ticker.html`) está partida en `_ficha/`, la Cartera (`portfolio.html`) en `_cartera/` y `base.html` en `_base/`, con `{% include %}`.
- Un `{% set %}` dentro de un include no se ve fuera de él. Lo que comparten varias piezas va en la plantilla principal.
- Los `{% block %}` no pueden ir dentro de un include: se quedan en la plantilla principal.
- Para una macro que se usa en varias piezas: `{% from … import … with context %}`.
- Al partir otra plantilla, comprobar que el HTML que sale es el mismo: comparar con `diff -w -B` el de antes y el de
  después, renderizados uno detrás de otro.
