# Portada (Mercado + Centro de mando)

Una sola vista, sin pestañas. `/mercado` y `/` (`/centro` lleva aquí).

## Qué se ve
- Arriba, la cinta de índices.
- La parte de arriba ocupa el 36 % del alto (`sizeHome`; lo que no cabe en la Agenda va en «+N más»), con tres bloques:
  - **Mi Cartera:** el valor total y, debajo, el resultado de Hoy / 7 d / 30 d / YTD / 1 A / Máx (importe apagado y % en
    negrita, sin «hoy»: lo dice el selector); a la derecha de las dos líneas, la minigráfica (valor por participación del
    Rendimiento, `portfolio_since_start`; recorta el periodo elegido; en «Hoy» no sale: no hay datos del día). **Alto fijo**
    (no cambia al cambiar de periodo): debajo hay una fila de 24 px (`#mcSub`) con, a la izquierda, las 2 que más suben y las 2 que más bajan (`MOVERS_TOP`), en una sola línea, sin flechas (el color dice cuáles suben y cuáles bajan); que
    (solo «Hoy») o el índice (los demás), y a la derecha el pre/post-market (solo «Hoy»). La «sesión» está en el globo
    de «Valor total»; arriba a la derecha, «N posiciones» abre la ventana con todas (`#portfolioModal`). Resultado del periodo frente al índice, con su propio selector (`/api/centro/pulso` → `periods`; «Máx» = «Desde el inicio» de
    Cartera, del Rendimiento, con lo ganado en € sin contar aportaciones). Debajo, en gris, el contexto: plusvalía de
    las posiciones abiertas y liquidez del bróker (`portfolio_day()` → `invested`, `cash_service`). Las 2 que más suben y las 2 que más bajan
    son `movers` (solo las ya abiertas), en cursiva con su color. Luego, avisos, resultados y cobro (solo dividendos a 30 días; si hay varios, desplegable con quién paga cada uno); «N noticias esta semana», que abre una ventana centrada
    `#newsModal` con `/api/noticias/semana`. En «Hoy», si hay pre/post-market de EE. UU., a la derecha de la fila va el «hoy» ya sumado con
    él, discreto y con su icono (`portfolio_day()` → `ext`, la misma cuenta que debajo del Valor actual de Cartera).
  - **Bandeja de hoy, resumida** (26/10/2026): dentro de cada grupo, una línea por subtipo (`bandeja_subs` /
    `bandeja_compact` en `portada_views.py`: en el día, en 5 sesiones, lejos del máximo, máximo o mínimo de 52 s, pasa a
    barata o a ganga…) con las empresas en fila y solo su cifra (%, CAGR), siempre en línea (también si hay una sola).
    Primero ▼ lo que baja y, en otra línea, ▲ lo que sube, cada lado de mayor a menor; sin destacar ninguna (ni cartera ni σ: el
    usuario lo prefiere tranquilo; lo suyo, con el filtro «Cartera»). Lo que ya no se cumple, al final de su lado y algo
    apagado. Las flechas y los «·» los pone el JS tras filtrar lo de hoy. La frase completa, en el globo y en el detalle;
    las acciones (abrir, leído, ✕), flotando al pasar el ratón.
  - **Bandeja de hoy:** el nombre de la empresa sale en línea junto a los códigos numéricos (Asia: `214150 CLASSYS Inc.`), en el globo de todas y arriba del detalle desplegado. Solo lo de hoy (también las señales de precio de hoy que ya no se cumplen), por grupos y con enlaces
    a Avisos. Pulsar una línea despliega el detalle y la marca leída; su → abre directamente lo que avisa (también la
    marca leída). Su ✕ solo la quita de la bandeja de hoy, por grupo y empresa, guardado en la BBDD (`settings["bandeja_hidden"]`,
    `/api/portada/bandeja/quitar`).
    Leído a la vista: «✓ Todo leído» junto al contador (solo lo que se ve con el filtro) y, en el detalle desplegado,
    «Marcar como no leído» / «Quitar de hoy».
    - **«Hoy presentan»** (`results_today` en `portada_views.py`): arriba de la Bandeja, solo los días con resultados,
      un mensaje (no un aviso: ni leído ni ✕) con las empresas en cartera (negrita) y las que sigues (favoritas, en
      seguimiento, watchlist o con tesis), agrupadas por momento: antes de abrir, en sesión, tras el cierre (con la hora
      de Madrid si Yahoo la da fiable) y sin hora. Mismas fechas que la Agenda, solo de lo ya guardado (`market_cache.peek`):
      no descarga nada. Cada nombre lleva a su tesis o a su ficha. Al día siguiente no se repite: ya salta el aviso
      «Resultados publicados… sin revisar».
  - **Agenda** como plan, en pestañas sin scroll:
    - «Esta semana»: día a día, de hoy al domingo (semana natural, `agenda_service.calendar_week`). Lo ya pasado desde el
      lunes (quién presentó, con la sorpresa del BPA, y qué se cobró) va resumido y apagado junto al título de cada bloque
      (`agenda_service.week_done`).
    - «Próxima»: igual, la semana que viene de lunes a domingo; en el globo de la pestaña, cuántas presentan resultados.
    - «30 días»: una línea por semana («Esta semana», «La próxima», «En 2 semanas»…, con las fechas al pasar el ratón;
      `agenda_weeks`), con «+N más» que despliega todas al pasar el ratón.
    - Tu cartera y lo que sigues, por separado.
      - «Lo que sigues» = Tier 1, 2 y 3, watchlist y con tesis. Dentro de cada día (y en «30 días», las primeras de cada
        semana) va primero el Tier 1 (`rank` en `other_agenda`); Tier 2, Tier 3 y el resto, sin distinguir. Formato: tu
        cartera en negrita azul; Tier 1 en seminegrita; el resto, en gris.
      - Cada empresa lleva su globo (`tk_info`), corto: el nombre y la hora de Madrid (el momento ya lo dice el icono); en
        los cobros, el importe. La fila no lleva un globo con todo junto.
      - Si las empresas de un día no caben en su línea, las últimas se esconden y van en «+N». Al pasar el ratón o al
        pulsarlo (se cierra al pulsar fuera) abre un desplegable con el formato de la agenda: una fila por empresa con el
        icono de cuándo, el ticker con su formato, el nombre y la hora (o el importe) (`.ap-tk` con `data-kind`,
        `data-name` y `data-when` en `_portada_agenda.html`; `fitAgendaPlan`).
    - **Sin recortes ni scroll:** la tarjeta tiene alto fijo; si las filas no caben, `fitAgendaPlan` (`index.html`) esconde las últimas del bloque más largo y las recoge en una línea «+N días más» (o «semanas»), con el detalle al pasar el ratón. Se recalcula al cambiar de pestaña, al redimensionar y al cargar la agenda.
    - **Hora de los resultados:** junto a cada empresa, amanecer = antes de la apertura, luna = tras el cierre y reloj =
      en sesión (la hora de Sevilla, en el globo y en «Esta semana»). Dentro de un día, primero las de antes de abrir.
      Sale de yfinance (`release_time`) y solo para EE. UU. con fecha a ≤ 45 días; si no es fiable, no se enseña.
      Yahoo fija la hora con el horario (verano/invierno) del día en que se mira: si el cambio de hora de EE. UU. cae antes
      de la fecha, `release_time` la corrige (si no, un «tras el cierre» de las 16:00 salía 15:00 «en sesión»).
    - **Fechas que faltan:** `results_calendar` no llama a la IA por su cuenta. Si hay 3 o más (cartera y favoritas) sin
      fecha y con su ciclo trimestral ya cerca (75 días desde la última presentación), la cabecera enseña «N fechas»:
      una sola consulta a Gemini con búsqueda para todas (`POST /api/agenda/fechas`). Las no halladas no se repiten
      hasta 45 días después.
    - **Lo ya publicado de esas fechas** (`results_calendar.published`; al buscar la siguiente, la pasada se guarda en
      `past`): cuenta para el aviso «Resultados publicados sin revisar» igual que lo que registra Yahoo. Así salta también
      con las empresas que publican solo ventas (Hermès en abril y octubre), que Yahoo no apunta porque no traen BPA.
