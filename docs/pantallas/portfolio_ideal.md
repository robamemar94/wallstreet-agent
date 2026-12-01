# Arquitectura (antes Portfolio ideal)

`/ideal-portfolio` (`ideal_portfolio.html`, vista `ideal_portfolio_page` en `portfolio_views.py`). Entrada «Arquit.» del menú.
Los roles, sus rangos y sus plazas están en `config/portfolio_roles.yaml` (`portfolio_roles_service`); los motores, en
`config/portfolio_motors.yaml`. Cartera › Distribución no cambia: aquí no se repiten pesos, se mira lo ideal.

## Pestañas
- **Plano** (de serie, sin `#`; `_arq_plano.html`, `architecture_service`, 05/11/2026): ver abajo.
- **Por rol** (`#rol`): una columna por rol con su peso frente al rango; Candidatas | En cartera.
- **Asignar** (`#asignar`): todas las que pueden tener rol, con su selector de motor y de rol, y «Proponer rol con IA»
  (Flash, al pulsar).
- **Análisis** (`#analisis`, `_ideal_analisis.html`): el arquitecto de cartera.

## Plano (sin IA)
Pensado para mantener 20-30 años: pocas empresas, diferenciadas, sin cortar ganadoras.
- **Plazas:** como mucho `max_positions` (15) empresas, repartidas por rol (`slots`: 5/4/4/2). Se cambian con el botón
  «Plazas» (`POST /ideal-portfolio/plazas` → `settings['architecture']`, encima del YAML; las plazas no pueden sumar más que
  el máximo). Una posición de menos del 1 % (`RESIDUAL_PCT`) no ocupa plaza.
- **Motor económico** de cada empresa (`resolve_motor`): el elegido en Asignar (`assets.data['motor']`,
  `POST /ideal-portfolio/motor/{t}`), si no el que la lista en `tickers` del YAML, si no el de su industria de Yahoo.
  Regla: **dentro de un bloque, dos plazas no comparten motor** (se marca en ámbar).
- **Los rangos dirigen el dinero nuevo:** bloque por debajo → «aportar aquí»; por encima → «no aportar» (nunca «vender»).
  «Próximo dinero» = el bloque más por debajo y, si tiene plaza libre, su mejor candidata si puntúa en positivo; si no,
  «ampliar lo que tiene» (o «sin candidatas que encajen» si el bloque está vacío).
- **Candidatas por bloque** (las de ese rol que no tienes), puntuadas (`score`): motor nuevo en el bloque (+3, +1 si
  también en la cartera; −3 si lo repite), zona (ganga +3 … cara −2, sin valoración −1), veredicto − 7, correlación con la
  cartera por encima de 0,4 (resta), otra divisa si el USD pasa del 70 % (+0,5) y vendida en los últimos 12 meses (−1, con
  el icono ↺ y la fecha). El porqué, en el globo. Las que ya tienes puntúan igual (+3 por motor propio en el bloque, +1 si
  es el único de la cartera): así una candidata parecida no desbanca a una que ya está.
- **Correlaciones:** al abrir la página, solo con el histórico ya en caché (`price_monitor_service.cached_history`, sin ir a
  Yahoo; lo que no esté, sin correlación). Al pulsar «Analizar», se descarga lo que falte.
- **Señales** (no obligan a nada): pesa más de 1,5 plazas en QUALITY u OPTIONALITY («¿sigue siendo…?»), GROWTH con
  crecimiento esperado < 10 % («¿pasa a CORE?»), tesis debilitada o rota, residual.
- **Cambios posibles** (con las plazas llenas, en cualquier bloque; si no, solo en los bloques con motor repetido): la peor
  del bloque por su mejor candidata si la
  supera en ≥ 2 puntos, con el impuesto (IRPF del ahorro, `exit_plan_service.savings_tax`) y lo que tendría que rendir de
  más al año durante 10 años para compensarlo (`swap_cost`).
- **Ventas este año** frente al tope (`max_swaps_per_year`, 2): empresas vendidas del todo (`recent_sales`).
- El arquitecto de cartera (Análisis) recibe el plano resumido (`compact`) y sus reglas (apartado 2b del prompt).

## Análisis (arquitecto de cartera)
- **Botón «Analizar cartera»** (`POST /ideal-portfolio/analisis`): una consulta a Gemini Pro sin búsqueda (si falla, Flash),
  solo al pulsar, con confirmación. Unos 14.000 tokens de entrada; tarda 1-3 minutos.
- **Prompt:** `config/portfolio_architect.md` (se lee en cada llamada; editarlo no requiere reiniciar). El formato JSON de la
  respuesta (`SCHEMA`) y su limpieza (`normalize`) están en `portfolio_architect_service.py`.
- **Qué recibe la IA** (`build_context`): las posiciones (peso, P&L, rol, sector, país, divisa, notas de los análisis,
  métricas, CAGR y zona de la valoración base, veredicto y resumen de la tesis, pros y contras), las candidatas con rol
  (más ligeras, con la posición de la cartera a la que más se parecen), las lecciones fijadas y cifras ya calculadas:
  - **por bloque (rol)** y para la cartera: N efectivo (1/Σw²), la posición mayor y su % del bloque, reparto por sector,
    industria, país y divisa, y correlación media;
  - pares de la cartera con correlación ≥ 0,6.
  - Correlaciones con **rendimientos semanales** de un año: con diarios, las europeas frente a EE. UU. salen bajas por el
    horario.
- **Criterios del prompt:** función única por empresa; diversificación dentro de cada bloque por motor económico (≥ 3 motores
  en CORE/QUALITY, ninguno > ~50 % del bloque, ninguna posición > ~40 %), como orientación; los rangos del YAML son referencia;
  como mucho 5 cambios, con confianza y «me equivoco si…»; sustitutos solo de las candidatas (las ideas externas, marcadas).
- **Subpestañas** (`#analisis`, `#analisis-bloques`, `#analisis-posiciones`, `#analisis-motores`):
  - Diagnóstico: prioridades (la respuesta) | diagnóstico y diversificación real | fortalezas, debilidades y riesgos;
  - Bloques: una columna por rol con el peso hoy → propuesto, las cifras calculadas y la lectura de la IA (motor dominante,
    le falta, le sobra, cambio);
  - Posiciones: cartera + candidatas que entrarían, con acción (el porqué y «me equivoco si» en el globo), peso hoy →
    objetivo y, si cambió, la acción del análisis anterior;
  - Motores y huecos: motores con su peso, pares que se mueven juntos, redundancias, funciones que faltan y datos que faltan.
- **Guardado:** `settings['portfolio_architect_runs']`, los 8 últimos (`MAX_RUNS`), con las cifras que se le pasaron.
- Nada se aplica solo: ni roles ni operaciones.
