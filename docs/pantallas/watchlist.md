# Watchlist

`/watchlist`. La tabla se carga aparte desde `/watchlist/tabla`.

## Tabla
- A todo lo ancho, en una tabla con dos pestañas (ver abajo).
- **Cabecera:** campo para filtrar por nombre o ticker (`?q=`), «Repasar niveles» y «Añadir» (panel con buscador y nota).
- **Qué entra:** Tier 1, Tier 2, las de las listas que sigues y las que tienen «Mi precio» (`tier_service.watch_candidates`).
  «Añadir» la pasa a Tier 2; «Quitar» (en ⋯, solo Tier 2 o añadidas a mano) la baja a Tier 3 (una descartada vuelve a
  quedarse sin nivel).
- **Una sola tabla** (20/11/2026; ya no hay pestañas «Precio objetivo» / «Universo»), por lo que falta hasta Barato: las que ya están
  en zona, primero; las «por valorar», fuera de la vista de serie salvo que tengan tu precio.
  - **Chips con la escala común** (filtro `?zona=ganga|barato|cerca|justo|caro|burbuja|valorar`, con recuento): `cerca` = a menos
    del 15 % de Barato; `valorar` = sin Barato fijado (con qué falta, en la columna Zona). Otro clic lo quita.
  - **Con mi precio** (`?miprecio=1`, en «Filtros»): solo las que tienen tu precio. La antigua `#objetivo` lo activa.
- **Empresa:** nombre arriba y ticker debajo (con los iconos de lista, nota y silenciada, todos grises).
- **Nivel:** Cartera (peso en el globo) / Tier 1 / Tier 2; si no, «Lista» o «–».
- **Columnas:** Empresa · Nivel · Precio · Día · (Pre/Post) · **Zona** · **Escala** · **Hasta Barato** · **Rent. est.** · Mi precio ·
  Resultados · ⋯. Compra y Máx. 52s ya no tienen columna: van en el globo de la escala.
- **Escala** (`scale_bar`): mini-barra con los tramos de la empresa (Ganga, Barato, Justo, Caro, Burbuja, de sus PER razonados),
  punto = hoy y marca morada = Mi precio (pegada al borde si está lejos). Sin Justo o corte, el resto va en gris.
- **Barato** = tu PER de compra de la valoración base × BPA a 12 meses (`exit_plan_service.entry_level`, 20/11/2026); el precio Ganga (18 %)
  va en el globo. Sin Barato fijado → «sin valorar» (ni distancia ni avisos). «Mi precio» es una columna aparte, solo tuya.
- **Avisos:** zona y «cerca» (Tier 1) se miden contra Barato, igual que los cambios de zona de la campana (`alerts_service`). El 20/11/2026 se
  descartaron una sola vez los avisos que salían de más al cambiar de base (`_baseline_barato`).
- **Hasta Barato:** el % que falta, o «en zona»: verde en zona, ámbar < 15 % (`NEAR_PCT`); el resto, gris. La rentabilidad estimada
  va en negrita, en verde solo si es ganga; el Día, en texto sin relleno.
  «Máx. 52s» en gris.
- **«Resultados»:** próxima presentación (misma fecha que la Agenda, sin IA): «en N d» hasta 30 días, después la fecha;
  ámbar si faltan 7 días o menos, y en negrita si faltan 2 o menos (hoy incluido). Vacío si no hay fecha.
- **Acciones (⋯):** confirmar mi precio, valoración, nota y quitar. La nota se edita en una ventana; si existe,
  sale un icono junto al nombre.
- **Barra de filtros** (20/11/2026), en dos grupos visibles + «Más filtros»:
  - **Mostrar** (`?mostrar=cartera,tier1,…`; de serie Cartera · Tier 1 · Tier 2 · Listas): qué niveles salen. «Tier 3» (22 empresas hoy) las
    añade a la tabla, solo para verlas: no avisan desde aquí (alertas, monitor y avisos siguen como antes). Sin nivel = «Listas». Tener «Mi precio»
    no hace que salga: la columna es un dato más y solo se filtra con «Con mi precio». `?nivel=tier1` de antes sigue funcionando.
  - **Zona** (`?zona=`): En zona (Ganga y Barato) · <15 % · Justo · Caro · Burbuja · Por valorar.
  - **Más filtros:** lista, rol, «Con mi precio» (`?miprecio=1`) y «Por revisar» (`?revisar=1`). El botón dice cuántos hay puestos.
- «Avisos» se pone en ámbar si hay alguno sin leer. El contador «n de m» solo sale si hay un filtro puesto.
- Al ordenar por otra columna, el tercer clic vuelve al orden de serie. En la columna Día, todas juntas por la cifra de su píldora.

