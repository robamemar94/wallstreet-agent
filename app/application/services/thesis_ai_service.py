"""
Utilidades de IA para las tesis (llamadas a Gemini con Google Search y control de si buscó de verdad) y el
radar semanal de noticias: búsqueda + clasificación por materialidad (solo ≥4/5), cubriendo desde el último radar.
Todas las tesis van alineadas: una vez por semana, el sábado a partir de las RADAR_START_HOUR, cuando ya ha cerrado
la semana hábil (de lunes a viernes) que repasa.
La revisión de resultados está en thesis_review_service.
"""
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from utils import llm_usage

logger = logging.getLogger(__name__)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
NEWS_INTERVAL_DAYS = 7
NEWS_MAX_WINDOW_DAYS = 31  # si hace mucho del último radar, no buscar más atrás de esto
NEWS_MIN_MATERIALITY = 4   # solo noticias muy relevantes para la tesis
TRACKING_MIN_MATERIALITY = 5   # consulta conjunta de las tesis en seguimiento: solo lo que puede cambiar la tesis
RADAR_WEEKDAY = 5          # el radar semanal va el sábado (lunes = 0): repasa la semana hábil que acaba de cerrar
RADAR_START_HOUR = 8       # a partir de esta hora
STATUS_VALUES = ("green", "amber", "red")
IMPACT_VALUES = ("positive", "negative", "neutral")


def extract_json(text: str) -> Dict[str, Any]:
    """Extrae el primer objeto JSON de la respuesta (el modelo a veces lo envuelve en ```json o añade texto)."""
    if not text:
        raise ValueError("Respuesta vacía del modelo")
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("La respuesta del modelo no contiene JSON")
    return json.loads(text[start:end + 1])


def parse_json_or_repair(client, text: str, model: Optional[str] = None) -> Dict[str, Any]:
    """Parsea el JSON de una respuesta; si está mal formado (p.ej. comillas sin escapar al citar una transcripción),
    una llamada barata (Flash, sin búsqueda) lo corrige sin cambiar el contenido."""
    try:
        return extract_json(text)
    except ValueError as first_error:
        from google.genai import types
        logger.warning("JSON mal formado (%s); reparando", first_error)
        fixed = client.models.generate_content(
            model=model or GEMINI_MODEL,
            contents=("Este JSON no es válido. Corrige SOLO el formato (escapa comillas internas, comas, llaves) sin cambiar "
                      f"ni resumir el contenido y devuelve ÚNICAMENTE el JSON:\n\n{text}"),
            config=types.GenerateContentConfig(temperature=0),
        )
        return extract_json(fixed.text)


def _client(api_key: Optional[str] = None):
    from google import genai

    api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY no configurada")
    return genai.Client(api_key=api_key)


# --- Clave gratuita (opcional) ---
# GEMINI_FREE_API_KEY = proyecto de AI Studio SIN facturación. Ojo: en el nivel gratuito Google usa los datos para
# mejorar sus productos. Comprobado el 29/09/2026: gemini-2.5-flash ya no existe para cuentas nuevas (404) y la
# búsqueda de Google con la clave gratuita da «cuota agotada» (429) con todos los modelos. Por eso:
# · el radar (necesita búsqueda) va con la clave de pago; THESIS_NEWS_FREE_SEARCH=true para volver a probar la gratuita;
# · lo que no busca (resumen semanal) usa la gratuita con FREE_TEXT_MODELS, en orden, y si fallan la de pago.
FREE_NEWS_MODEL = os.getenv("THESIS_NEWS_FREE_MODEL", "gemini-flash-latest")
FREE_TEXT_MODELS = [m.strip() for m in os.getenv("GEMINI_FREE_TEXT_MODELS", "gemini-flash-latest,gemini-flash-lite-latest").split(",") if m.strip()]


def free_search_enabled() -> bool:
    return os.getenv("THESIS_NEWS_FREE_SEARCH", "false").lower() in ("1", "true", "yes", "on")


def free_news_key() -> Optional[str]:
    return os.environ.get("GEMINI_FREE_API_KEY") or None