- Abajo, la **Actividad del día**, que llena el resto.

## Cómo se carga
Vistas en `portada_views.py`. Cada bloque por su cuenta:
- `/portada/bandeja`: avisos ya guardados (~0,3 s).
- `/portada/agenda`.
- `/api/centro/pulso`: Mi Cartera.
- `/mercado/centro`: sincroniza los avisos en segundo plano; al terminar se refresca la Bandeja. También lo pide Avisos.

## Actividad del día
- **Filas en dos líneas, al estilo de las apps de bróker** (30/10/2026, a prueba): a la izquierda el nombre de la empresa y
  debajo, en gris, el ticker (`mover_name`); a la derecha el precio y debajo la variación (`mover_quote`), con color solo
  en la variación. Nombre sin la forma jurídica final (`short_name` en `templates.py`: Limited, Inc., Corporation, S.A., AB (publ), AG, KGaA, Holding(s)…; el completo, en el globo) y un diccionario de excepciones por ticker (`NOMBRES_CORTOS`, vacío a propósito: bastan las reglas; Hermès sale «Hermès International») y a todo el ancho que sobre. Sin código de bolsa (no se guarda). Búsqueda de la lupa: sigue leyendo `.company-name`.
- **Filtros por sesión y por país** (en la cabecera de la sección, antes del filtro de estados):
  - **Sesión:** `Todos · 🌎 América · 🌍 Europa · 🌏 Asia-Pacífico`, cada uno con cuántas empresas hay (únicas, con el filtro de
    estados puesto). América = EE. UU., Canadá, México y Latinoamérica; Europa = continental, Reino Unido y nórdicos;
    Asia-Pacífico = Asia, Australia y Nueva Zelanda (`MARKET_SESSION` en `market_views.py`; `data-session` en cada fila).
  - **País:** desplegable `País ▾` con multiselección, bandera, nombre y recuento, ordenado por tamaño. Al abrirlo, el foco
    está en un buscador de texto (sin tildes ni mayúsculas: «sui» → Suiza); Enter marca el primero de los que quedan. Es el **país de la
    empresa** (TSM es Taiwán aunque cotice en EE. UU.; si falta, el del sufijo del ticker y, sin sufijo, EE. UU.:
    `country_info`, `data-country`). Se rellena solo con los países que hay.
  - Los dos modos no se mezclan: elegir un país deja sin marcar los botones de sesión, y pulsar una sesión quita los países.
  - En la dirección: `?region=america|europa|asiapac` o `?pais=SE,FR`. Los valores antiguos (`?region=usa|uk|nordicos|oceania|asia`)
    se traducen a país o sesión.