## Columna «Mi precio»
- Un precio de compra puesto a mano, aparte de la valoración. En las de la cartera es el precio **para ampliar**.
- Se pone aquí, en la cabecera de la ficha y en Cartera → Seguimiento (columna «Ampliar»), con `editMyPrice`
  (`_base/js_helpers.html`).
- **Vigencia:** a los 90 días pide revisión (`MY_PRICE_REVIEW_DAYS`, reloj ámbar y aviso); a los 180 sin revisar
  (`MY_PRICE_EXPIRE_DAYS`, reloj rojo) deja de contar como «vigente» (sin avisos), sin borrarse. «Confirmar mi precio»
  (⋯) lo da por revisado sin cambiarlo. En la columna, lo que falta a tu precio.
- Se guarda en `asset.data['my_buy_price']` = {price, set_at}, con `/api/watchlist/{t}/mi-precio`, y se ajusta por splits.
- Historial en `asset.data['my_buy_price_log']` = [{date, price}] (None: lo quitaste): la IA del trimestral y el anual
  ve si llegó, si compraste y qué hizo la acción después (`report_service.waiting_entries`).
- Avisos:
  - `mi_precio` al alcanzarlo (grupo Comprar; en las de cartera, «Ampliar: …»);
  - `mi_precio_revisar` a los 90 días (`MY_PRICE_REVIEW_DAYS`). Se da por revisado guardándolo de nuevo, aunque sea el mismo.

## Paneles laterales
- **Avisos** (`watchlist_attention`): zona, cerca de compra (Tier 1), mi precio, corrección expirada, directivos y
  previsiones.
- **Monitor de precios:** también el Tier 2 y 3 que no está en la watchlist (`followed_monitor`).

## Otros
- «Repasar niveles»: ventana para pasar el Tier 1 y el Tier 2 de nivel.
- ⚠ junto al CAGR si los supuestos son optimistas (ver «Valoración» en `app/CLAUDE.md`).
- **Pre / Post** (EE. UU.): columna estrecha pegada a «Día» (solo la cifra; el icono, en la cabecera) con el pre-market o el post-market (desde ±1 %; en color del signo, en negrita desde ±3 %),
  ordenable; oculta si ninguna fila tiene dato. Uno u otro según la hora (`ext_live`): también el post-market de hoy, justo tras el cierre. La píldora de «Día» es siempre la última sesión.

## Plano calidad × precio (pestaña «Plano», `#plano`; 17/11/2026)
- Pestañas Watchlist | Plano en la cabecera. Un punto por empresa; clic → ficha. Filtros (23/11/2026), como selectores segmentados con recuento: **Nivel** `?plano=cartera|fuera|1|2|seg|dudas` (fuera = todo el seguimiento, sin la cartera; «Dudas» = estado 🤔, fuera de «Todas» y de serie) y **Cap.** `?cap=mega|large|mid|small` (capitalización en USD, `market_cap_service`; small incluye micro y nano, 24/11/2026; el globo de cada opción da el rango). Los recuentos tienen en cuenta el otro filtro.
  Todas las empresas llevan etiqueta: a la derecha; si pisa otra, debajo o encima (centrada en el círculo), y después a la izquierda. Al pasar el ratón por un punto se resalta su nombre.
- **Y (arriba, lo mejor):** nota global (`quality_notes_service.notes()["media"]`), de 6 a 10; por debajo de 6 no entra
  (`MIN_QUALITY`). **X (de más caro a la izquierda a más barato a la derecha):** precio / justo del plan de salida, logarítmico
  0,5×–2,0×. La cruz: calidad 8 y justo 1,0×; cuadrantes Comprar (buena y barata, arriba a la derecha), Esperar, Vigilar
  (floja y barata) y Revisar (floja y cara), con un tinte suave.
- **Entran** (`quality_price_map_service.points`): cartera y Tier 1-3 con los 10 informes hechos con Claude y al día
  (`ai_review_service.state`; la cartera entra con su valoración y nota aunque tenga informes por rehacer, y el globo lo avisa) y el Justo razonado en la ficha (`exit_plan_cfg.fair_multiple`). Sin IA; datos: `/api/watchlist/plano`.
- **Referencia «Barato ≈ 0,8×»** (21/11/2026): línea vertical discontinua en 0,8× el Justo; a su derecha, más barato. Es solo una
  referencia común: el Barato real es de cada empresa (~0,7× a ~0,97×; sale en el globo del punto y en el color). Se quitaron los trazos
  finos «hasta su Barato» de cada punto: metían ruido.
- **Fuera de escala:** por debajo de 0,5× el Justo (p. ej. NVDA) el punto queda en el borde derecho con su cifra real
  a la izquierda (`NVDA 0,46× ▸`).
- Color con la escala común (`exit_plan_service.zone`): verde Ganga/Barato, sin color Justo (horquilla), ámbar Caro, rojo Burbuja (≥ su primer corte). Relleno = cartera. Las de ticker numérico (Asia) llevan el nombre corto.
