# Avisos

`/avisos` (antes «Alertas»; `/alerts` lleva aquí). La lista se pide a `/avisos/lista`.

Vista: `alerts_views.py` (`notices_context`). Servicio: `notification_service` (`collect`, `filter_of`, `FILTERS`).

## Lista
Todas las notificaciones de la campana, en una lista por días.

## Grupos (a la izquierda)
- Siete grupos, cada uno con su recuento: Comprar, Directivos y analistas, Resultados, Precio y Tu cartera; y, ocultos de
  serie, Otros (cambios de zona que no van hacia compra, y recuperaciones) y Noticias.
- Pulsar uno enseña solo ese (`?tipo=`).
- «Todo» enseña todos menos los ocultos con el ojo; eso se recuerda en `localStorage`.

## Encima de la lista
- Sin leer / todos, cartera / seguimiento, y un buscador por código, nombre o texto (sin tildes). Todo va en la dirección.
- Un índice de días (Hoy · Ayer · Esta semana · Este mes · Antes) que salta a esa parte. No filtra.

## Cada aviso
- Las alertas llevan la fecha en que empezaron, no la de su última actualización.
- Cada aviso dice si sigue **vigente**: desde cuándo y, al pasar el ratón, hasta cuándo (`VIGENTE_RULE`).
- Selector Vigentes / Sin leer / Todo (de serie, Vigentes).
- En Comprar, Precio y Otros, una línea por empresa: la última, y «×N» despliega las anteriores (`group_by_company`).
- **Resultados pendientes de revisar** (`new_results`, `review_ready`): la ✕ también está en los banners de Tesis y de la
  ficha de la tesis (`/api/theses/{id}/notices/dismiss`, misma clave del Centro: `notice_service.thesis_notice_key`, con
  la fecha de los resultados o el id de la revisión como `ref`: los del trimestre siguiente vuelven a avisar).
  Quitarlo lo quita en todas partes (Centro, Avisos, campana, globo de Tesis), pero la marca se queda hasta revisarlos:
  borde ámbar e insignia en la tarjeta de Tesis («Sin revisar» / «Revisión lista»), pestaña Resultados de la tesis, y
  cabecera y pestaña «Tesis» de la ficha de la empresa (`thesis_review_service.results_notices`). Las tesis en
  seguimiento (sin acciones) se marcan en gris.

## Al abrirse
Recalcula en segundo plano los avisos del Centro y de la Watchlist (sin IA).

## Tipo de aviso nuevo
Hay que darlo de alta en tres sitios:
- `KIND_LABEL`, `FILTER_OF_TYPE` y `VIGENTE_RULE` (`notification_service`);
- `NOTICE_TAG` (`_notices.html`).
- Los del plan de salida (`exit_trigger`, `exit_review` y `exit_near`, a ≤ 10 % del próximo corte, en Tu cartera; `exit_countdown` en Otros): ver «Plan de salida» en
  `app/CLAUDE.md`.
- Los de las lecciones (`lesson_averaging`; `lessons_alerts_service`): ver `app/CLAUDE.md`. Solo salen en
  «Otros» (apagado de serie): no van a la Bandeja y no suman en la campana ni en los globos (`MUTE_ATTENTION`).
