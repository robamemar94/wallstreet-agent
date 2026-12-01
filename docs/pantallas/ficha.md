# Ficha de una empresa

## Archivos
`ticker.html` es solo el esqueleto: las pestañas y los includes. Cada pieza está en su archivo:

| Pieza | Archivo en `templates/_ficha/` |
|---|---|
| Cabecera | `cabecera.html` |
| Estilos | `estilos.html` |
| JavaScript de la cabecera y el Resumen | `js_resumen.html` |
| Resumen | `resumen.html` |
| Finanzas | `finanzas.html` |
| Análisis IA | `analisis.html` |
| Macro de los informes de IA, también usada por Técnico | `informe_ia.html` |
| Valoración | `valoracion.html` |
| Mi cartera | `mi_cartera.html` |
| JavaScript grande, en una sola etiqueta `<script>` | `js/graficos`, `arranque`, `acciones`, `informes_ia`, `metricas`, `niveles_listas`, `rechazos`, `valoracion` |

`/ticker/{t}`. Los hashes `#mi-cartera`, `#finanzas`, `#graficos`, `#cuentas` y `#valoracion` abren esa pestaña.

Rutas que se cargan aparte: `/api/history/{t}`, `/ticker/{t}/directivos`, `/ticker/{t}/mi-posicion`,
`/api/ticker/{t}/precio-valoracion`.

## Cabecera
- Insignias: resultados cercanos, en cartera y «Mi precio» (de compra o, si la tienes, «Ampliar»; se edita ahí). La
  calidad, la zona y el veredicto de la tesis no van aquí: ya están en el Resumen y en la pestaña Tesis.
- Todas las insignias con el mismo estilo neutro (`.hb`, en `estilos.html`); color solo en el dato clave (cuándo presenta,
  «✓ alcanzado», el aviso de sin revisar).
- «Resultados sin revisar» / «Revisión lista» mientras haya resultados pendientes de revisar, aunque se
  haya quitado el aviso (`thesis_strip` → `results_pending`); lleva a la pestaña Resultados de la tesis.
- Nivel y «⋯ Gestionar»: rol, estado, avisos, listas y borrar.

## Diario (panel lateral)
- Botón «Diario» en la cabecera, con el número de notas; `#diario` lo abre al cargar.
- Se carga al abrirlo (`/ticker/{t}/diario`, `_diario.html`, JS en `_ficha/js/diario.html`).
- Arriba, una nota nueva (fecha y texto) y la nota fija de la Watchlist; debajo, una sola línea de tiempo con:
  - tus notas (editar y borrar);
  - tus compras y ventas, con su porqué editable (el mismo de Decisiones, `/api/portfolio/transaction/note`);
  - de la tesis, los cambios de veredicto, sus notas y las presentaciones de resultados.
- Pantalla «Diario» del menú (`/diario`, `diario.html`): a la derecha, todo lo que has escrito de todas las empresas
  (notas y porqués de operaciones, `company_notes_service.written`; filtro `?ticker=`); a la izquierda, una nota nueva
  eligiendo la empresa y las operaciones sin porqué desde el inicio del Rendimiento, para anotarlo ahí mismo.
- Pestañas de la pantalla: **Notas**, **Lecciones** (`#lecciones`) y **Descartadas** (`#descartadas`).
  - Lecciones (`lessons_service`): la lista a todo el ancho, con las fijas primero y filtro (`?leccion=pinned|error|acierto|hipotesis`).
    «Añadir» despliega el formulario sobre la lista (regla, por qué, fuente, origen, estado y decálogo); el lápiz de una
    lección lo abre con sus datos para editarla.
  - Propuestas de la IA: si la revisión trimestral o la carta anual proponen una lección, sale arriba de la lista
    («Propuestas de la IA») con «Aceptar» y «Descartar». Hasta aceptarla no cuenta en el decálogo ni en los prompts.
  - Cada lección enseña sus empresas de ejemplo (la «+» añade una, con su ticker completo; la «×» la quita). En la ficha
    de esa empresa, la lección sale arriba de su Diario (`/ticker/{t}/diario`).
  - Descartadas (`discarded_service`): «Descartar» guarda el cierre del día elegido (hoy por defecto) y el porqué. La lista
    se pide al abrir la pestaña (`/api/descartadas`, descarga precios) y enseña, desde entonces, lo que ha hecho la acción
    y su diferencia con el S&P 500: en negativo, no entrar fue lo mejor. Pasados ~18 meses sigue con los cierres guardados
    al descartar.

