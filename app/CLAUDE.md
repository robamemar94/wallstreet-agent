# Conceptos de dominio (vistas y servicios)

Se carga al trabajar en `app/`. Las reglas generales están en el `CLAUDE.md` de la raíz y el detalle de cada pantalla en
`docs/pantallas/`.

## Dónde está cada cosa
- **Vistas y API:** las vistas HTML están en `interfaces/views/`; la API JSON, en `interfaces/api/` (prefijo `/api`).
- **Servicios:** en `application/services/`.
- **Vistas de la portada y del Seguimiento:**
  - `interfaces/views/portada_views.py`: Mi Cartera (`/api/centro/pulso`), Bandeja, Agenda, noticias de la semana y
    `/mercado/centro`;
  - `interfaces/views/seguimiento_views.py`: `positions_tracking`, `live_day` y `/portfolio/seguimiento`;
  - en `thesis_views.py` queda solo lo de Tesis, Noticias y logos, más los helpers que comparten (`portfolio_exposure`,
    `news_weeks`, `_card`…).
- **`interfaces/views/market_views.py`:** guarda lo común de precios, y lo importan las demás vistas y `price_scheduler`.
  - Caché y carga de precios: `INDEX_CACHE`, `ensure_prices_cached`, `get_currency_symbol`, `price_decimals`.
  - Pre/post-market: `refresh_extended_prices`; `ext_live` decide la ventana (una sola para todas las pantallas) y la usan
    `ext_quote`, `post_today` y `ext_day`.
  - Cifra del día de la cartera: `portfolio_day()`.
  - `/oportunidades` redirige a `/watchlist`.
- **`day_change()`** (`portfolio_views.py`): la variación del día de una posición. La usan Contable, la tarjeta del día y
  Seguimiento. Da `closed`, `last_pct` y `last_abs`.
- **Tareas en segundo plano:** `cache_warmer` (precarga cada 6 h), `price_scheduler`, el radar de noticias y los informes.
- **Histórico de precios** (`price_monitor_service.download_history`, caché de 30 min por conjunto de valores): si otra pantalla
  ya descargó un conjunto que incluye los pedidos, se recorta sin volver a Yahoo (`_from_cached_superset`). El hilo
  `cache_warmer.warm_history_in_background` renueva cada 25 min el conjunto mayor (cartera + tesis + watchlist + índice,
  `force=True`) para que Watchlist, Cartera y Portada no esperen a la descarga (03/11/2026).
- **Leer `assets.data` entero cuesta** (~25 MB de JSON en 236 empresas): para recorrer todas las empresas por nivel, silencio o
  «Mi precio» usa `tier_service.light_assets` (solo esos campos, con `json_extract`), no `query(DBAsset).all()`.

## Cambios de zona (alertas)
- Zonas de la escala común (`exit_plan_service.zone`: GANGA, BARATO, JUSTO, CARO, BURBUJA; «SOBRE BARATO» si no hay Justo
  fijado), guardadas en `last_zones_v2` (20/11/2026; antes `last_zones`, por CAGR 18/13/8 %). La primera pasada solo registra.
  Sin Barato fijado no hay zona ni aviso. Fijar o quitar el Justo cambia de/a «sobre Barato» sin avisar. Las alertas ya guardadas
  conservan sus nombres antiguos (BARATA, PRECIO JUSTO, CARA).
- Hace falta pasar un nivel por el 1 % del precio para cambiar de zona (`ZONE_MARGIN`).
- El mismo cambio de una empresa no vuelve a avisar en 30 días (`ZONE_COOLDOWN_DAYS`). El historial se limpia de esas
  repeticiones en cada escaneo (`drop_repeated_zone_changes`).
- Entrar en barato o ganga es «zona de compra» y enciende los globos.

## Avisos y señales
- `notice_service.track()` les da una clave estable y guarda leído/descartado en la BBDD (`/api/notices/seen`,
  `/api/notices/dismiss`).
- El recuento de no leídos **solo cuenta la cartera** (`data-held`). Si no hay ninguna de la cartera pero sí otras (de fuera
  de cartera, o cambios de valoración que no van hacia zona de compra), la campana muestra solo un punto naranja, sin número
  (`quiet` en `/api/notifications/count`).
- El globo de «Avisos» del menú enseña lo mismo que la campana. `pendientes` sigue en `/api/notifications/count`, pero ya no
  se usa para el globo.
- Leído / no leído va sincronizado sin recargar. Todo lo que marque leído o no leído tiene que pasar por esa función:
  - `markNotificationsRead` (`base.html`) lanza el evento `notif-read` ({keys, read}) y lo reenvía a las otras pestañas
    (BroadcastChannel);
  - la campana, la Bandeja de hoy y Avisos lo escuchan.
- Ese recuento aparece en varios sitios (lista, pestaña del Centro, Resumen, globo del menú, `/api/centro/pulso`). Si se
  cambia uno, hay que revisar los demás.
- **Señales del monitor de precios** (`notice_service.track`, 20/11/2026): el movimiento anormal del día (`kind=anormal`, ventana `1d`) no
  parpadea: una vez que salta, sigue toda la sesión aunque el precio vuelva a cruzar el umbral (`day_signals`). Descartar una señal en el Resumen
  la descarta también en la Watchlist, y al revés (`SIGNAL_SCOPES`, `mirror_dismissed_signals`).
- Para crear un tipo de aviso nuevo, ver `docs/pantallas/avisos.md`.
- Los avisos de resultados pendientes de revisar (`new_results`, `review_ready`) se quitan también desde Tesis con la clave
  del Centro (`notice_service.thesis_notice_key`); la marca de las fichas sigue hasta revisarlos.

## Copias de seguridad (`backup_service`)
- Una copia = un .zip en `data/backups/` (`alpha-flow-AAAA-MM-DD_HHMM.zip`) con una instantánea coherente de la BBDD (API de
  copia de SQLite, comprobada con `integrity_check` antes de guardarla), `config/`, `data/theses`, los CSV de operaciones, los
  JSON de operaciones/ledger y los ajustes. Lo que se puede volver a descargar (cachés, precios, logos) no entra.