def _generate(client, model: str, prompt: str) -> Dict[str, Any]:
    """Llamada con Google Search. Devuelve el texto y lo que Gemini buscó de verdad (grounding metadata)."""
    from google.genai import types

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(tools=[{"google_search": {}}], temperature=0.1),
    )
    queries, sources = [], []
    for cand in response.candidates or []:
        gm = getattr(cand, "grounding_metadata", None)
        if gm is None:
            continue
        queries += list(getattr(gm, "web_search_queries", None) or [])
        for chunk in getattr(gm, "grounding_chunks", None) or []:
            web = getattr(chunk, "web", None)
            if web and getattr(web, "uri", None):
                sources.append({"title": getattr(web, "title", "") or "", "uri": web.uri})
    return {"text": response.text or "", "queries": queries, "sources": sources}


def _generate_searched(client, model: str, prompt: str, label: str) -> Dict[str, Any]:
    """Como _generate, pero si Gemini respondió sin usar la búsqueda (de memoria) reintenta una vez exigiéndola."""
    call = _generate(client, model, prompt)
    if not call["queries"]:
        logger.warning("%s: la respuesta no usó la búsqueda; reintentando", label)
        call = _generate(client, model, prompt + "\n\nIMPORTANTE: tu respuesta anterior no usó la búsqueda de Google. "
                                                  "Busca ahora en internet antes de responder; no respondas de memoria.")
    return call


def _merge_grounding(*calls: Dict[str, Any]) -> Dict[str, Any]:
    queries, sources, seen = [], [], set()
    for c in calls:
        queries += c["queries"]
        for src in c["sources"]:
            if src["uri"] not in seen:
                seen.add(src["uri"])
                sources.append(src)
    return {"queries": queries, "sources": sources}


def _kpi_lines(ev: Dict[str, Any]) -> str:
    lines = []
    for n, p in enumerate(ev["pillars"], 1):
        lines.append(f"\nPASO {n}. {p['name']} — {p.get('description') or ''}")
        for k in p["kpis"]:
            last = k["eval"]["last"]
            last_txt = f"último registrado: {last['period']} = {last['value']}" if last and last["value"] is not None else "sin dato previo"
            kind = "NUMÉRICO (da el valor)" if k["kind"] == "numeric" else "CUALITATIVO (da semáforo y, si aplica, un valor de apoyo)"
            lines.append(
                f"  - kpi_id={k['id']} | {k['name']} | {kind} | unidad: {k.get('unit') or '-'} | "
                f"cómo medir: {k.get('how_to_measure') or '-'} | verde: {k.get('green_text') or '-'} | "
                f"amarillo: {k.get('amber_text') or '-'} | rojo: {k.get('red_text') or '-'} | {last_txt}"
            )
    return "\n".join(lines)


# --- Radar semanal de noticias ---

def news_window_days(last_digest: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> int:
    """Días a cubrir: desde el último radar (para no dejar huecos), mínimo 7 y máximo NEWS_MAX_WINDOW_DAYS."""
    if not last_digest or not last_digest.get("created_at"):
        return NEWS_INTERVAL_DAYS
    now = now or datetime.now()
    since_last = (now - datetime.fromisoformat(last_digest["created_at"])).days + 1
    return max(NEWS_INTERVAL_DAYS, min(since_last, NEWS_MAX_WINDOW_DAYS))


def build_news_search_prompt(thesis: Dict[str, Any], days: int = NEWS_INTERVAL_DAYS, today: Optional[str] = None) -> str:
    today = today or datetime.now().strftime("%Y-%m-%d")
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=days)).strftime("%Y-%m-%d")
    return f"""Busca en Google noticias publicadas entre el {since} y el {today} sobre {thesis['ticker']} ({thesis['title']}):
resultados o guía, adquisiciones, clientes, directivos, regulación, y movimientos de sus principales competidores.
Lista cada noticia con fecha, titular, medio, URL y 2 frases de contenido. Si no encuentras ninguna en ese periodo, dilo."""