## Resumen
- **Franja de cifras clave** (`key_figures_service`): ocho números, en color según sean buenos o flojos, con contexto y
  minigráfico de su histórico anual. Son PER (12 meses), PER forward (NTM, próximos 12 meses), FCF yield, ROE, margen, crecimiento, deuda y
  dividendo. Una tarjeta sin dato sale apagada.
- **Calidad:** nota, foso y perfil (su porqué, plegado tras la ⓘ); debajo, a qué se dedica en dos frases
  - **Foso** (17/11/2026, `moat_summary` en `ticker_views`, sin IA): un recuadro en la cabecera de la tarjeta, a la
    izquierda de los chips de notas, con un escudo, «Foso ancho / estrecho / sin foso» y una flecha (↑ verde
    ensanchándose, → gris estable, ↓ roja erosionándose). El escudo es relleno con ✓ si es ancho, de contorno con ✓ si es
    estrecho y tachado si no tiene. Va fuera de `.dash-scores`, que es una cuadrícula de 4 columnas: dentro desplazaba los
    chips. Por eso el título es solo «Calidad» (sin «· análisis de IA»: no cabe). Sale del cierre del informe de franquicia
    («Moat Rating» y «Tendencia del foso», que piden los prompts); la tendencia que cuenta es la primera palabra del texto
    («Estable, con riesgo de erosión» es estable). La evidencia, en el globo. Un foso ancho sin tendencia dicha sale sin
    flecha (las fichas de Gemini la irán completando al rehacerlas con Claude; las 44 de Claude ya la traen).
  - La nota va sin «/ 10» y la fecha del análisis, en un recuadro pequeño y apagado a su lado (ámbar si pasa de 180 días).
  - **Perfil** (`investment_profile`, 17/11/2026): cuatro ideas genéricas que elige el veredicto, siempre la más cercana:
    Compounder (reinvierte y crece), Madura (buen negocio que crece poco y reparte caja), Gestión por mejorar y Riesgo de
    valor. El matiz va en el porqué (ⓘ), no en la etiqueta. Los arquetipos antiguos se traducen solos (monopolio, outsider y
    clásico → Compounder; vaca lechera y castillo dormido → Madura; mal gestionada → Gestión por mejorar; trampa,
    destructora y turnaround → Riesgo de valor). Si el veredicto admite que ningún arquetipo encaja (Uber, Exosens…) o no
    trae la línea del arquetipo, no sale perfil en vez de una etiqueta forzada. El «Análisis IA» va en la fila de «Ver
    factores clave» (la fila de la nota ya no cabe con el foso).
  - **Pista** (19/11/2026, `rules_pilar2_parts`, sin IA): chip tras el perfil con la pista: larga (verde), media (amarillo) o
    corta (rojo), con el borde del mismo color (22/11/2026), y el crecimiento sostenible por acción. El usuario prefiere empresas con recorrido. Si recorta el Pilar 2, el globo dice de cuánto a cuánto. Al pulsarlo abre Normas › Pilar 2 ›
    Pista (`openGrowthRunway`). Solo aquí: ni avisos, ni tablas (decisión del usuario). En la cabecera no cabe junto al
    foso (desplaza las notas).
  - **Criba de calidad** (20/11/2026, `criba_service`, umbrales en `config/criba.yaml`, sin IA): tras la pista, solo si
    **no pasa** (rojo, con el primer motivo; todos en el globo) el **foso está en construcción** (ámbar) o **a revisar** (gris). Si pasa, no
    sale nada. Solo juzga las empresas analizadas con Claude (si alguno de sus 9 informes es de Gemini o falta, no sale
    nada: las notas viejas de Gemini daban falsos descartes). Usa las notas guardadas; no es un aviso ni sale en la Base
    de datos (por ahora).
    - Líneas rojas: Veredicto o Normas < 6,5 (Normas solo con los 5 pilares); crece poco (Pilar 2 < 1,5, tenga el foso que
      tenga). El motivo de descarte que escriben los informes no descarta aquí (igual que en los mínimos: «a revisar»).
    - Combinaciones que descartan juntas: foso flojo + riesgo alto (abogado < 6,5); foso flojo + ROIC bajo (Pilar 3 < 1,2,
      salvo Pilar 5 ≥ 1,5); dirección floja + deuda (Pilar 4 < 1,0); cuentas dudosas + dirección floja. Un foso que se
      erosiona cuenta como flojo en las combinaciones, pero no descarta solo.
    - **En construcción:** foso flojo, pero Pilar 2 ≥ 1,7, tendencia «ensanchándose» y pista no corta: las combinaciones
      de foso no descartan. Las líneas rojas y las de dirección/cuentas siguen descartando.
    - **A revisar** (gris, suave): pasa los filtros pero «sin destacar», con el Veredicto y las Normas por debajo de 7,5 a la
      vez (`justito` en el YAML). No descarta: con 15 plazas, una empresa del montón ocupa el sitio de una mejor. Una
      empresa irregular (foso justo pero crecimiento y dirección fuertes, como MELI) no entra. No cuenta notas medianas:
      el Veredicto y las Normas ya resumen el resto.
    - Banco de casos reales en `tests/test_criba.py` (`CASOS`): cada ejemplo que da el usuario se añade ahí.
