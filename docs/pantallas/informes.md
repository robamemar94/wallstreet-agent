# Informes

Pantalla propia `/informes` (`informes.html` + JS en `_informes_js.html`), entrada «Informes» del menú, grupo Cartera. Antes era
una pestaña de la Cartera. El informe elegido va en la dirección (`?key=M2026-09`); los avisos «Informe … listo» enlazan así,
y `/portfolio#informes[-clave]` redirige. El panel (`_reports.html`) se pide a `/portfolio/informes` (archivo) y
`/portfolio/informes/{key}` (un informe); servicio `report_service`. Resumen corto en `app/CLAUDE.md`.

- Fotos fijas semanales, mensuales, trimestrales y anuales.
- El semanal, en cuanto ha terminado el radar de esa semana (el sábado desde las 8:00, sin hora fija) (`thesis_news_runner.radar_pending`;
  al acabar, el radar lo pide). Sus noticias, las que encontró ese radar (`radar_window`): las de su resumen semanal.
- Se guardan en `settings` con la clave `report:<W|M|Q|Y><periodo>`.
- El mes, el trimestre y el año en curso (`live_report`, clave `M-en-curso`…): del primer día a hoy, se calculan al
  abrir Informes (caché de 30 min; se preparan al entrar en Cartera o en Informes, `warm_live`), sin guardarse, sin aviso y sin IA.
  La semana en curso no.
- Se generan solos, SIN IA, al arrancar y cada hora. También hacia atrás desde `performance.start_date`, marcados
  «reconstruido».
- IA:
  - comentario corto en el mensual (Flash, con el botón);
  - revisión trimestral y carta anual (Pro, `GEMINI_PRO_MODEL`): se escriben solas en los informes nuevos (excepción a la
    regla) y con el botón en los reconstruidos.
- La carta anual guarda tus objetivos del año siguiente.
- Lecciones: la trimestral y la anual reciben tu decálogo (`lessons_service.decalogue`: las fijadas y aceptadas). La IA
  cita las que se ven en la cartera (`ai.lessons_applied`, «Tus lecciones en esta cartera») y puede proponer hasta 2 nuevas
  (`lesson_proposals`), que quedan pendientes en Diario → Lecciones hasta que las aceptes. Sin llamada nueva: van en el
  mismo prompt. Si no hay lecciones fijadas, no se añade nada y la IA no propone.
- **Arriba, una barra** (07/11/2026; antes, un archivo a la izquierda): el tipo, `‹ periodo ▾ ›` (las flechas pasan al
  periodo anterior o siguiente; el desplegable, con su rentabilidad, es la lista entera) y las fechas y marcas del informe
  («en curso», «reconstruido»…, que el JS sube desde `.rep-meta`). El informe ocupa todo el ancho.
- Semanal y mensual (07/11/2026): seis cifras (la sexta, «Peor caída» con el mejor y el peor día) y cuatro columnas que
  llenan la ventana, cada una con su scroll y «↓ N más»:
  - Evolución frente al S&P 500 y «Lo esencial» (`takeaways` + `_short_takeaways`: cuántas subieron, la divisa si pesa,
    el año en el mensual, «desde febrero» si falta algún mensual de enero; «tus compras y ventas» solo con operaciones y desde 0,05 pp;
    sin repetir la divisa ni los días, que ya están en las cifras). En el mensual,
    también la volatilidad y la beta (de la curva) y el año mes a mes en una rejilla siempre a la vista bajo la evolución, con el total al final (`year_months`: los
    mensuales guardados encadenados; S&P 500 en el globo);
  - Posiciones: todas las que pesan o movieron algo (`positions` en `display`, también para «N de M en positivo»), con peso al cierre, % de la acción en euros (`performance.positions[].pct`), € del periodo y el icono
    de noticia si el radar trajo alguna; la contribución en pp, en el globo;
  - Tus decisiones;
  - Tesis y noticias: en el semanal, el resumen de su radar (`radar_summary`: titular y qué revisar; solo se guarda el último,
    así que lo tienen los semanales desde el 07/11/2026; llega en otro hilo después del informe y `_backfill_radar_summary` lo añade
    en la pasada siguiente), las noticias con su resumen en el globo, el plan de salida al cierre
    (`exit_watch`: lo que toca o está a ≤ 10 % del próximo corte, con el resumen de ≤ 8 días, como los avisos), watchlist, directivos y lo que viene.
  - La peor caída, los días, la volatilidad y el año se calculan al enseñar (`_short_period_extras`, `year_months`), sin
    guardarse. Las posiciones, `inaction` y `radar_summary` se guardan; `_backfill_positions` los añade a los guardados.
  - Arriba a la izquierda, la evolución del periodo (`curve`, `period_curves`): rentabilidad acumulada desde 0 % de la cartera
    frente al S&P 500, sesión a sesión desde el cierre anterior (la misma serie sin aportaciones del Rendimiento que usan el
    trimestral y el anual). En la tarjeta «Valor de la cartera», una miniatura del valor en euros (`spark`, con aportaciones; verde o
    rojo según acabe por encima o por debajo de donde empezó). `backfill_sections` añade las dos claves a los guardados sin rehacer
    nada más.