- Sola: al arrancar y cada hora se comprueba, y si la última tiene más de 20 h se hace otra (`start_scheduler`, desde el arranque
  de `thesis_views`; no en los tests). Se guardan las 14 últimas y la última de cada mes del último año.
- `BACKUP_EXTRA_DIR` (en `.env`) duplica cada copia en otra carpeta (sincronizada o disco externo): es lo único que protege de
  perder el disco. Ajustes → «Copias de seguridad» enseña el estado y tiene «Copiar ahora» (`/api/backup/status`, `/api/backup/run`).
- Recuperar: `uv run python scripts/maintenance/backup.py restore <archivo>` extrae en `data/restore-<fecha>/` sin pisar nada.
- La copia de solo la BBDD al arrancar (`database.make_rolling_backup`) se mantiene como red de seguridad antes de las migraciones.

## Operaciones
- Se identifican con `tx_ref` (`fecha|tipo|acciones|precio`, en `decision_review_service`).
- En `assets.data` se guardan:
  - `tx_notes`: el porqué;
  - `tx_snapshots`: la zona de la valoración base y el veredicto de la tesis al operar (se guarda al añadir una operación).
- La pestaña Decisiones cuenta desde `performance.start_date` (la del Rendimiento). Deja fuera las empresas compradas antes
  y vendidas después (limpieza de la cartera vieja).
- Entrada por tramos = las compras de una empresa hasta que pasan 45 días sin comprarla o hay una venta.

## Lecciones de inversión (`lessons_service`, tablas `lessons` y `lesson_examples`)
- Reglas cortas sacadas de tus errores y aciertos, de la historia o de otros inversores. Pestaña «Lecciones» del Diario
  (`/diario#lecciones`); las fijadas forman el decálogo. Las escribes tú; la IA solo puede proponer (ver abajo).
- Estado: `hipotesis` (un solo ejemplo, puede ser casualidad) o `confirmada` (varios casos). Origen: `error` o `acierto`
  (también cuenta lo que se evitó, p. ej. no entrar en una empresa que no se entiende).
- Cada lección enlaza empresas de ejemplo (`lesson_examples`); la ficha de esas empresas la muestra arriba de su Diario.
- **Descartadas** (`discarded_service`, tabla `discarded_companies`): empresas que decides no comprar, con su cierre del
  día (ajustado, de `download_history`) y el porqué. El seguimiento (`tracking`) compara la acción con el S&P 500 desde
  entonces y se pide al abrir la pestaña, no al cargar el Diario. Solo empresas que ya estén en `assets`. Guarda también el
  cierre del S&P (`index_price`) para seguir pasados los ~18 meses del histórico.
- Las de partida las crea la migración `f5a7c2d91b38` como borrador para validar.
- **Avisos de las lecciones** (`lessons_alerts_service`, alcance `lecciones`; solo en Avisos → «Otros», apagado de serie: ni Bandeja, ni campana, ni globos; `MUTE_ATTENTION`): solo
  sobre lo que tienes y con datos ya guardados (sin descargas ni IA). Umbrales en Ajustes → «Avisos de las lecciones»
  (`settings['lessons']`, `lessons_alerts_service.thresholds`); las operaciones se guardan un minuto (`transactions`).
  - `lesson_averaging`: 3 o más compras seguidas a precio menor (ajustado por splits, desde la última venta), la última hace
    menos de 45 días y sin nota tuya desde la primera.
  - Ya existen aparte los de compra sin porqué y de concentración. El de múltiplo absurdo (`lesson_multiple`) se retiró el
    31/10/2026: lo hace el plan de salida.
- **La IA y el decálogo** (`report_service.ai_prompt`/`ai_comment`): solo en la revisión trimestral y la carta anual (Pro, ya
  corren solas por la excepción del usuario; sin llamadas nuevas). Recibe `lessons_service.decalogue` (fijadas y aceptadas),
  devuelve `lessons_applied` (se guarda en el informe) y `lesson_proposals` (hasta 2). Las propuestas se guardan con
  `proposed=True` y fuente `ia`; hasta que el usuario las acepta (`/api/lecciones/{id}/aceptar`) no entran en el decálogo,
  la ficha ni los prompts (nunca se aplica nada solo). Una propuesta descartada no se vuelve a proponer
  (`lessons_rejected` en settings). No se aplica al Director de Comparar (ignora a propósito precio y múltiplos) ni a la
  revisión de resultados de las tesis.

## Arquitecto de cartera (`portfolio_architect_service`)
- «Analizar cartera» en Portfolio ideal → Análisis: Gemini Pro, solo al pulsar. Prompt en `config/portfolio_architect.md`.
- La app calcula y le pasa la diversificación de cada bloque (rol) y de la cartera: N efectivo, mayor posición, reparto por
  sector/país/divisa y correlación de rendimientos **semanales** de 1 año. La IA no recalcula cifras: opina de motores
  económicos y decide (como mucho 5 cambios; sustitutos solo de las candidatas con rol).
- Se guardan los 8 últimos en `settings['portfolio_architect_runs']`. Detalle: `docs/pantallas/portfolio_ideal.md`.

## Arquitectura: plazas y motores (`architecture_service`)
- Como mucho 15 empresas (`max_positions`), en plazas por rol (`slots` en `portfolio_roles.yaml`; lo cambiado en pantalla,
  en `settings['architecture']`). Cada empresa tiene un motor económico (`config/portfolio_motors.yaml`, o
  `assets.data['motor']` elegido a mano). Dentro de un bloque, dos plazas no comparten motor.
- Los rangos de peso dirigen el dinero nuevo («aportar aquí» / «no aportar»); nunca proponen vender. Con las plazas llenas,
  solo cambios uno por uno, con su impuesto (`savings_tax`) y el rendimiento extra que necesitan.
- Sin IA ni descargas propias: usa las empresas del Portfolio ideal (`_ideal_companies`) y las correlaciones semanales del
  histórico ya en caché (`price_monitor_service.cached_history`).

