# Cartera

`/portfolio`. Se entra en Posiciones.

## Archivos
`portfolio.html` es solo el esqueleto: cabecera, menú de pestañas e includes. Las piezas están en `templates/_cartera/`:

| Pieza | Archivos |
|---|---|
| Estilos | `estilos.html`, `estilos_pagina.html` |
| Pestañas | `posiciones.html`, `distribucion.html`, `rendimiento.html`, `fundamentales.html`, `dividendos.html`, `resumen.html`, `historial.html` |
| Ventanas de liquidez y nueva operación | `ventanas.html` |
| JavaScript | `js/posiciones` (Contable/Seguimiento, mapa, distribución, cambio de vista), `js/decisiones_informes`, `js/liquidez_resumen`, `js/rendimiento`, `js/paginas_periodos`, `js/operaciones` (formulario y `sortTable`), `js/historial` |

Decisiones se carga aparte (`_decisions.html`), y Seguimiento también (`_positions_tracking.html`).

## Pestañas
- Resumen (la primera del menú): `portfolio_overview`. Columna izquierda, tres tarjetas: **Fundamentales** (6 fichas, `.res-tiles`, centradas, cifra grande y
  rótulo debajo: arriba las de calidad, ROIC, margen operativo, crecimiento; abajo las de precio, PER forward, PEG, rentab. FCF; la rentabilidad por dividendo va en la cifra de
  Dividendos), **Qué ha movido** (las 3 que más suman y las 3 que más restan) y **Cerca de actuar** (dos columnas, Ampliar | Comprar:
  *Ampliar*, tus posiciones a ≤ 10 % de «Mi precio» o ya en él, `near_add_price`; *Comprar*, hasta 4 empresas con «Mi precio» vigente
  que no tienes, `near_buy_price`, solo con el precio ya en caché; verde a ≤ 10 %; el nombre y tu precio, en el globo; enlaza a
  `/watchlist`). Las fichas de Fundamentales llenan el alto de su tarjeta; las filas de Qué ha movido se reparten por el alto de la tarjeta (`.res-spread`); las de Cerca de
  actuar, pegadas arriba y alineadas. **Riesgo** (comportamiento desde el inicio del Rendimiento, `risk_since_start`: volatilidad,
  beta medida con la cartera, «selección», caída máxima y desde el máximo) es una línea entre los chips y la gráfica, rotulada
  «Desde inicio» porque no cambia con el tramo. La **concentración** (Top 3 con sus nombres en el globo, diversificación, divisa y
  sector principales) va en Reparto, bajo el donut, y el centro del donut dice lo que suman las 5 mayores («Top 5»).