def build_news_prompt(thesis: Dict[str, Any], ev: Dict[str, Any], found: str = "", days: int = NEWS_INTERVAL_DAYS,
                      today: Optional[str] = None) -> str:
    today = today or datetime.now().strftime("%Y-%m-%d")
    steps = "\n".join(f"{n}. {p['name']}: {p.get('description') or ''}" for n, p in enumerate(ev["pillars"], 1))
    watch = [w for w in (thesis.get("extra") or {}).get("watchlist") or []]
    if watch:
        steps += "\nADEMÁS VIGILAMOS: " + "; ".join(f"{w.get('title')} ({w.get('type')})" for w in watch)
    return f"""Hoy es {today}. Clasifica las noticias recogidas abajo sobre {thesis['ticker']} ({thesis['title']}),
sus competidores y su sector según su impacto en esta tesis de inversión.

TESIS: {thesis.get('summary') or ''}

PASOS DEL CHECKLIST QUE VIGILAMOS:
{steps}

NOTICIAS ENCONTRADAS (búsqueda de los últimos {days} días; descarta las anteriores a esa ventana):
{found or "(ninguna)"}

Usa solo estas noticias (puedes buscar para confirmar un dato). SOLO QUEREMOS NOTICIAS MUY RELEVANTES. Escala de "materiality" (sé estricto):
  5 = puede cambiar la tesis: afecta a un kill switch o a una hipótesis maestra (p.ej. un cliente clave migra a otra plataforma,
      una adquisición grande, un cambio regulatorio que altera el negocio, un profit warning, una salida del CEO/CFO).
  4 = cambia un KPI del checklist de forma concreta y medible (guía revisada, pérdida/ganancia de un cliente relevante,
      movimiento competitivo con datos, cambio de política de capital).
  3 o menos = lanzamientos de producto rutinarios, partnerships menores, notas de prensa comerciales, opiniones de analistas,
      movimientos de precio, refritos. NO LOS INCLUYAS.
- Máximo 5 noticias. Lo normal es que en una semana haya 0, 1 o 2. Si no hay nada de materialidad 4 o 5, devuelve "items": [].

DEVUELVE ÚNICAMENTE UN JSON VÁLIDO, sin markdown:
{{
  "items": [{{"date": "YYYY-MM-DD", "title": "…", "url": "…", "source": "medio (Reuters, Seeking Alpha…)", "step": 1,
              "impact": "positive|negative|neutral", "materiality": 4, "summary": "1-2 frases: qué pasa y por qué importa para el paso"}}],
  "summary": "1-2 frases con la lectura global de la semana"
}}"""


def build_tracking_search_prompt(theses: List[Dict[str, Any]], days: int = NEWS_INTERVAL_DAYS, today: Optional[str] = None) -> str:
    today = today or datetime.now().strftime("%Y-%m-%d")
    since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=days)).strftime("%Y-%m-%d")
    names = "; ".join(f"{t['ticker']} ({t['title']})" for t in theses)
    return f"""Busca en Google noticias publicadas entre el {since} y el {today} sobre estas empresas: {names}.
Solo hechos de gran impacto: resultados muy por encima o por debajo de lo esperado, profit warning, cambio de guía,
adquisiciones o ventas grandes, salida del CEO/CFO, regulación o litigios que alteren el negocio, pérdida de un cliente clave.
Lista cada noticia con la empresa, fecha, titular, medio, URL y 2 frases de contenido. Si de una empresa no hay nada, no la menciones."""