- **Botón ⇅ de Favoritos, listas y Mi Cartera:** alterna mejores / peores del día primero. Cada lista empieza en el orden con que
  llega del servidor (Favoritos y listas, peores primero; Mi Cartera, mejores primero) y el botón parte de ese estado (`isWorstFirst`, uno
  por lista), así que una pulsación ya lo invierte. En **Objetivo** recorre tres
  estados, para que una sola pulsación ya invierta lo que se ve: cercanía a tu precio (de serie) → mejores del
  día primero → peores del día primero → cercanía (`dropSort`).
- **Lupa** (la última de la cabecera, tras el filtro de estados): filtra las listas por ticker o nombre de la empresa, sin tildes ni mayúsculas
  (`passActivitySearch`). Se suma al resto de filtros y va en la dirección: `?q=micro`.
- **Dos modos, nunca mezclados** (el ojo «🕒 N sin abrir», en la dirección `?ayer=1`), en toda la sección (Ganadores,
  Perdedores, Favoritos/listas y Mi Cartera). Decidido el 28/10/2026: mezclar precios de ayer y de hoy en una
  misma lista confundía.
  - **Hoy (de serie):** lo que ya ha abierto, con su sesión de hoy; debajo, los de EE. UU. aún sin abrir con un
    pre-market de ±1 % o más (`EXT_BIG_PCT`), con el precio del pre-market frente al último cierre. Esos tienen su
    propia fila (`lead_copy` en `market_views.py`, `tr[data-lead]`); su última sesión va en el globo de la fila.
  - **Sin abrir (el ojo pulsado):** solo lo que aún no ha abierto, con su última sesión (`tr[data-not-open]`), incluido
    el que tiene pre-market (otra fila, la de su sesión). Sin etiqueta «ayer» en cada fila: lo dice el botón
    («Sin abrir · última sesión»). Atenuadas, como las del pre-market en «hoy» (se iluminan al pasar el ratón). Lo que ya ha abierto no sale.
  - **Lista y orden:** cada fila, por su propia cifra (`activity_move`, `activity_key`): hoy, debajo el pre-market y,
    en el otro modo, la última sesión.
  - **Pre/post-market:** en su propia columna estrecha, al final de la fila, a la derecha de la cifra (`td.mv-ext`, macro `mover_ext`):
    solo el icono con el color del signo (amanecer = pre-market; luna con estrellas = post-market), alineados en vertical
    y sin ensanchar la tabla. Solo desde ±1 % (`EXT_MIN_PCT`), como en las tablas. El dato, al pasar el ratón por la fila (`ext_title`).
  - **Post-market de madrugada** (el de la última sesión, antes de que empiece el pre-market): en «sin abrir», con la
    luna; corrige esa sesión, que sigue siendo la cifra. **Post-market de hoy** (tras el cierre): en «hoy», con la luna;
    la fila no cambia de lista ni de orden (`post_today`).
- El mapa de calor y las cifras del día de la cartera siguen siendo solo de hoy.
- Pre/post-market: el dato sale al pasar el ratón por toda la fila (`ext_title`), en un globo verde o rojo
  (`data-ext-tip`). Ver `templates/CLAUDE.md`.
- Filtro por niveles (T1, T2, seguimiento, dudas…: el `status` de cada fila es 'T1'/'T2' o el estado); la tarjeta de la
  derecha sigue con Favoritos (= Tier 1) · Objetivo. Los filtros van en la dirección.
- **Objetivo** (30/10/2026; sustituye a la antigua pestaña «Compra»): las que tienen «Mi precio» vigente (`mira_movers`, las
  mismas que la pestaña Precio objetivo de la Watchlist, también las de cartera), de la más cercana a la más lejana. Fila
  (`target_row`): nombre · lo que falta hasta tu precio (verde «✓ alcanzado», ámbar a menos del 15 %, gris el resto) ·
  precio y variación a la derecha, como en las demás listas. Lista fija: usa región, estado y búsqueda, pero no el modo
  hoy / sin abrir (`activityFilterAnyDay`), y cada empresa sale una vez (sin la copia del pre-market). ⇅ de tres estados
  (`dropSort`).
  Todas con el mismo formato (sin atenuar): las que aún no han abierto llevan su icono (`target_ext`): sol o luna con estrellas con su
  pre/post-market si hay dato, o un reloj gris «sin cambios» si no.