- **Resumen → «Frente al índice»:** la curva ocupa todo el ancho de su tarjeta y el alto que queda en la ventana (`fitChartHeight`), sin navegador de rango (se amplía con los chips o arrastrando; «Todo» vuelve a la vista completa). Arriba, una tira de periodos en una sola fila, cada botón con el periodo, el % y debajo los pp (1D · 7D · 1M · 3M · 6M · YTD · 1A · Todo, como en Rendimiento; % de la cartera y pp frente al índice; ganancia, divisa e índice en el globo; 1D con los precios en directo, y el índice solo si ha abierto hoy, `bench_day_pct`; 3M y 6M, `rolling_months` de `portfolio_changes`) que hace zoom al tramo; al mover el navegador se desmarca y el eje Y se ajusta a lo visible. La leyenda va en la cabecera.
- **Resumen → reparto:** arriba, cuatro tarjetas separadas (`.res-kpis`, 05/11/2026), con rótulo, cifra grande y una línea de detalle: Valor de la cartera (a la derecha de la cifra, el «hoy» en color y más grande), Ganancia neta (a la derecha, su % sobre lo invertido; latente y realizado, en el globo del icono ⓘ), Patrimonio (acciones + roboadvisor + liquidez) y, la última, Dividendos (cobrados en 12 m = `dividends_12m`, lo cobrado en los últimos 365 días; previstos de `dividend_forecast` (la rentabilidad, en el globo) y «N cobros» de los próximos 30 días, que abre su desplegable con el detalle; los chips de arriba ya no llevan cobros). La rejilla de debajo ocupa el alto de la ventana (`resFitGrid` en `js/liquidez_resumen.html`: las tarjetas y la curva se estiran; si el contenido no cabe, manda el contenido). Debajo, tres columnas (12/48 · 25/48 · 11/48; 06/11/2026: la de listas, más estrecha, y más sitio para la curva): a la izquierda las listas, en el centro la curva y a la derecha el reparto (sus 4 cifras de concentración, Top 3 · Diversif. · divisa · sector, en mini-fichas `.res-tile` encima del rosco, y la leyenda de valores debajo; probado el 05/11/2026 con la curva a la izquierda y se prefirió así). En la columna de listas van «Qué ha movido · 1M» (barras divergentes: 3 que más suman | 3 que más restan, con una línea de los informes semanal y mensual que lleva a Informes), «Calidad y precio» (lista en dos columnas, Calidad | Precio, con los mismos umbrales de color que Fundamentales y el enlace «Desglose por empresa →») y Riesgo. Arriba, una franja fina con dos fichas que ocupan todo el ancho (la de la izquierda se ajusta a su contenido, con un máximo de la mitad; la de la derecha, el resto): a la izquierda el calendario (resultados y cobros de los próximos 30 días) y a la derecha la campana (avisos: recortes de previsiones, tesis no intactas y caídas de más del 30 % desde el máximo; sin nada, «Sin avisos»). Cada chip enseña sus empresas (menos Tesis, que solo lleva el recuento) y abre su propio desplegable con el detalle (enlace a su ficha o tesis) al pasar el ratón (con una pausa de 350 ms al abrir y 250 ms al cerrar, para llegar a él); al pulsar se abre al instante y queda fijo y se cierra al pulsar fuera o con Escape (`data-res-pop` en `js/liquidez_resumen.html`). Si las empresas no caben en su ficha, `resFitPeeks` enseña las que caben y «+N». El Resumen es independiente de la Portada. Las tarjetas de la columna izquierda llevan un solo título, sin títulos de columna: Fundamentales (lista Calidad | Precio con los umbrales de Fundamentales), Qué ha movido y Riesgo (concentración | comportamiento). Enlaces a las pestañas (en la cabecera de cada bloque, `go()` en `resumen.html`): Valor → Posiciones, Ganancia neta → Operaciones, Dividendos → Dividendos, Patrimonio → /roboadvisor, Qué ha movido → Posiciones, Riesgo → Rendimiento. «Tus decisiones» ya no está en el Resumen (sigue en Operaciones → Decisiones).
- **Resumen → gráfica en %:** las dos curvas se rebasan a 0 % en el inicio del tramo visible (`rebase` en `js/liquidez_resumen.html`), así que al pulsar 1M, YTD… o arrastrar sobre la gráfica, el eje dice cuánto ha subido cada una desde ahí. La pastilla «Frente al índice» no está en la franja: se lee en «Todo».
- **Franja de cifras de Posiciones según la vista** (03/11/2026, `showView` en `js/posiciones.html`, clases `vista-contable`/`vista-periodos` en `estilos_pagina.html`): Contable y Salida enseñan solo las 5 cifras contables (sin la banda de periodos, que repetía el 1D de Valor actual y no cambia nada de esa tabla); Seguimiento y Mapa enseñan Valor actual y la banda de periodos, que ahí es el selector.
- Posiciones: Contable · Seguimiento · Mapa. Son cuatro botones (Contable · Seguimiento · Mapa · Salida) a la derecha de Liquidez y Top 3, encima de la tabla (`data-pos-view`, `showView` en `js/posiciones.html`); el mapa de calor (tamaño = peso, color = variación del periodo, y la contribución al lado) comparte datos y periodo con la tabla de Seguimiento y se abre con `#mapa`. La banda 1D · 1S · 1M · YTD · 1A elige el periodo de las dos.
- **Resumen → Patrimonio** (posición global): acciones + roboadvisor + liquidez. El roboadvisor lo suma
  `js/roboadvisor.html` al cargar (`/api/portfolio/roboadvisor`, «~» si es estimado) y lleva a su pantalla (`/roboadvisor`).
  Es información aparte: no entra en el valor, la rentabilidad ni los pesos de la cartera. Ver «Roboadvisor» en `app/CLAUDE.md`.