def build_tracking_prompt(theses: List[Dict[str, Any]], evs: List[Dict[str, Any]], found: str = "",
                          days: int = NEWS_INTERVAL_DAYS, today: Optional[str] = None) -> str:
    today = today or datetime.now().strftime("%Y-%m-%d")
    blocks = []
    for t, ev in zip(theses, evs):
        steps = "; ".join(f"{n}. {p['name']}" for n, p in enumerate(ev["pillars"], 1))
        blocks.append(f"- {t['ticker']} ({t['title']}): {(t.get('summary') or '')[:400]}\n  PASOS: {steps}")
    companies = "\n".join(blocks)
    return f"""Hoy es {today}. Clasifica las noticias recogidas abajo según su impacto en estas tesis de inversión
(empresas en seguimiento, aún no compradas).

TESIS:
{companies}

NOTICIAS ENCONTRADAS (búsqueda de los últimos {days} días; descarta las anteriores a esa ventana):
{found or "(ninguna)"}

Usa solo estas noticias. SOLO MATERIALIDAD 5 = puede cambiar la tesis: afecta a una hipótesis maestra o a un kill switch
(profit warning, adquisición grande, cambio regulatorio que altera el negocio, salida del CEO/CFO, pérdida de un cliente
clave, resultados que rompen la tesis). Todo lo demás NO LO INCLUYAS. Lo normal es que no haya ninguna.
"step" es el número del paso de esa empresa al que afecta.

DEVUELVE ÚNICAMENTE UN JSON VÁLIDO, sin markdown:
{{
  "companies": [{{"ticker": "…", "summary": "1 frase: lectura de la semana",
                  "items": [{{"date": "YYYY-MM-DD", "title": "…", "url": "…", "source": "medio (Reuters, Seeking Alpha…)", "step": 1,
                              "impact": "positive|negative|neutral", "materiality": 5, "summary": "1-2 frases: qué pasa y por qué importa"}}]}}]
}}
Incluye en "companies" solo las empresas con alguna noticia, con el ticker exactamente como aparece en TESIS."""