## Diario de cada empresa (`company_notes_service`, tabla `company_notes`)
- Notas libres con fecha para cualquier empresa, en un panel lateral de la ficha, junto con las operaciones (su porqué) y
  lo de la tesis. Todas juntas, en la pantalla Diario del menú (`/diario`), con las operaciones sin porqué.
- Un solo porqué por operación: `asset.data['tx_notes']`. Lo que se anota en el Diario de decisiones de la tesis con
  una operación vinculada también se guarda ahí, si no tenía.
- La IA del trimestral y el anual recibe las notas del periodo (`notes_between`, `your_notes`) para juzgar tus razones,
  cuánto se movió cada empresa desde su primera nota y cada «Mi precio» que tuviste (historial `my_buy_price_log`): si
  llegó, si compraste y qué hizo después (`waiting_entries`: lo que costó apurar).

## Cuentas anuales (`financials_update_service`)
- El texto pegado de fiscal.ai se lee sin IA (`fiscal_paste_service.parse`); Gemini solo si no se entiende.
- Al pegar, `known_errors` repasa los errores conocidos de fiscal.ai y los apunta en los hechos de las cuentas
  (`accounts_notes`, los leen los informes) y en el mensaje:
  - EBITDA igual al EBIT con amortizaciones en la caja: se corrige;
  - BPA de céntimos redondeado a 2 decimales (XRF.AX, 23/11/2026): se rehace con beneficio / acciones si redondea a lo mismo;
  - deuda a largo mayor que todo el pasivo a largo: solo aviso, la causa cambia (16/11/2026: LAGR-B.ST deuda inflada,
    deuda neta/EBITDA 3,8x en vez de 1,5x; NEE deuda fuera del pasivo; VACN.SW bono que vence; ERF.PA híbridos). Se
    contrasta con la deuda neta que publica la empresa y se corrige a mano;
  - el no operativo que no cuadra no se toca (partidas intermedias de verdad en DGE.L, OMAB).
- Las cuentas pegadas de fiscal.ai (`full_audit_structure`) ganan el año nuevo solas desde Yahoo, solo con las cifras que
  cuadran en el año que ya tienes, y al volver a pegarlas se conservan los años antiguos (`merge`). Detalle en
  `docs/pantallas/ficha.md` (Finanzas).
- Tarea en segundo plano (arranca con las demás en `thesis_views`) y aviso `fin_update`.

## Noticias y radar
- Las noticias sueltas no avisan (ni globos ni punto de la campana). Se revisan con el resumen semanal, que sí es un aviso
  (`news_weekly`, grupo «Tu cartera»).
- No salen en Avisos ni en la Bandeja. Están en Noticias y en la ventana «N noticias esta semana» de la portada.
- El radar corre cada sábado desde las 8:00 (`RADAR_WEEKDAY`/`RADAR_START_HOUR` en `thesis_ai_service`) y repasa la semana
  hábil que acaba de cerrar.
- Corre igualmente en la semana de resultados (07/11/2026): la revisión de resultados solo lee el comunicado y la call, no
  busca noticias, así que no la sustituye.
- Las consultas a la IA van en paralelo (`THESIS_NEWS_WORKERS`, 3).
- Una consulta por tesis de cartera (≥4/5). Las de seguimiento, todas en una sola consulta conjunta y solo 5/5
  (`tracking_due`, `run_tracking_digest`); su resumen lleva `joint`. El resumen semanal solo cubre la cartera.

## Informes (`report_service`)
- Fotos fijas semanales, mensuales, trimestrales y anuales, guardadas en `settings` (`report:<W|M|Q|Y><periodo>`); el
  periodo en curso (`live_report`) se calcula al abrir, sin guardarse ni IA.
- Se generan solos, SIN IA. IA: comentario del mensual con botón; revisión trimestral y carta anual (Pro) solas en los
  nuevos (excepción a la regla).
- Al añadir una sección a los trimestrales/anuales, ponerla en `SECTIONS` (`backfill_sections` rehace los guardados).
- Detalle (cuándo se generan, secciones, `display`, `study_start`…): `docs/pantallas/informes.md`.

## Niveles (`tier_service`)
- **Qué hay:**
  - cartera;
  - Tier 1 «objetivo» = la estrella de favorita (`is_favorite`); lo que usaba las favoritas sigue igual;
  - Tier 2 «vigilancia» (`asset.data['watch_tier']='2'`);
  - Tier 3: estado ACCEPTED sin más (clave interna 'seg').
- **Agrupaciones:**
  - «Seguimiento» = T1 + T2 + T3.
  - La watchlist = Tier 1 + Tier 2 + las de las listas que sigues + las que tienen «Mi precio» (desde el 30/10/2026).
    «Añadir» la pasa a Tier 2 (solo si no está en la base de datos se apunta «a mano») y «Quitar» la baja a Tier 3.
- **Avisos:** todo lo que sigues avisa igual (zona, caídas, movimientos raros, compras de directivos). Además:
  - el Tier 1 avisa también de «cerca de compra»;
  - el Tier 3 avisa de caídas solo desde un 20 % (`TIER3_DROP_PCT`), salvo si tiene «Mi precio» (entonces está en la
    watchlist y avisa como el resto);
  - el Tier 3 (que no está en la watchlist: `followed_outside_watchlist`) no sale en su tabla, pero entra en sus avisos y
    su monitor.
- **Dónde se cambia:** selector en la ficha (`/api/ticker/{t}/nivel`) y «Repasar niveles» en la Watchlist.
- **Por aceptar** (`ready_to_accept`): empresa con veredicto y las cinco normas de calidad, aún pendiente. No es un
  aviso (ni Avisos ni Bandeja): pestaña «Por aceptar» de la Base de datos (aceptar como T1/T2/T3, dudas o descartar) y
  número gris en «BBDD» del menú (`ready_to_accept_count`, global de Jinja), que lleva a esa pestaña.
- Tier 1 recomendado ≤ 12.