- Si el Rendimiento (`performance.start_date`) empieza dentro del periodo, el informe se estudia desde ese día
  (`study_start`, guardado en `since`): lo de antes era la cartera vieja. `backfill_sections` rehace los guardados sin él.
- Trimestral y anual: todas las secciones seguidas, con scroll solo dentro del informe (`stacked` en `_reports.html`;
  gráficas con `repCharts`). El usuario no quiere pestañas: lo quiere todo de un vistazo. Arriba, un índice con forma de
  pestañas (`data-rep-goto`) que baja a cada sección y marca en la que estás al hacer scroll.
  - Resumen: cifras con la peor caída (`drawdown`); debajo, a la izquierda una sola gráfica con la curva frente al S&P 500 (`curve`, del valor por
    participación del Rendimiento) y, bajo ella y con el mismo eje de fechas y una sola leyenda, la caída desde el máximo (misma curva:
    `data-rep-dd`, calculada en el JS; área roja para la cartera, línea punteada para el S&P 500; `fitResumen` le da el alto que sobra en el panel para que el Resumen entero quepa), y a la derecha «Lo esencial» (`takeaways`, frases con los datos, sin IA); debajo,
    el riesgo (`risk`: rentabilidad sin aportaciones, volatilidad, beta y, en `display`, «por el riesgo asumido» = beta × S&P y
    «por tu selección» = el resto, sin tipo sin riesgo) y «Tu gestión»: frente a no tocar la cartera del principio
    (`inaction`), momento de tus aportaciones (la tuya menos la de la cartera), coste de la liquidez (`cash_cost`, con 20
    sesiones como mínimo) y empresas en positivo. Se quitó la barra «Cómo se llegó al valor» (30/10/2026): casi todo el alto
    era «al empezar» y el resto eran franjas diminutas; esas cifras ya están en las tarjetas (`bridge` sigue calculándose);
  - Rentabilidad: mes a mes, las 5 que más sumaron y restaron (también las vendidas), empresas frente a divisa, por
    sector (`sectors`) y ganancias (`gains`: plusvalía latente al cierre y realizada por venta, a precio medio en euros,
    sin comisiones);
  - Compras y ventas: por empresa con precio medio; al pasar el ratón (o tocar), sus órdenes en una ficha flotante; las que mejor y peor salieron
    (`decision_results`) y, si los hubo, los «No lo hago» del plan de salida con su porqué y lo que hizo la acción desde
    entonces hasta el cierre (`exits`, de `exit_plan_log`);
  - Cartera (y tesis): entradas, salidas, pesos y concentración (`portfolio_shift`: las 5 mayores y posiciones efectivas, 1/Σpeso²); en el anual, tesis al cierre
    (`theses_close`); en el trimestral, cambios de veredicto, 5 noticias y directivos;
  - Dividendos (solo anual, casi al final: en esta cartera de crecimiento es lo de menos): mes a mes, por empresa y
    frente al año anterior;
  - Revisión o carta de IA (no en los que están en curso).
- `display` prepara lo que se enseña sin cambiar lo guardado; `backfill_sections` rehace los trimestrales y anuales
  guardados sin alguna de las secciones de `SECTIONS` (al añadir una, ponerla ahí).