- **Líneas pequeñas, solo si hay dato** (`_resumen_extras` en `ticker_views`, sin IA ni descargas nuevas):
  - Calidad: insignias de sector, subsector y país en español bajo la nota (`SECTOR_ES`/`INDUSTRY_ES`/`COUNTRY_ES` en
    `distribution_service`; un subsector sin traducir sale como lo da Yahoo) y, junto a la nota, la fecha del análisis de IA;
  - Precio y valoración: «Tu posición» con el resultado en % y en € (solo si la tienes; acciones y precio medio ya salen
    en la cabecera y en el gráfico);
  - Señales: fila propia «Analistas» (recomendación y precio objetivo medio con su recorrido; verde desde +10 %, rojo desde
    −5 %), aparte de Previsiones (solo BPA); bajo los
    eventos, los últimos resultados (BPA real frente a esperado, hasta 120 días) y tu última nota del Diario (abre el panel).
- El Resumen llena la ventana (el gráfico se estira).
- **Precio y valoración** (la tarjeta del gráfico): insignia con la zona de la escala común (Ganga · Barato · Justo · Caro · Burbuja;
  `scale` de la API), la ganga (18 %), Barato y lo que falta hasta él, CAGR y «Mi precio»
  («Ampliar» si la tienes; el mismo de la cabecera y la Watchlist, se pone o cambia ahí con el lápiz o «+ Mi precio»).
  En el gráfico, los mismos niveles que en Valoración › Niveles de precio (Ganga, Barato, Justo, Recortar ⅓ y Salir si la tienes —si no,
  el primer corte como «Burbuja»— y «Mi precio»,
  con su color) más tu precio medio (ámbar); solo se dibujan los que caen dentro de lo que se ve (o muy cerca), para que el precio
  no quede aplastado. Vienen de `/api/ticker/{t}/precio-valoracion` (`levels`, con `why`: el porqué del plan en Justo y
  cortes, el de la valoración en Barato, en el globo de cada etiqueta). Los que quedan fuera, en una línea arriba o abajo
  («↑ Recortar ⅓ 711 (+34 %) · Salir 797 (+50 %)», `offLevels` en `js_helpers`). «Ir a Valoración» abre esa pestaña.
  Periodos 1D · 5D · 1M · 6M · YTD · 1A · **3A** · 5A · MÁX: abre a **3A** (contexto para los niveles) y recuerda el último elegido
  (`localStorage`, `pvPeriod`; el intradía no se recuerda).
- **Panel «Señales»:** una línea por tema con semáforo, y el recuento arriba.
  - Temas: valoración, tesis, previsiones, técnico en directo, directivos y acciones a 1/3/5 años (estas dos llegan de
    `_insiders.html`).
  - El color va solo en el punto; la palabra, en neutro. El detalle cabe en hasta dos líneas.
  - Valoración: la zona de la valoración base (ganga/barata a favor, precio justo neutro, cara a vigilar) y lo que falta
    hasta el precio de compra, que ya lleva margen de seguridad.
  - Debajo, próximos eventos y noticias de la tesis.