## Listas (en el código, «theme»)
- Piezas: `theme_targets` y `/api/temas/anadir`.
- **De serie no meten nada en la watchlist.** Cada lista tiene «Seguir en la watchlist» (`theme_targets[id].watch`).
- **Objetivo** (posiciones y peso, para el progreso): opcional («+ Objetivo»).
- **Mejor candidata:** cada lista propone una, la que está en zona o más cerca y, a igualdad, la de más CAGR.
- **Silencio** (aparte de seguir):
  - una lista silenciada (`theme_targets[id].muted`) no avisa de sus empresas, salvo Tier 1, cartera, añadidas a mano o
    que estén en otra lista con avisos;
  - una empresa silenciada (`asset.data['muted']`, campana en la ficha) no avisa nunca;
  - `tier_service.muted_tickers()` se aplica en alertas, avisos, monitor de la watchlist y campana.
- **En la Base de datos** (abre en «Seguimiento»): pestañas por nivel y selección múltiple para añadir a una lista (nueva o
  existente) o cambiar el nivel.

## Tesis y valoración
- **Tesis:** `config/theses/<ticker>.yaml` (datos y reglas) + `.md` (texto). Los documentos fuente están en `data/theses/`.
- **Revisión de resultados con IA** (`thesis_review_service.run_review`, botón de la tesis):
  - qué resultados busca: `last_published` (lo de Yahoo o, si es más reciente, el calendario propio: ventas trimestrales
    que Yahoo no apunta). Solo cifras del periodo: si no se publica un dato ese trimestre, el KPI se omite;
  - al terminar queda «lista»: todo viene rellenado (KPIs en la ventana «Revisar KPIs y guardar», propuestas de KPIs y
    preguntas maestras, veredicto) y el usuario lo valida. No aplicar nada solo: lo quiere así a propósito.
  - cada revisión deja 3-5 comprobaciones para los próximos resultados (`next_checks`: qué, cifra que lo da por bueno,
    por qué, prioridad), por encima de los KPIs; la siguiente las responde una a una (`checks_result`: cumplido / no
    cumplido / sin datos). Se ven en la revisión y en la columna derecha de la tesis («Para los próximos resultados»);

  - el documento de la tesis (`.md`) crece por apartados, pero solo cuando los resultados cambian algo importante
    (`document_updates` del juez: `material` + textos por apartado existente; trimestre normal → nada). Se añade al final
    del apartado como «Actualización <periodo>» (`append_to_section`, copia en `config/theses/history/`, anotado en el
    timeline); no se reescribe lo que ya había. Lo aplica el usuario con un botón.
  - en la pestaña Resultados, todas las revisiones en una tabla y, en cada una, «Frente a <la anterior>»
    (`review_changes`: veredicto, KPIs que se mueven, hipótesis que cambian). En el cuadro de mando, la evolución por
    periodo con las cifras y el valor anterior junto al último (`evaluate_kpi` → `prev`).
- **Valoración:** un único caso base con selector BPA o FCF.
- **Escala de precio común (20/11/2026): Ganga · Barato · Justo · Caro · Burbuja**, la misma en Watchlist, Base de datos,
  Plano y ficha. Todo con los PER razonados de cada empresa, sin porcentajes comunes (`exit_plan_service.entry_level` +
  `zone`, etiquetas en `ZONE_LABELS`):
  - Ganga: ≤ precio al 18 % (la única con fórmula) y ≤ Barato; Barato: ≤ tu PER de compra (`buy_multiple`) × BPA a 12 meses del plan;
  - Justo es una horquilla: desde Barato hasta la mitad entre su Justo y su primer corte; Caro: hasta el corte; Burbuja: el corte o más;
  - sin PER de compra → «Sin valorar»; con Barato pero sin Justo fijado → «Sobre Barato» (gris), sin inventar un Justo;
  - Recortar ⅓ y Salir son acciones del plan: solo en lo que tienes (en la ficha, para lo demás el corte se dibuja como «Burbuja»).
  - Los avisos también (20/11/2026): cambios de zona (`alerts_service`), «zona de compra» y «cerca» de la Watchlist y la
    previsión al alza se miden contra Barato; sin Barato no avisan. Portada (agenda y Watchlist del día) y Listas usan
    `watchlist_views.entry_proximity`. Para que el cambio no soltara avisos, se hizo un paso único (`_baseline_barato`,
    `settings['watchlist_notices_basis']`) que descartó los que salían de más. Los descartados no vuelven mientras dure la situación.
    La foto de Decisiones (`decision_review_service.snapshot`) guarda también la zona de la escala (`scale`); «zona» = a precio ≤ Barato
    (las anteriores al 20/11/2026 son contra el precio al 18 %).
  - `entry_level` es ligero (`levels_only`: sin cuentas, cambios de divisa ni revisiones de estimaciones, que no cambian los niveles; una sola
    `bv.live`); la Base de datos lo calcula en paralelo. 77 empresas: ~0,7 s en frío de caché de disco.
