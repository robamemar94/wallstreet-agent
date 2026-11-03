# Watchlist

`/watchlist`. La tabla se carga aparte desde `/watchlist/tabla`.

## Tabla
- A todo lo ancho, en una tabla con dos pestañas (ver abajo).
- **Cabecera:** campo para filtrar por nombre o ticker (`?q=`), «Repasar niveles» y «Añadir» (panel con buscador y nota).
- **Qué entra:** Tier 1, Tier 2, las de las listas que sigues y las que tienen «Mi precio» (`tier_service.watch_candidates`).
  «Añadir» la pasa a Tier 2; «Quitar» (en ⋯, solo Tier 2 o añadidas a mano) la baja a Tier 3 (una descartada vuelve a
  quedarse sin nivel).
- **Dos pestañas** (en la dirección: `#objetivo` / `#universo`; de serie, Precio objetivo si hay alguna):
  - **Precio objetivo:** las que tienen tu precio vigente (`mira`), por lo que falta hasta él. Salen también las de
    cartera con precio para ampliar, aunque estén ocultas las de cartera. Sin los tramos de distancia.
  - **Universo:** el resto, por distancia al precio de compra de la valoración, con los tramos como chips (en zona, < 15 %,
    15–30 %, > 30 %, sin valoración; otro clic los quita).
  - La antigua `?distancia=mine` abre Precio objetivo.
- **Empresa:** nombre arriba y ticker debajo (con los iconos de lista, nota y silenciada, todos grises).
- **Nivel:** Cartera (peso en el globo) / Tier 1 / Tier 2; si no, «Lista» o «–».
- **Compra** y **Máx. 52s:** se ocultan por debajo de 1400 px de ancho.
- **Distancia a compra:** barra y % del mismo color, solo para lo que importa: verde en zona, ámbar < 15 %
  (`NEAR_PCT`); el resto, gris. El CAGR va en negrita, en verde solo si es ganga; el Día, en texto sin relleno.
  «Máx. 52s» en gris.
- **«Resultados»:** próxima presentación (misma fecha que la Agenda, sin IA): «en N d» hasta 30 días, después la fecha;
  ámbar si faltan 7 días o menos. Vacío si no hay fecha.
- **Acciones (⋯):** confirmar mi precio, valoración, nota y quitar. La nota se edita en una ventana; si existe,
  sale un icono junto al nombre.
- **Filtros** (nivel: Tier 1 / Tier 2 / Listas; lista, rol, por revisar, ocultar las de cartera): en la dirección; todos en el desplegable «Filtros». De serie **no salen las que solo son Tier 2** (sin Tier 1, lista, «Mi precio» ni añadidas a mano); el interruptor «Mostrar Tier 2» (`?tier2=1`) o el filtro Nivel = Tier 2 las enseña.
- «Avisos» se pone en ámbar si hay alguno sin leer. El contador «n de m» solo sale si hay un filtro puesto.
- Al ordenar por otra columna, el tercer clic vuelve al orden de serie. En la columna Día, todas juntas por la cifra de su píldora.

## Columna «Mi precio»
- Un precio de compra puesto a mano, aparte de la valoración. En las de la cartera es el precio **para ampliar**.
- Se pone aquí, en la cabecera de la ficha y en Cartera → Seguimiento (columna «Ampliar»), con `editMyPrice`
  (`_base/js_helpers.html`).
- **Vigencia:** a los 90 días pide revisión (`MY_PRICE_REVIEW_DAYS`, reloj ámbar y aviso); a los 180 sin revisar
  (`MY_PRICE_EXPIRE_DAYS`, reloj rojo) pasa de Precio objetivo a Universo, sin borrarse. «Confirmar mi precio»
  (⋯) lo da por revisado sin cambiarlo. En Precio objetivo, lo que falta a tu precio va en negrita.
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