def run_tracking_digest(theses: List[Dict[str, Any]], evs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Consulta conjunta de las tesis en seguimiento (una búsqueda y una clasificación para todas): solo noticias 5/5.
    Devuelve un resumen por ticker, con la misma forma que el de run_news_digest."""
    days = max(news_window_days(t["extra"].get("news_digest")) for t in theses)
    client, model = _client(), GEMINI_MODEL
    with llm_usage.track_usage("seguimiento/thesis-news") as tracker:
        found = _generate_searched(client, model, build_tracking_search_prompt(theses, days), "seguimiento/news-search")
        call = _generate(client, model, build_tracking_prompt(theses, evs, found["text"], days))
        data = parse_json_or_repair(client, call["text"], model)
    by_ticker = {}
    for c in data.get("companies", []) or []:   # por si devuelve el símbolo sin el sufijo de la bolsa (HLMA por HLMA.L)
        tk = (c.get("ticker") or "").upper()
        match = next((t["ticker"] for t in theses if t["ticker"].upper() in (tk, tk.split(".")[0])
                      or t["ticker"].upper().split(".")[0] == tk), None)
        if match:
            by_ticker[match.upper()] = c
        else:
            logger.warning("Radar conjunto: ticker desconocido %r en la respuesta", tk)
    created, grounded = datetime.now().isoformat(timespec="seconds"), bool(found["queries"] or call["queries"])
    out = {}
    for t, ev in zip(theses, evs):
        digest = parse_news(by_ticker.get(t["ticker"].upper(), {}), len(ev["pillars"]))
        _fill_sources(digest["items"], _merge_grounding(found, call)["sources"])
        digest["items"] = [i for i in digest["items"] if i["materiality"] >= TRACKING_MIN_MATERIALITY]
        digest.update({"joint": True, "grounded": grounded, "model": model, "free_tier": False,
                       "window_days": days, "created_at": created})
        out[t["ticker"]] = digest
    return {"by_ticker": out, "usage": tracker.result}


def _fill_sources(items: List[Dict[str, Any]], sources: List[Dict[str, str]]) -> None:
    """Si el modelo no dio el medio, se toma el de la búsqueda (título de la fuente con esa misma dirección)."""
    by_uri = {s["uri"]: s["title"] for s in sources if s.get("title")}
    for it in items:
        if not it["source"] and it["url"] in by_uri:
            it["source"] = by_uri[it["url"]][:60]


def parse_news(data: Dict[str, Any], n_steps: int) -> Dict[str, Any]:
    items = []
    for raw in data.get("items", []) or []:
        try:
            materiality = int(raw.get("materiality", 0))
            step = int(raw.get("step")) if raw.get("step") is not None else None
        except (TypeError, ValueError):
            continue
        if materiality < NEWS_MIN_MATERIALITY or not raw.get("title"):
            continue
        items.append({
            "date": raw.get("date") or "", "title": raw["title"].strip(), "url": (raw.get("url") or "").strip(),
            "source": (raw.get("source") or "").strip()[:60],
            "step": step if step and 1 <= step <= n_steps else None,
            "impact": raw.get("impact") if raw.get("impact") in IMPACT_VALUES else "neutral",
            "materiality": min(materiality, 5), "summary": (raw.get("summary") or "").strip(),
        })
    items.sort(key=lambda i: i["date"], reverse=True)
    items.sort(key=lambda i: i["materiality"], reverse=True)
    return {"items": items, "summary": (data.get("summary") or "").strip()}


def radar_week_start(now: Optional[datetime] = None) -> datetime:
    """Inicio de la semana del radar: el sábado a las RADAR_START_HOUR (antes de esa hora, aún cuenta la anterior)."""
    now = now or datetime.now()
    days_back = (now.weekday() - RADAR_WEEKDAY) % 7
    start = (now - timedelta(days=days_back)).replace(hour=RADAR_START_HOUR, minute=0, second=0, microsecond=0)
    return start if now >= start else start - timedelta(days=7)


def business_week(start) -> tuple:
    """Semana hábil (lunes y viernes) que repasa el radar que empieza en `start`: la que acaba de cerrar."""
    day = start.date() if isinstance(start, datetime) else start
    friday = day - timedelta(days=(day.weekday() - 4) % 7 or 7)
    return friday - timedelta(days=4), friday


def news_due(last_digest: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> bool:
    """Toca radar si el último es anterior al sábado de esta semana del radar: así todas las tesis van juntas."""
    if not last_digest or not last_digest.get("created_at"):
        return True
    return datetime.fromisoformat(last_digest["created_at"]) < radar_week_start(now)


def next_radar(last_digest: Optional[Dict[str, Any]]) -> Optional[datetime]:
    """Sábado en que vuelve a tocar radar (None si no hay ninguno)."""
    if not last_digest or not last_digest.get("created_at"):
        return None
    return radar_week_start(datetime.fromisoformat(last_digest["created_at"])) + timedelta(days=7)


def _run_news(client, model: str, thesis: Dict[str, Any], ev: Dict[str, Any], days: int) -> Dict[str, Any]:
    with llm_usage.track_usage(f"{thesis['ticker']}/thesis-news") as tracker:
        # 1) búsqueda con un prompt sencillo (el modelo tiende a no buscar si el prompt es largo y exigente)
        found = _generate_searched(client, model, build_news_search_prompt(thesis, days), f"{thesis['ticker']}/news-search")
        # 2) clasificación por materialidad frente al checklist
        call = _generate(client, model, build_news_prompt(thesis, ev, found["text"], days))
        data = parse_json_or_repair(client, call["text"], model)
    digest = parse_news(data, len(ev["pillars"]))
    _fill_sources(digest["items"], _merge_grounding(found, call)["sources"])
    digest.update({"usage": tracker.result, "grounded": bool(found["queries"] or call["queries"]), "model": model})
    return digest


def run_news_digest(thesis: Dict[str, Any], ev: Dict[str, Any]) -> Dict[str, Any]:
    days = news_window_days(thesis["extra"].get("news_digest"))
    digest = None
    if free_news_key() and free_search_enabled():
        try:
            digest = _run_news(_client(free_news_key()), FREE_NEWS_MODEL, thesis, ev, days)
            digest["free_tier"] = True
        except Exception as e:
            logger.warning("Radar de %s con la clave gratuita falló (%s); se repite con la de pago", thesis["ticker"], e)
    if digest is None:
        digest = _run_news(_client(), GEMINI_MODEL, thesis, ev, days)
        digest["free_tier"] = False
    digest.update({"window_days": days, "created_at": datetime.now().isoformat(timespec="seconds")})
    return digest