- Fundamentales (pestaña propia desde el 20/10/2026; antes un botón dentro de Posiciones).
- **Rendimiento:** arriba, una fila de baldosas (rótulo, cifra grande y detalle); gráfico y drawdown a la izquierda, tabla
  por año / por mes a la derecha.
  - Sin navegador de rango: el periodo se elige con los botones de «Histórico» (o arrastrando sobre el gráfico). Las fechas
    van bajo el gráfico de valor y el drawdown no las repite; los dos comparten margen izquierdo (`PERF_ML`) para que
    alineen. La leyenda va sobre el gráfico.
  - **€ Real:** como «Mi dinero» de la ficha: lo que vale la cartera, lo aportado en escalón (`contributed_eur` de
    `performance_service`: compras − ventas, en € del día) y el relleno entre ambos; el globo da la ganancia de ese día.
- Informes ya no es pestaña de la Cartera: tiene su pantalla (`/informes`, entrada del menú bajo Cartera; ver `informes.md`).
- Distribución.
- Dividendos: arriba, las cifras (cobrado total, este año y el anterior, media mensual, previsto, próximo pago); debajo, Previsión 12 meses | Cobrados.
  - **Cobrados:** un gráfico apilado por empresa con el interruptor **Por mes | Por año**. Por mes lleva el selector `12 m | <años>`
    (`?divp=2025`; de serie, 12 m); Por año (`?divp=todo`) enseña todos los años y pulsar uno lo abre por meses. Pulsar un mes filtra la
    lista; pulsar una empresa en la leyenda no oculta barras: apaga las demás y filtra la lista a ella (se quita con la ✕ del título).
    A la derecha, los cobros del periodo en euros (con el cambio de hoy) con su total; bajo el gráfico, las 5 empresas que más han
    aportado. Todo se filtra en el navegador con `div_paid` (`renderDivPaid`, `js/rendimiento.html`).
- Operaciones: Historial · Decisiones.
- **Nueva operación / editar** (`_cartera/ventanas.html`, `js/operaciones.html`): «Revisar y guardar» enseña un resumen
  (qué, cuánto, comisión, bróker, cambio; al editar, cómo era antes) y solo «Confirmar» guarda. Avisa en rojo si el precio se
  aleja más de un 20 % de la cotización, si la moneda no es la del valor, si vendes más acciones de las que tienes o si no
  hay cotización del ticker (`/api/portfolio/check/{t}`). Las operaciones añadidas a mano se editan desde el «⋯» de la
  ficha o el ✏️ de la página de la posición: llevan a Cartera con `?editar=TICKER|fecha|TIPO|acciones|precio`
  (`GET /api/portfolio/transaction/{t}`, `POST /api/portfolio/transaction/update/{t}`; el porqué y la foto de la
  valoración pasan a la operación editada).

Detalles de navegación:
- Hashes que abren cada pestaña: `#fundamentales`, `#rendimiento`, `#historial`, `#decisiones`,
  `#resumen`, `#seguimiento`, `#mapa`…
- Fragmentos que se cargan aparte: `/portfolio/seguimiento`, `/portfolio/decisiones`. Los enlaces viejos `#informes`/`#informes-<clave>` redirigen a `/informes`
  (`js/liquidez_resumen.html`).
- El menú está agrupado con `data-pf-group`; las pestañas de Bootstrap de siempre siguen ocultas en `#portfolioTabs`.

## Posiciones → Contable y Seguimiento
- **Salida** (cuarta vista de Posiciones, `#salida`): el plan de salida de cada posición en una tabla (hoy, sobre justo,
  justo, recortar y salir con lo que falta para cada uno, y el estado; «sobre justo» en verde hasta 1,0×, lo que falta en
  ámbar a ≤ 10 % y en rojo en el corte), de la más cercana a recortar a la más lejana. Va en el
  mismo fragmento que Seguimiento (`#ptExit` en `_positions_tracking.html`); `showSub('salida')` cambia una tabla por otra.