- **Resultados cercanos:** si presentan en 7 días o menos, la cabecera lo enseña como primera insignia («Resultados mañana 🌙»: roja con hoy o mañana, ámbar hasta 7 días; con 🌅 / 🌙 / 🕒 si se sabe que es antes de abrir, tras el cierre o en sesión, y la hora de Sevilla en el globo). Mismas fecha y hora que la agenda (`upcoming_events`). Además se mantiene, como siempre, en la franja de eventos de debajo de Señales (con los dividendos y los resultados más lejanos): a propósito se ve duplicado.
- **«Directivos y acciones»** (`_insiders.html`): datos de mercado, aparte del análisis de IA; incluye la previsión de BPA.
  - **Directivos** (`insider_service.analyze`, sin IA): la línea da una conclusión con lo de los **últimos 3 meses** (si no
    hay nada, «nada en 3 meses» y el resumen del año): Compran · Ventas a vigilar · Ventas rutinarias · Venden · Quietos.
    Con el precio medio frente al de hoy (solo si es la misma moneda: no en empresas canadienses), qué parte de la empresa
    es y, en las ventas, si son periódicas (plan: 3+ del mismo tamaño o a intervalos regulares) o lo que cobran en acciones
    (lo vendido ≤ 1,25 × lo recibido como sueldo en el año). «A vigilar»: alguien vende el 25 % o más de lo que ya tenía
    (participación de `insider_roster_holders`), fuera de un plan y sin ser su sueldo.
  - La ventana: conclusión, 3 meses frente a 12, barras por mes (compras arriba, ventas abajo), una fila por directivo
    (cargo, precio medio y % frente a hoy, % de lo suyo, patrón) y, plegadas, todas las operaciones. Precios y acciones
    ajustados por splits.
- La pestaña Técnico va oculta: su informe de IA se abre desde el indicador.
- Junto al precio, siempre el dato completo de pre/post-market («al cierre · 🌙 536,65 $ −2,79 (−0,52 %) · 01:55»).

## Mi cartera
Se carga al abrirla (`_my_position.html`, `position_review_service`). Sin scroll de página; de arriba abajo:
- **Cuatro respuestas:** resultado en € y frente al S&P 500 (el mismo dinero en las mismas fechas), peso y dividendos
  cobrados (total, nº de cobros y último).
- **Gráfico (izquierda, 7/12, a todo el alto)** con dos vistas: «Precio» (tus compras y ventas, precio medio) y «Mi dinero»
  (lo que vale lo que te queda + lo sacado + los dividendos, frente a lo puesto; `money_series`, mismo cálculo que el
  Resultado).
- **Columna derecha (5/12), dos tarjetas apiladas:**
  - **«Tu posición en cifras»** (arriba, altura fija): de dónde viene el resultado (cotización y divisa frente a dividendos),
    tu historia (tiempo, precio medio, mejor y peor compra, cuántas ganaron al índice a 12 meses; `position_stats`) y
    dividendos por año (lista de los últimos 4).
  - **«Operaciones y decisiones»** (debajo, llena el resto con scroll por dentro): une el libro de operaciones (bróker,
    comisión, borrar) con el balance de cada decisión: acciones × precio (el importe en € y el detalle, en el globo), Rent.
    (compra: lo que ha hecho desde ese día; venta: lo ganado sobre su coste), CAGR (solo compras de 3 meses o más), vs S&P y
    el porqué (estrecho, entero en el globo). Los dividendos no van en la tabla.
- El desglose de divisa, en una ventana.

## Finanzas
- **Estadísticas:** seis minigráficos de 10 años con su tendencia en color, y las cifras de hoy en tabla
  (`financial_trends_service`).