- **Plan de salida** (`exit_plan_service`; pestaña «Valoración y salida» de la tesis y «Salida N×» en su franja; lo que falta
  para el próximo recorte, en la columna «Recortar» de Cartera › Seguimiento (del resumen guardado); en los gráficos de la ficha (Resumen y Valoración › Niveles
  de precio), los mismos niveles —Ganga, Barato, Justo, Recortar ⅓, Salir, «Mi precio»— que da `/api/ticker/{t}/precio-valoracion`
  (`levels`); solo se dibujan los que caen dentro de lo que se ve):
  - precio justo = el que da un 10 % al año con la valoración base (tu crecimiento y tu múltiplo de salida); ratio =
    precio / justo. Por encima de 1,0× no se amplía (regla del usuario);
  - dos escalones (02/11/2026): primer corte → recortar ⅓; segundo → salir (vender lo que quede). Sin núcleo. El plan
    propone y avisa; decide el usuario («No lo hago»). Cortes de serie 1,5×/2,0× (`DEFAULTS`; `settings['exit_plan']` y
    `exit:` del YAML los cambian, `exit: {valuation: false}` los apaga). Tesis ROTA o kill switch → vender todo;
  - toca tras 3 meses de cierres semanales por encima (`CONFIRM_DAYS`); en pausa si el beneficio está hundido (último
    BPA < 90 % de su máximo), acelera muy por encima del crecimiento supuesto (toca revisar el supuesto) o, sobre el BPA a
    12 meses, los analistas recortan sus previsiones un 10 % o más en 90 días (cíclicas: el PER sube por el beneficio esperado);
  - impuesto aproximado con el precio medio y los tramos del ahorro; referencias del múltiplo de salida: el que justifica
    el negocio (ROIC, tangible en las compradoras: `forensic_ratios_service.roic_history`) y la mediana histórica sin
    2020-21. Sin IA. Los cortes salen de una simulación 2019-2026 con 148 empresas (31/10/2026).
  - se guarda en `assets.data`: `exit_plan_state` (ciclo: acciones al pasar el primer corte; lo vendido cuenta como hecho),
    `exit_plan_last` (resumen) y, con «No lo hago», `exit_plan_declined` y `exit_plan_log` (con el porqué, también al
    Diario). Lo recalculan la precarga (`refresh_all`, cada 6 h) y la página de la tesis;
  - avisos (alcance `salida`, desde el resumen si es de hace ≤ 8 días, sin descargas): `exit_trigger` (recortar, vender o
    plazo vencido), `exit_review` (en el corte, en pausa) y `exit_near` (a ≤ 10 % del próximo corte, `NEAR_PCT`) en «Tu
    cartera»; `exit_countdown` (cuenta atrás) solo en Otros.
    Sustituye a `lesson_multiple`. Si Yahoo no da los cierres, no se guarda nada (no se cierran avisos). «No lo hago» a
    un escalón no silencia el siguiente; vender todo (o comprar más) reinicia el ciclo;
  - **base de los múltiplos:** el BPA a 12 meses de los analistas; en una cíclica en pico se puede medir sobre el BPA real de
    12 meses («Medir sobre el BPA real», `exit_plan_base` = "ttm" en `assets.data`, solo en la ficha, no va al YAML; etiqueta
    «PER TTM»). Si la estimación de los analistas está en otra escala que el BPA real (más de 4×, `UNIT_RATIO`: ADR como OMAB),
    no se usa ni en la valoración base (año en curso) ni como base del plan (11/11/2026). Un ADR que ya estima en la moneda de
    cotización (TSM: cuentas en TWD, estimaciones en USD) no se reconvierte (`analyst_eps_estimates`, 23/11/2026);
  - **por empresa, con o sin tesis (10/11/2026):** justo y cortes se ajustan en la ficha › Valoración base (`exit_plan_cfg` en
    `assets.data`; `exit_cfg`, `validate_cfg`, `save_cfg`). Vacío = automático (justo al 10 % con tu valoración; cortes 1,5×/2,0×).
    Una sola fuente en las dos pantallas: con tesis, `save_cfg` reescribe también el bloque `exit:` del YAML (con evento en
    el timeline) y `import_spec` copia el `exit:` del YAML a la empresa (`sync_from_thesis`: el YAML editado a mano manda).
    Mientras la empresa no tenga `exit_plan_cfg`, vale el `exit:` de la tesis. API: `GET/POST /api/ticker/{t}/salida` y
    `POST …/salida/no-lo-hago` (`full_plan`, `plan_json`). `valuation` y `deadline` siguen solo en la tesis.
  - por tesis (`exit:` del YAML; la importación lo guarda en `extra`): `fair_multiple` (el justo del plan: manda sobre la valoración base) y `trim1_multiple`/`trim2_multiple` (mandan
    sobre 1,5×/2,0×), razonados con datos reales (historia propia sin 2020-21, crecimiento, ROIC, volatilidad). Las
    empresas en BPA se miden sobre el BPA a 12 meses (`forward_metric`, estimaciones de los analistas); las de FCF y las que
    no cuadran (ADR), sobre el año en curso. Puestos el 02/11/2026 en las 11 tesis de cartera, con su `rationale`. El bloque
    va delante de `pillars:`: añadir KPIs (`thesis_changes_service`) escribe al final del YAML;
  - la revisión de resultados (botón) revisa también esos múltiplos en la misma consulta: recibe el `rationale`, las
    reglas y tu crecimiento y salida de la valoración base, y propone `exit_plan` (change, cifras y nuevo porqué) solo si
    cambia lo que justifica el múltiplo, nunca por la cotización. «Aplicar» (`/api/theses/{id}/exit/apply`) reescribe el
    bloque del YAML (`set_yaml_exit`), reimporta y lo anota en el timeline con el antes y el después;
  - plazo de prueba (`exit: {deadline: {date, kpi, text}}` en el YAML): pasada la fecha sin ese KPI en verde → «vender o
    revisar la tesis» (`trial`). Los «No lo hago» salen en el trimestral y el anual (`report_service.exit_declines`).
- **BPA ajustado de los analistas** (21/11/2026, ISRG): si la empresa publica BPA ajustado, la valoración y el plan se miden
  en esa escala (múltiplos pasados con la proporción ajustado/contable), sin fijar años a mano. Al guardar o revisar la valoración
  se guarda esa diferencia (`basis_gap_pct`, la de `analyst_eps_estimates`); si la proporción cambia un 10 % o más (como mucho una vez al año: es la del último ejercicio cerrado)
  (`BASIS_DRIFT_PCT`) y la diferencia era ≥ 10 %, aviso `basis_drift` (alcance `valoracion`, Tu cartera; `basis_notices`,
  solo con las estimaciones en caché). Fuera: escalas de más de 4× (ADR, unidades) y lo que todo mide sobre el BPA real.
- **Supuestos frente a lo real** (`valuation_reality_service`):
  - compara con el crecimiento de la métrica por acción a 3/5/10 años y con el múltiplo real (cierre de año / métrica;
    media 5 a, mediana 10 a);
  - **moneda** (03/11/2026): si las cuentas van en otra moneda que la cotización (Accelleron: USD y CHF; EVO: EUR y SEK),
    la métrica se convierte con el cambio medio de cada año (`fx_by_year`; antes el múltiplo salía un 20 % más bajo o
    absurdo, 251x en EVO). Si el último ejercicio no cuadra con el BPA/FCF de 12 meses de Yahoo (ADR: OMAB; las
    cuentas son por acción ordinaria y el precio por ADR), el múltiplo no se compara (`TTM_TOLERANCE`); el crecimiento sí;
  - los clasifica en conservador / ajustado (hasta +5 pp o +20 % de múltiplo) / optimista;
  - se ve en la pestaña Valoración (bajo cada supuesto y en la casilla «Supuestos»);
  - solo si son optimistas sale también en Señales, con un ⚠ junto al CAGR de la Watchlist, y añadido a los avisos de zona
    o cerca de compra. No hay aviso propio.