- **Seguimiento, columna «Recortar»** (junto a «Ampliar»): lo que tendría que subir para recortar ⅓ y, debajo y en
  pequeño como en «Último» (`.pt-x`), para salir; «✓ recortado» si el recorte ya está hecho; la primera en ámbar en cuenta atrás o en pausa;
  «Recortar», «Salir» o «Vender» en rojo cuando toca (lleva a la tesis, `#salida`). Del último plan guardado
  (`exit_plan_last`). La tabla tiene 12 columnas (el nombre de la empresa va en Activo, en gris, y «Máx. 52s» lleva la caída de 52 semanas (en destacado) y debajo, apagada, la histórica) con anchos en `_cartera/estilos.html`.
- **Contable** (11 columnas, rehecha el 25/10/2026), **una línea por celda** y lo secundario en el globo: Activo (logo de 20 px, `.pos-logo`, también en Seguimiento y encima de cada casilla del Mapa desde el 05/11/2026; los logos blancos como el de Uber llevan fondo oscuro, `logo_claro()` en `templates.py` y `LOGO_CLARO` en JS; ticker y
  nombre en gris) · Último · Hoy % · Hoy € · Títulos (globo: primera compra y antigüedad, `held_label`) · P. medio ·
  Invertido · Valor · Peso · P&L € (globo: acción/divisa y, si hay ventas parciales o dividendos, el total
  `total_result_eur`) · P&L % (globo: TIR `irr`, ponderada por el dinero, con un año o más).
  Todo cuenta desde que se abrió **la posición actual** (`holding_since`): si se cerró y se volvió a comprar (META, NVDA),
  lo anterior es otra inversión (antigüedad, ventas, dividendos y TIR empiezan de nuevo).
- **Columna TIR (pendiente, decidido el 25/10/2026):** no se pone hasta que la mayoría de posiciones pase del año (hacia
  mediados de 2027); hoy saldría «–» en 8 de 12. Ya se calcula (`item.irr`, `None` con menos de un año): basta con una
  columna «TIR» a la derecha de P&L % que **sustituya a Invertido** (Valor − P&L € da lo mismo), con el mismo reparto
  de anchos en `estilos.html`, y quitar la TIR del globo de P&L %. Hoy va partido en % (comparar empresas) y € (lo que te
  afecta), cada uno ordenable. Sin menú ⋯ (se borra operación a operación en la ficha de la posición). Anchos por
  posición en `estilos.html` (suman el 100 %).
- **Invertido = lo pagado en euros** (`total_cost_eur`, cambio de cada compra), no títulos × medio al cambio de hoy: el P&L
  y la «Rent. latente» incluyen el efecto divisa y cuadran con su globo (acción + divisa, `pnl_price_eur`/`pnl_fx_eur`).
  Una operación a mano sin cambio guardado (Yahoo no respondió al apuntarla) lo recibe en el siguiente recálculo
  (`fill_missing_fx`, `utils/fx.py`); solo si Yahoo sigue sin dato se usa uno fijo (0,92 USD) en `rebuild_portfolio`.
- **Var. día € de mercado abierto:** en color y seminegrita, sin fondo (`eur-open`): no quita protagonismo al Hoy %. Lo
  distingue de lo demás que cerrado es «–» y el horario extendido va apagado y en cursiva.
- **Pre/Post en Contable:** columna estrecha y sutil a la derecha de «Hoy %» (`ext_col_th`/`ext_col`, como en la Base de
  datos): solo el % del pre/post-market (`ext_live`, desde ±1 %), icono en la cabecera, ordenable; oculta (`d-none`) si
  ninguna posición tiene dato.