- **Gráficos.**
- **Cuentas anuales:** en español, en millones, de la más antigua a la más reciente (`financial_labels`).
- Plan B del histórico: Alpha Vantage, si hay clave en `.env`.
- **Extraer (texto pegado de fiscal.ai):** se lee sin IA (`fiscal_paste_service`, 10/11/2026); Gemini solo si el texto
  no se entiende (p. ej. solo imágenes). Gemini se comía ceros (55 de 209 empresas con descuadres).
  - Cifras en millones → absolutas, porcentajes → fracción, BPA tal cual; «Dec '25» → «2025», otros cierres «Jan '26».
  - Columnas de estimación («Dec '26 (E)») fuera; cada estado puede traer columnas distintas (se juntan por columna).
  - Una fila con una cifra de menos en el pegado se deja fuera y se conserva la guardada. Si algo no cuadra en los años
    pegados (bruto, activo frente al total de pasivo y patrimonio, FCF), avisa.
  - Al fusionar (`merge_paste`): etiquetas antiguas «Dec '25» → «2025»; porcentajes guardados como 37,9 en los años que
    no trae el pegado, a fracción.
  - Reparar lo ya extraído con Gemini: `scripts/maintenance/reparar_cuentas.py` (en seco; `--save` guarda).
- **Al pegar de nuevo de fiscal.ai:** lo nuevo manda en los años que trae y se conservan los antiguos que ya no vienen
  (`financials_update_service.merge`).
- **Año fiscal nuevo, solo y gratis** (`financials_update_service`): al arrancar y cada día, cada empresa de la cartera,
  Tier 1 y Tier 2 se mira como mucho una vez por semana contra las cuentas anuales de Yahoo.
  - El año se empareja por las ventas (±0,5 %); si no cuadran, no se toca nada y avisa para pegarlas de fiscal.ai.
  - Cada línea se comprueba en el último año que ya tienes (beneficio y BPA ±1,5 %, FCF ±5 %, el resto ±2 %, márgenes
    ±0,5 puntos): solo se añaden las que cuadran; las demás quedan vacías ese año. El LTM viejo se quita.
  - Un aviso «cuentas anuales» por pasada con novedades (dos semanas); el mismo caso que no cuadra, una sola vez.
  - Las líneas que quedaron vacías en un año que vino de Yahoo se rellenan en las pasadas siguientes si pasan a cuadrar
    (`refill`, p. ej. al reconocer otro nombre de Yahoo como el flujo por el método directo de Australia).
  - En Finanzas, junto al origen del histórico: «2026 desde Yahoo» (al pasar el ratón, cuándo y qué líneas faltan).

## Análisis IA
- **Índice lateral** numerado y sin iconos (1. Estudio de calidad, 2. Valoración y tesis, 3. Controles y Anexo con el
  abogado del diablo, que se genera al lanzar el Veredicto y antes no se podía leer); la nota de
  cada informe a la derecha, en gris (naranja por debajo de 7, rojo por debajo de 5).
- **Una sola cabecera por informe:** nombre, ⓘ con la descripción, fecha (sale del «Análisis/Síntesis a fecha…» del
  propio texto) y «Ampliar».
- **La nota** (`9,0`, con su color y un marco suave) va en la cabecera, a la izquierda del título; a la derecha, «⋯» (instrucciones y regenerar) y «Ampliar». La fila
  «Calidad» solo sale si aún no hay informe. Debajo, el titular del informe en una caja a todo el ancho, sin título, con la raya fina a la izquierda como las de fortalezas y debilidades (1-2 frases; solo Auditoría, Foso, Dirección, Abogado del diablo y Veredicto, no las Normas; `<titular>` del `<resumen>`, guardado como `<tipo>_headline`; los informes antiguos, con `claude_reports.py headline-dump/headline-save`) y las fortalezas y debilidades con el color solo en una raya a la izquierda.
  Las cajas se ajustan a su texto (sin scroll) y el informe se queda con el resto del alto; su primer título, que repite la
  cabecera, se oculta en el arranque. **Misma altura en todos los informes de la empresa** (la del que más necesite, con tope
  del 48 % del alto): `qaEqualizeRows` en `js/graficos.html` mide copias y guarda `--qa-row-h`; así el informe no salta al cambiar de pestaña.
- **«Ampliar»:** el informe ocupa todo el alto. Fortalezas y debilidades se ocultan.
- **Índice** (al ampliar, a la izquierda del texto, desde 1200 px de ancho y con dos apartados o más): los h2 del informe (o los h3);
  pulsar uno salta a esa parte y se marca el apartado que se está leyendo (`qaBuildToc`). En la auditoría, el de su sub-pestaña.
- Al mostrar el informe (`qaCleanReport` en `js/graficos.html`) se quitan los emojis de los títulos y las mayúsculas
  sostenidas (salvo siglas). Lo guardado no cambia.
- **Normas de calidad › Pilar 2:** si el pilar marca una situación especial (bache, perímetro, reestructuración, cambio de
  modelo, aceleración), sale una bandera gris con el tipo junto a la nota; la causa y la fecha de revisión, en el globo.
  En ámbar si esa fecha ya pasó. No cambia la nota. Solo en la ficha (no en la Base de datos). Se ve al recargar.
  Si la pista recorta la nota, al lado sale en gris «tope X por pista». El informe abre con una línea que da la
  respuesta («Nota 1,5 = trayectoria 1,8 con tope 1,5 por pista media · 7-10 % por acción a 5 años») y dos sub-pestañas,
  Trayectoria y Pista (`growth_pillar_view`, desde `rules_pilar2_parts`); los informes antiguos, en un solo texto.

## Valoración
Ver «Valoración» en `app/CLAUDE.md`. Los supuestos se contrastan con lo real.
- **Arriba, la respuesta:** la franja de resultado (rentabilidad, compra, objetivo, zona, supuestos). Debajo, dos zonas:
  a la izquierda (4/12), «Supuestos» (los tres deslizadores; el punto de partida va en una línea, «BPA 5,67 (auto) ·
  dividendo · precio», y «Cambiar» abre sus campos; «Razones» abre «Por qué estos supuestos») y, debajo, un «Año a año»
  pequeño; el resto (8/12) es **«Niveles de precio»**, lo más importante.
- **Niveles de precio** (`renderLevels`; sustituye a la antigua escalera, 11/11/2026): el histórico (1A/3A/5A, se recuerda) con
  tus valores fijados como líneas, cada una con su precio y múltiplo: **Ganga** (el corte del 18 %), **Barato** (tu PER de
  compra), **Justo**, **Recortar ⅓**, **Salir** y «Mi precio», más «hoy». Solo se dibuja un nivel si cae dentro del rango que recorre el precio (o muy cerca): uno lejano, como un Recortar muy por encima, no aporta y aplastaría el gráfico, pero se apunta arriba o abajo con su precio y la distancia al de hoy (`offLevels`); el porqué
  (del plan o, en Barato, de la valoración) y el rendimiento de cada nivel, en el globo. Se repinta al mover un
  supuesto. En la cabecera: el estado del plan («Por encima de su precio justo: no ampliar», con «toca»/«faltan N d» en el
  nivel), «No lo hago», el enlace a la tesis, **«Porqué»** (`fillWhy`: los porqués enteros de la valoración base y del
  plan de salida, una frase por línea, solo lectura) y «Editar plan» (su porqué es un cuadro de varias líneas).
- **Año a año** (`renderYearsChart`): barras con el precio a tu múltiplo de cada año y una línea punteada con el precio de hoy
  (verde por encima, rojo por debajo); BPA, dividendo y precio, en el globo de cada barra. **Pulsar un año** abre abajo su
  editor (valor del año, «Aplicar», «Quitar corrección»): `setAnchor` guarda la corrección de un año distorsionado (`anchor`),
  lo siguiente crece desde ella y se reproyecta al cerrarse el año; el año corregido sale con un lápiz y borde azul. El botón de
  la tabla (a la derecha del título) enseña todas las cifras con su lápiz; la vista elegida se recuerda (`localStorage`).
- **Generar la valoración base con IA** (`POST /api/valuation/{t}/generate`, Gemini, solo al pulsar): si ya hay una
  guardada, la revisa en vez de empezar de cero (`previous_valuation_context`): recibe sus supuestos con su porqué, el
  plan de salida y los hechos de las cuentas; mantiene lo que siga valiendo y dice qué cambia y por qué. Conserva la base
  de medida, la corrección de un año y «Mi PER de compra»; el dividendo, el razonado (el que cubre la caja real).
- **Mi PER de compra** (campo «Mi PER de compra» de «Editar plan», `buy_multiple` en la valoración base): marcador propio.
  Sale en Niveles de precio como «Barato», con su precio (múltiplo × BPA a 12 meses). También sale en el gráfico del Resumen (PER × BPA a 12 meses del plan). Es la base de la zona (escala común Ganga · Barato · Justo · Caro · Burbuja); no cambia el precio del 18 % ni los avisos.
  Bajo el campo, la referencia del histórico (`valuation_reality_service.forward_multiples`): el PER a 12 meses que hubo de
  verdad (cierre del año entre la métrica del siguiente, sin 2020-21): «bajo normal» = percentil 25 (no el mínimo) y mediana,
  con «usar», y un ⚠ si queda por encima de lo que justifica el negocio. Sin IA.
  Si Claude ha dejado una sugerencia (skill `informes-claude`, `POST /api/valuation/{t}/entry-pe` → `assets.data['entry_pe_ia']`),
  sale debajo («Claude 19x · fecha», el porqué en el globo) con «usar»; nunca se aplica sola.
- **Plan de salida editable** (desplegable «Editar plan», en la cabecera de Niveles de precio): Justo, Recortar ⅓ y Salir como múltiplos (y «Medir sobre el BPA real (cíclica)» para las cíclicas en pico) (vacío = automático, con el valor
  automático de ejemplo) y un porqué opcional. Vale para cualquier empresa; con tesis, se guarda también en su YAML y
  se ve igual en Tesis › Valoración y salida (y al revés). Referencias: negocio, historia y el PER de la IA (que ya no
  decide nada; «usar» lo pasa al múltiplo a 5 años).
- «Múltiplo a 5 años» es el de la proyección (mueve compra y rentabilidad); el justo y los cortes son de hoy.