## Rendimiento, previsiones y divisa
- **Rendimiento y alfas:**
  - todas las alfas van contra el índice de `performance.benchmark_ticker` (SPY: el S&P 500;
    `performance_service.reference_benchmark`);
  - con menos de un año de historia no se anualiza (`annualized()`) y el CAGR sale «—»;
  - el MSCI World queda solo como línea y columna informativas.
- **Previsiones de los analistas** (`estimate_revisions_service`, yfinance `eps_trend`, caché 24 h, en la precarga):
  - el cambio en 7/30/90 días del BPA esperado del año que viene;
  - aviso `estimate_cut` si cae ≥ 5 % en 90 días (cartera en el Centro, Tier 1 en la Watchlist);
  - aviso `estimate_rise` si sube ≥ 5 % en una Tier 1 en zona o cerca de compra.
- **Efecto divisa:**
  - `portfolio_changes` da `fx_eur` por periodo: lo que movió el cambio; el resto es lo que hicieron las empresas en su
    moneda;
  - sale en las tarjetas 1S–1A de Cartera y en el «Resultado» de los informes (`backfill_fx` rellena los viejos).
- **Multidivisa:** cambio de divisa automático con yfinance. Los importes de la cartera se muestran en €.
- **Cambio de cada operación a mano:** si Yahoo no responde al apuntarla, `rebuild_portfolio` lo reintenta y lo guarda
  (`fill_missing_fx`, `utils/fx.py`).

## Comisiones estimadas (`broker_fees`)
- Una operación a mano con comisión 0 recibe la estimada al recalcular. Una sola cuenta para el recálculo, el P&L de las
  ventas y el formulario de operación (`/api/portfolio/fee_estimate`).
- El usuario tiene IBKR con tarifa **escalonada** (EE. UU.: 0,0035 $/acción, mín. 0,35 $, máx. 1 %, más ≈ 0,0005 $/acción
  de tasas; la conversión de divisa va aparte). Los ajustes guardados (`settings['brokers']`) mandan sobre `DEFAULTS`.
- Brókeres: las de DEGIRO vienen del CSV con la comisión real; EVO, GOOGL y SBET están en DEGIRO, el resto en IBKR.
  `AUTO` = IBKR desde 2026.

## Liquidez del bróker
- Piezas: `cash_service`, `settings['cash']` y las rutas `/api/portfolio/liquidez…`.
- Es una cuenta en euros. Se parte de un saldo apuntado («Ajustar saldo» = ancla), y desde ahí:
  - las compras restan;
  - las ventas y los dividendos (netos de retención en origen) suman;
  - el usuario apunta aportaciones y retiradas.
- Aviso `cash_deposit` el día 1 de cada mes («¿cuánto añades?»), hasta que hay una aportación de ese mes.
- Solo se ve en Cartera, con el patrimonio = cartera + roboadvisor + liquidez. El valor, la rentabilidad y los pesos siguen siendo solo
  de lo invertido.
- Sí entra en:
  - Distribución → «Por divisa» (como euros) y su indicador «% del patrimonio»;
  - Rendimiento, como curva aparte «Con liquidez» (`cash_service.patrimony`, desde el saldo de partida), con la cifra
    «Coste de la liquidez».

## Roboadvisor (`robo_service`, `settings['robo']`, `/api/portfolio/roboadvisor…`)
- MyInvestor como una cesta de 7 fondos indexados (ISIN y símbolo de Yahoo en `FUNDS`; el Pacific ex-Japan cotiza en USD).
  No se sabe cómo reparte cada aportación, así que se lleva el valor total.
- **Foto real** = lo que dice MyInvestor (valor de mercado y capital invertido), a mano o pegando su resumen
  (`parse_summary`: saca también el valor de cada fondo → los pesos, y la rentabilidad de cada año).
- **Entre fotos se estima:** valor de la foto × lo que han hecho sus fondos (liquidativo de Yahoo ponderado; caché 6 h) +
  cada aportación del plan desde su fecha. Sin liquidativos, solo suma aportaciones (`complete` = False).
- **Aportación mensual** con historial (`plan`: desde AAAA-MM, importe, día): cambiarla no reescribe meses anteriores.
  El usuario aporta 900 € el día 3 (25/10/2026).
- Aviso `robo_adjust` desde el día 10 hasta que hay una foto posterior a la aportación del mes. Cada foto guarda lo que se
  estimaba (`est`) para ver el desvío.
- **Historia:** aportaciones registradas (`contributions`: real / estimado; desde la última, las del plan) y la tabla de
  MyInvestor (`monthly`: ganancia y % de cada mes; `annual`: total, % e índice). Valor a fin de mes = invertido + ganancia
  acumulada (`series`); el mes en curso, con la estimación. TIR con todas las aportaciones (`xirr`).
- Pantalla propia `/roboadvisor` (ver `docs/pantallas/roboadvisor.md`); en Cartera solo suma al Patrimonio del Resumen.
  La renta fija del usuario se dejó fuera (25/10/2026).

## Mínimos que exigimos (`minimums_service`, 16/11/2026)
- Lo que no toleramos, sea cual sea la nota. Sin IA: cuentas guardadas (`forensic_ratios_service.minimum_metrics`, las
  mismas cifras que los pilares) y notas de los informes. Las notas miden calidad; los mínimos solo marcan lo intolerable.