- **Var. día € de EE. UU. con horario extendido:** discreta (apagada, en cursiva y con su icono):
  - antes de abrir, lo del pre-market;
  - tras el cierre (21/11/2026): la sesión como cualquier fila (negrita, su color) y, debajo y más pequeño, solo lo del post-market con
    su propio color (luna + importe); el total, en el globo. Así un día rojo con post-market al alza no parece todo pérdida; de madrugada (la sesión ya no es de hoy), solo lo del
    post-market, como el pre-market, para que las filas sumen lo de arriba. Vale hasta el pre-market siguiente
    (`next_premarket`, 4:00 en Nueva York), también el fin de semana: la misma ventana que las tablas (`ext_live`).
  - Solo desde ±1 % (`EXT_MIN_PCT`), como en las tablas: por debajo no hay cifra ni icono (la sesión corregida de hoy se
    queda, sin icono) y el total de Valor actual no lleva la línea del extendido.
  - Piezas: `ext_eur` (`_ui_macros.html`), `extEur` (JS), `ext_day` (`market_views.py`), `ext_day_eur` (`portfolio_views.py`).
  - En Seguimiento, solo con el periodo 1D (`live_day` en `thesis_views.py` pone `c.ext_day`).
- **Debajo del «hoy» de Valor actual:** el icono y lo que mueve el horario extendido. Con post-market, solo lo del post-market
  (la corrección, con su signo; el «hoy» ya está arriba) y el «hoy» ya sumado, en el globo (20/11/2026: sumado parecía una pérdida
  del post-market). Con pre-market sigue el «hoy» ya sumado. Lo mismo en la tarjeta «Mi Cartera» de Mercado.
- **Al ordenar por la variación del día:** todas juntas, por la cifra de su píldora (hoy o su última sesión).

## Otras piezas
- **Seguimiento, columna «Calidad» y notas (11/11/2026):** entre «Prev. 90 d» y «Resultados». Enseña la media de Normas y Veredicto (verde ≥ 8, rojo ≤ 5; globo con las dos) y su botón `›` abre a la vez cinco columnas ocultas (Foso, Audit., Direc., Norm., Verd.; `.pt-open`, `ptNotas()` en `js/posiciones.html`, se recuerda en `localStorage` `pos_notas_abiertas`). Las notas salen de `quality_notes_service` (solo claves actuales `franchise_score`/`audit_score`/`mgmt_alloc_score`; sin nota, «–»; la misma lógica que las columnas de notas de la Base de datos). **Media (13/11/2026):** el Veredicto de la media se recalcula con los pesos actuales, 40 % Foso / 30 % Dirección / 30 % Auditoría (`verdict_ponderado`), si están las tres notas; si no, el guardado. Es la misma media en Seguimiento, Listas y Base de datos; la columna «Verd.» sigue enseñando el del informe. La tabla pasa a 13 columnas (18 con las notas) con anchos por posición en `_cartera/estilos.html` (los de `.pt-open` son aparte).
- Seguimiento: columna «PER fwd» (a la izquierda de «CAGR est.»: precio sobre el beneficio esperado a 12 meses, de la caché de 12 h de `portfolio_raw`; verde ≤ 20x, rojo > 35x, «–» si se esperan pérdidas; los mismos umbrales que Fundamentales). La tabla tiene 12 columnas, con el nombre dentro de Activo (sin «Var. €»: el resultado en € del periodo, con divisa, va en el globo de la variación %) y sus anchos son **por posición** (`.tbl-pt th:nth-child(n)` en `estilos.html`, suman el 100 %): al añadir o quitar una columna hay que rehacer el reparto o alguna se queda a 0.
- Seguimiento: columnas «Prev. 90 d» (previsiones de los analistas), «Máx. 52s» (52 semanas y, debajo, apagado, histórico) y «Ampliar» (lo que falta para tu
  «Mi precio»; se edita ahí, ver `docs/pantallas/watchlist.md`).
- Liquidez (recuadro en Posiciones, ventana `#liquidez`, línea del Resumen): ver «Liquidez» en `app/CLAUDE.md`.
- **Top 3** (03/11/2026): junto al recuadro de Liquidez, una cifra discreta con lo que suman las 3 mayores posiciones (`overview.top5`); los nombres, en el globo. Sin color ni alertas (el detalle de concentración sigue en el Resumen).
- Tarjetas 1S–1A con el efecto divisa (`fx_eur`).
- Decisiones: ver «Operaciones» en `app/CLAUDE.md`. Informes: `informes.md`.
