# Noticias (radar) y Calendario

## Noticias
`/noticias?ticker=…&semana=…`. Vista en `thesis_views.py`, plantilla `news.html`; servicios `thesis_news_runner` y
`news_summary_service`.

- **UNA semana cada vez:** `?semana=` es el sábado del radar. De serie, la última; también «Semana anterior» y
  «Elegir semana».
- **Cartera y Seguimiento nunca se mezclan:** dos pestañas (`?grupo=seguimiento`), cada una con sus noticias, semanas,
  contadores y empresas. Elegir una empresa (`?ticker=`) abre su pestaña.
  - Cartera: radar propio de cada tesis (`radar_due`, ≥4/5); al lado, el resumen semanal, que solo cubre la cartera.
  - Seguimiento: una sola consulta conjunta el sábado, solo 5/5 (`tracking_due`); al lado, el radar conjunto
    (una línea por empresa).
- **Desde Tesis:** el distintivo de radar de cada tarjeta (el icono de antena con el número) abre un desplegable con los titulares muy relevantes (4/5 y 5/5 en rojo, con la flecha de impacto) y «Ir a Noticias» (`/noticias?ticker=…`, con `&grupo=seguimiento` si no está en cartera). No navega a la tesis.
- **Filtros de la lista** (en la dirección; se activan y se quitan pulsándolos otra vez, y se mantienen al cambiar de
  semana, empresa o pestaña):
  - nivel, solo en Cartera: «4/5» o «5/5» (`?nivel=4|5`; en Seguimiento todas son 5/5);
  - impacto: «Positiva» o «Negativa» (`?impacto=positiva|negativa`).
  Las direcciones las compone `url(...)` en `news_page`.
- **Tarjeta de noticia:** logo de la empresa (`/logo/{ticker}`; si no hay, se omite; los claros sobre transparente, como Uber, con fondo oscuro: `logo_service.is_light`) · empresa · fecha · paso, y a la derecha «4/5» (en rojo solo la 5/5) con la flecha de impacto;
  título, resumen y, al pie, el medio («Reuters · Radar del 31/10») con «Leída» y «Timeline» como acciones discretas.
  Lo no leído lleva una barra azul a la izquierda.
- **Medio (`thesis_news.source`):** lo da el radar (o, si falta, el título de la fuente de la búsqueda). En las noticias
  anteriores se muestra el dominio de la dirección; si es una redirección de Google, nada (`news_source`).
- **Orden:** primero las 5/5 y luego por fecha de la noticia.
- **Barra de controles:** un solo estilo sobrio de selector (activo = fondo suave y subrayado azul; el azul y el rojo,
  solo en cifras y flechas). Fila 1: Cartera/Seguimiento, Semana, Nivel e Impacto, con etiquetas pequeñas. Fila 2: empresas
  (sin el sufijo de bolsa: EVO, RMS; el ticker completo, en el globo) y, a la derecha, la semana, el número de noticias
  y «marcar todas como leídas». El filtro de empresas solo afecta a la lista de noticias.
- **Resumen semanal:** solo se guarda el de la última semana.
- **Reparto del ancho:** lista 5/12 y resumen 7/12, este en dos columnas para que quepa sin scroll. Los dos bloques
  tienen el mismo alto (`data-fit-fill` y el script de `news.html`).
- **Accesos:** el icono junto a «Inicio» y «Noticias →» en Mi Cartera.

## Calendario
Ventana sobre Mercado, en `_base/ventanas.html`. Datos de `/api/calendario` (`calendar_views.py`, `results_calendar`).

- **Leyenda como filtro:** pulsar Cartera, Favorito, Seguimiento, Dividendo o Macro deja solo esa categoría (otra vez, vuelven todas); con Ctrl o Mayús se apaga o enciende una sola. «Ya ocurrido» se apaga y enciende aparte. Se recuerda en `localStorage` (`calHidden`).
- **Lo que viene:** los próximos eventos.
- **Lo ya ocurrido del último año**, apagado y tachado (`past`, leyenda «Ya ocurrido»; `past_events`):
  - resultados presentados, con la sorpresa del BPA (de la caché de resultados, sin pedir nada);
  - dividendos cobrados (del libro de operaciones).
- **Macro y splits** (06/11/2026, `macro_and_splits` → `market_events_service.month_events`, lo mismo que la Agenda de la
  portada): tipos de la Fed y del BCE, IPC y empleo de EE. UU. (categoría «Macro», en gris, tras las empresas del día; el
  detalle da el dato y el anterior) y los splits anunciados de la cartera (✂, en Cartera). Desde la semana del día 1 hasta
  4 semanas por delante (Yahoo no da más); de lo guardado, renovado en segundo plano.