- Incumple si:
  - crecimiento: FCF por acción y BPA < 6 %/año (CAGR de medias de 3 años, hasta 10, desde el último salto anómalo de
    acciones y su primer dato; < 5 años = sin datos). Un BPA o FCF que pasa a negativo incumple. Por acción: la dilución
    ya va descontada, así que no hay mínimo de dilución;
  - foso: Franquicia ≤ 5, o Pilar 1 < 1.0 con Franquicia ≤ 6;
  - rentabilidad: ROIC medio con fondo de comercio < 10 % y ROIIC 5 a < 10 %, salvo FCF por acción ≥ 12 %/año (prueba por
    acción de los compradores en serie);
  - deuda: deuda neta / EBITDA > 3x el último año con EBITDA (o EBIT + amortizaciones) y de media en 3;
  - veredicto: lo descarta (`verdict_rejection`). Los descartes de otros informes, solo «a revisar».
  - «A revisar» también si el abogado del diablo saca ≤ 5/10 (`MAX_DESTROYER`, alta vulnerabilidad; 19/11/2026): no
    incumple ni cambia notas; en una de cartera, aviso `destroyer_low` (Tu cartera) mientras siga ≤ 5.
  - Sin rentabilidad ni deuda: bancos, aseguradoras (no corredores), bolsas con cámara de compensación y fabricantes con
    financiera propia (`OWN_FINANCE`: Deere, Caterpillar…).
- Marca en la ficha (junto a la nota; en el globo, el detalle y lo que queda «sin datos»); en la Base de datos no (ensucia
  la tabla, decisión del usuario). Aviso `min_fail`, uno por empresa y solo de la cartera; vuelve a avisar si cambia lo que incumple.
- Mira el pasado: una empresa que sale de un bache (MIPS) puede incumplir crecimiento aunque se espere mucho; es una
  señal para mirarla, no un descarte automático.

## Criba de calidad (`criba_service`, `config/criba.yaml`, 20/11/2026)
- ¿Pasa la empresa tus normas? Sin IA ni descargas: combina las notas ya guardadas (Veredicto, Franquicia, Dirección,
  Auditoría, abogado del diablo y los 5 pilares). Complementa a los mínimos (que miran las cuentas); no los sustituye.
- Resultado: `pasa` (no se enseña), `revisar` (gris), `construccion` (ámbar) o `no_pasa` (rojo), con los motivos. Solo en el Resumen de la ficha.
- **Líneas rojas** (con una basta): Veredicto o Normas < 6,5; Pilar 2 < 1,5 («crece poco»: el foso no lo compensa; el
  Pilar 2 ya mezcla trayectoria y pista). El motivo de descarte que escriben los informes no descarta aquí (como en los
  mínimos: «a revisar»).
- **Combinaciones** (descartan juntas, no por separado): foso flojo + riesgo alto, foso flojo + ROIC bajo (se compensa con
  Pilar 5 ≥ 1,5: compradoras en serie), dirección floja + deuda, cuentas dudosas + dirección floja. Foso erosionándose =
  foso flojo, nunca descarte solo (el informe puede decir «ligeramente»).
- **Foso en construcción:** Pilar 2 ≥ 1,7 + tendencia «ensanchándose» + pista no corta perdona las combinaciones de foso.
- **A revisar** (`revisar`, gris; 20/11/2026): pasa pero sin destacar: Veredicto y Normas < 7,5 a la vez (`justito`). No es
  descarte. No se cuentan temas medianos (cuenta dos veces lo que el Veredicto y las Normas ya integran; marcaría a
  empresas irregulares como MELI o MIPS). Ametek está justo en el borde (Normas 7,5); el corte se calibra con ejemplos.
- Orden de resultado: no pasa → en construcción → a revisar → pasa.
- Umbrales en el YAML; la tendencia del foso la pasa la vista (`moat_summary`). Se calibra con ejemplos del usuario en el
  banco `CASOS` de `tests/test_criba.py`: añadir una fila por cada caso nuevo.
- **Solo juzga lo hecho con Claude** (20/11/2026, decisión del usuario: «olvida los hechos con Gemini»): exige que sus 9
  informes (`REQUIRED`: veredicto, franquicia, dirección, auditoría y los 5 pilares) sean de Claude
  (`ai_review_service.source`); si alguno es de Gemini o falta, no devuelve nada (`state` None, no sale chip). El abogado
  del diablo de Gemini se ignora. Las notas viejas de Gemini daban falsos descartes (Apple con Pilar 2 = 0,0). La criba
  aparece sola a medida que se rehacen empresas con la skill `informes-claude`. No mira si el prompt es anterior al
  cambio de `PROMPT_UPDATES` (letra V de la cola): son de Claude.

## Informes de IA de la ficha (`agents/`, `interfaces/api/analysis_api.py`)
- Orden: auditoría → franquicia y dirección → abogado del diablo (opcional) → veredicto → valoración y tesis. Normas: 5 pilares
  sueltos (`rules_pilar1..5`); el contexto de normas para otros agentes sale de ellos (`rules_context`).
- Auditoría forense: 3 analistas en paralelo (resultados, balance, caja), cada uno con su estado como foco y los otros
  dos para cruzar, y una síntesis (Pro) con las cuentas y los cruces entre estados. VC/PE: un solo agente (Pro).
- Las cifras que ven los agentes: `get_enriched_audit_context` = síntesis forense + cuentas (en millones, 10 años + LTM)
  + ratios forenses calculados en Python (`forensic_ratios_service`). Los agentes no deben recalcularlos.
  La auditoría forense también lee las cuentas de `full_audit_structure` (`audit_statements`), no el texto pegado
  (`manual_audit_raw` solo trae las columnas del último pegado). Al pegar, «Dec '25» sobre «2025» es el mismo año (`merge`).
- Cada contexto entra **una sola vez** en cada prompt (también ojo con `` `{x}` `` entre backticks: se expande).
  Lo vigila `tests/test_agent_prompts.py`.
- Aguas abajo del director (tesis, abogado del diablo) franquicia y dirección van condensadas (`condensed_report`).
- El abogado del diablo va **antes** del veredicto (ataca franquicia, dirección y auditoría): así el director, la
  valoración (escenario pesimista) y la tesis («Respuesta al abogado del diablo») lo usan sin regenerar nada.
  Veredicto, tesis y valoración solo le llegan si son de la misma ronda (posteriores a auditoría, franquicia y dirección;
  `fresh_downstream`): al rehacer, los viejos anclarían su juicio.
- Normas de Calidad: las de serie en `config/quality_rules.yaml`; las del usuario, en settings `custom_evaluation_rules`
  (Ajustes). La norma del usuario manda: las tareas `rules_pilarN_task` son un esqueleto común (`rules_pillar_method`
  en `prompts.yaml`). Cada pilar recibe sus métricas ya calculadas (`pillar_metrics_markdown`: CAGR, ROIC medio, ROIIC…)
  y solo sus cuentas (`PILLAR_STATEMENTS`). La nota se guarda siempre como «X.X/2.0» (`pillar_score`).
  **Pilares independientes (12/11/2026):** no reciben la síntesis de la auditoría ni notas de otros informes
  (`pillar_context`); si no, el veredicto, que pesa auditoría y normas, contaría dos veces la misma opinión. Sí reciben
  los hechos de las cuentas (`assets.data['accounts_notes']`, `accounts_facts`): partidas puntuales y cambios de
  presentación apuntados al cargarlas (datos, no juicios).
- **Franquicia y dirección, sin anclaje (16/11/2026):** reciben cuentas, ratios, métricas de los pilares y hechos de las cuentas
  (`independent_context`), no la síntesis de la auditoría (su nota y veredicto). El abogado del diablo y el director sí
  la reciben (`get_enriched_audit_context`, que desde el 18/11/2026 lleva también los hechos de las cuentas: así la
  valoración y la tesis no valoran sobre un FCF inflado por reservas o SBC). El director no vuelve a restar lo que el informe de un pilar ya descontó.
- **Dirección y capital (16/11/2026):** rúbrica de tres partes con escala anclada en datos: A resultados por acción
  (50 %: ROIC total frente al coste de capital del 8-10 %, ROIIC, FCF y BPA por acción, acciones netas), B destino de la
  caja en 10 años (30 %: compras, recompras, dividendos, deuda) y C alineación e integridad (20 %, del informe de
  `management_specialist`, que no pone nota). Nota = 0,5·A + 0,3·B + 0,2·C, no más de A + 1,5; cada hecho cuenta una vez.
  **Giro reciente (18/11/2026, UBER):** la que nunca había superado el coste de capital y lleva 2 ejercicios + LTM con
  ROIC ≥ 10 % y beneficio operativo al alza (ROIIC 5 a > 20 %, FCF positivo, sin dilución) se juzga en A por el nivel reciente con una banda
  menos, y en el Pilar 3 puntúa 1.0, hasta cumplir los 4 años. No movió `PROMPT_UPDATES`: no reabre las ya hechas.
- **Pilar 2 = trayectoria + pista (19/11/2026):** dos agentes en paralelo y sin verse (`run_growth_pillar`): la
  trayectoria (`rules_pilar2_task`, parte A de la norma) da la nota; la pista (`rules_pilar2_pista_task`, parte B:
  mercado servible, cuota, crecimiento que viene frente al consenso, techo que ya factura) solo pone tope (2,0/1,5/1,0/0,5).
  `combine_growth_pillar`: nota = la de A, como mucho el tope; textos, pros, contras y descartes, juntos. Para el resto de
  la app sigue siendo un solo `rules_pilar2`; las dos partes, además, en `rules_pilar2_parts` (nota, tope, clase de pista
  y crecimiento por acción, de `<pista>`/`<crecimiento>` del resumen de B) para las sub-pestañas de la ficha
  (`growth_pillar_view.render_html`, también como `result_html` de la tarea). La parte A tiene además aceleración sostenida (3-5 años buenos, como mucho
  1,5) y cambio de perímetro (juzga lo que queda; sin cifras, como mucho 1,0).
  **Situación especial** (`<situacion tipo revisar>` en el resumen de A → `rules_pilar2_situation`: tipo, causa, AAAA-MM):
  no cambia la nota; sale en la ficha, en `rules_context` (el Veredicto no resta otra vez) y en el globo del mínimo de
  crecimiento (sigue incumpliendo). La norma del Pilar 2 de la BD (Ajustes) se actualizó con la del YAML. Ni esto ni los
  cambios del foso (pista al ritmo que viene, ROIIC, indicador de tendencia, segmento que da el beneficio) movieron
  `PROMPT_UPDATES`.
- Crews de dos agentes (franquicia, dirección): `merge_crew_outputs` une las dos salidas; solo la segunda lleva `<resumen>`.
- **Rehacer con Claude** (`ai_review_service`, desde 09/11/2026): los informes de Gemini se rehacen poco a poco con la
  skill `informes-claude`. Sin tabla propia: quién hizo cada informe sale de `<tipo>_usage.models` y la fecha, de
  `analysis_tasks` (las de Claude llevan «_claude_» en el id). Cuenta los 10 del estudio y las normas. Cambio de prompt (`PROMPT_UPDATES`, 16/11/2026: Dirección, abogado del diablo, Veredicto y Pilares 3 y 5): los de Claude
  de antes de esa fecha cuentan como por rehacer (letra V; fecha de cada informe en `analysis_tasks`, `report_dates`). Cola: cartera →
  Tier 1 → 2 → 3 → Dudas (24/11/2026, las que no tienen nivel); dentro, primero las empezadas y luego lo más antiguo; se ve en la pestaña «Rehacer IA» de la Base de datos (columna «Con Claude»)
  y con `claude_reports.py cola [N]`.
  **Pista pendiente (25/11/2026):** un Pilar 2 de Claude sin `rules_pilar2_parts.runway` (hecho antes de la pista) sale con
  una **P** en su lugar de la columna de normas (`CPCCC`) y se queda en la cola aunque esté 10/10 (`runway_missing`). No quita
  el «al día» (`complete`, `source`): la criba y el Plano siguen igual. Se rehace solo la pista: `prompt T rules_pilar2_pista`
  → `save T rules_pilar2 <trayectoria> <pista>` (la trayectoria se reconstruye de lo guardado, no se rehace).
