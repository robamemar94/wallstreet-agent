"""Otras fechas de la Agenda de la portada, del calendario de Yahoo (yfinance `Calendars`):

- macro que mueve el mercado: decisiones de tipos de la Fed y del BCE, IPC y empleo de EE. UU. (`MACRO`);
- splits y contrasplits anunciados de tu cartera.

Una consulta por semana mostrada (esta y la próxima), guardada en `market_cache` unas horas: el dato publicado («Actual»)
llega solo al refrescarse. La Agenda no espera a Yahoo: usa lo guardado y, si ha caducado, lo renueva en segundo plano
(sale en la carga siguiente). No llama a la IA. Si Yahoo falla, la Agenda sale sin estas fechas.
"""
import datetime
import math
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

from app.application.services import market_cache

TTL_HOURS = 6
MADRID = ZoneInfo("Europe/Madrid")
MONTHS = {"Jan": "ene", "Feb": "feb", "Mar": "mar", "Apr": "abr", "May": "may", "Jun": "jun", "Jul": "jul", "Aug": "ago",
          "Sep": "sep", "Oct": "oct", "Nov": "nov", "Dec": "dic"}

# (país de Yahoo, evento sin «*» final) → etiqueta corta, descripción del globo y unidad del dato
MACRO: Dict[tuple, Dict[str, str]] = {
    ("US", "FOMC Decision Fed Funds Tgt Rate"): {"label": "Fed", "desc": "Decisión de tipos de la Fed", "unit": "%"},
    ("EU", "ECB Refinancing Rate"): {"label": "BCE", "desc": "Decisión de tipos del BCE", "unit": "%"},
    ("US", "CPI YY, NSA"): {"label": "IPC", "desc": "IPC de EE. UU., interanual", "unit": "%"},
    ("US", "Non-Farm Payrolls"): {"label": "Empleo", "desc": "Empleo no agrícola de EE. UU.", "unit": "k"},
}


def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _madrid(ts) -> tuple:
    """(fecha y hora de Madrid, tiene hora). Yahoo pone 00:00 UTC a lo que no tiene hora: entonces vale el día en UTC."""
    try:
        import pandas as pd
        t = pd.Timestamp(ts)
        if t.tzinfo is None:
            t = t.tz_localize("UTC")
        t = t.tz_convert("UTC")
        if (t.hour, t.minute) == (0, 0):
            return t.tz_localize(None).to_pydatetime(), False
        return t.tz_convert(MADRID).to_pydatetime(), True
    except Exception:
        return None, False


def _period(p) -> Optional[str]:
    p = str(p or "").strip()
    return None if p in ("", "N/A", "None", "nan") else MONTHS.get(p, p)


def _ratio(new: float, old: float) -> str:
    return f"{new:g}:{old:g}".replace(".", ",")


def pick_macro(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """De las filas de Yahoo ({event, region, time, period, actual, last}), solo las de MACRO, una por evento y día.
    → [{date, kind 'macro', label, desc, unit, hora, period, actual, last}]."""
    out, seen = [], set()
    for r in rows:
        spec = MACRO.get((r.get("region"), str(r.get("event") or "").rstrip("* ").strip()))
        when, timed = _madrid(r.get("time"))
        if not spec or when is None:
            continue
        key = (spec["label"], when.date())
        if key in seen:
            continue
        seen.add(key)
        out.append({"date": when.date().isoformat(), "kind": "macro", **spec,
                    "hora": when.strftime("%H:%M") if timed else None, "period": _period(r.get("period")),
                    "actual": _num(r.get("actual")), "last": _num(r.get("last"))})
    return sorted(out, key=lambda i: (i["date"], i["hora"] or ""))


def pick_splits(rows: Iterable[Dict[str, Any]], held: Iterable[str]) -> List[Dict[str, Any]]:
    """Splits anunciados de las empresas de la cartera ({ticker, time, old, new}) → [{date, kind 'split', ticker, ratio}]."""
    held = {t.upper() for t in held}
    out = []
    for r in rows:
        t = str(r.get("ticker") or "").upper()
        when, old, new = _madrid(r.get("time"))[0], _num(r.get("old")), _num(r.get("new"))
        if t in held and when and old and new:
            out.append({"date": when.date().isoformat(), "kind": "split", "ticker": t,
                        "ratio": _ratio(new, old), "reverse": new < old})
    return out


def _query(kind: str, start: datetime.date, end: datetime.date, extra) -> List[Dict[str, Any]]:
    """Todas las filas del calendario `kind` de Yahoo entre start y end (de 100 en 100). Usa el `_get_data` de
    yfinance porque el método público no deja filtrar por país ni por empresa."""
    import yfinance as yf
    from yfinance.calendars import CalendarQuery as Q
    q = Q("and", [Q("gte", ["startdatetime", start.isoformat()]),
                  Q("lte", ["startdatetime", (end + datetime.timedelta(days=1)).isoformat()]), extra])   # end entero
    cal, rows = yf.Calendars(), []
    for offset in range(0, 1000, 100):
        df = cal._get_data(kind, q, limit=100, offset=offset, force=True)
        if df is None or df.empty:
            break
        rows += [{"index": i, **r} for i, r in zip(df.index, df.to_dict("records"))]
        if len(df) < 100:
            break
    return rows


def _any_of(field: str, values: List[str]):
    from yfinance.calendars import CalendarQuery as Q
    eqs = [Q("eq", [field, v]) for v in values]
    return eqs[0] if len(eqs) == 1 else Q("or", eqs)


def _fetch_macro(start: datetime.date, end: datetime.date) -> Optional[List[Dict[str, Any]]]:
    try:
        rows = _query("economic_event", start, end, _any_of("country_code", sorted({k[0] for k in MACRO})))
    except Exception:
        return None   # market_cache lo reintenta en una hora sin tirar lo último bueno
    return pick_macro({"event": r["index"], "region": r.get("Region"), "time": r.get("Event Time"), "period": r.get("For"),
                       "actual": r.get("Actual"), "last": r.get("Last")} for r in rows)


def _fetch_splits(start: datetime.date, end: datetime.date, held: List[str]) -> Optional[List[Dict[str, Any]]]:
    try:
        rows = _query("splits", start, end, _any_of("ticker", held))
    except Exception:
        return None
    return pick_splits(({"ticker": r["index"], "time": r.get("Payable On"), "old": r.get("Old Share Worth"),
                         "new": r.get("Share Worth")} for r in rows), held)


_refreshing: set = set()
_refresh_lock = threading.Lock()


def _stored(kind: str, key: str, fetch: Callable[[], Any], ttl_hours: float) -> Any:
    """Lo guardado, sin esperar; si caducó (o un fallo pide reintento), lo renueva en un hilo, uno por clave."""
    value, age = market_cache.peek(kind, key), time.time() - market_cache.fetched_at(kind, key)
    if age > (ttl_hours if value is not None else market_cache.NONE_RETRY_HOURS) * 3600:
        with _refresh_lock:
            if (kind, key) in _refreshing:
                return value
            _refreshing.add((kind, key))

        def run():
            try:
                market_cache.cached(kind, key, fetch, ttl_hours=ttl_hours, force=True)
            finally:
                with _refresh_lock:
                    _refreshing.discard((kind, key))
        threading.Thread(target=run, daemon=True, name=f"agenda-{kind}").start()
    return value


def events_between(start: datetime.date, end: datetime.date, held: Iterable[str],
                   cache: Callable[..., Any] = _stored) -> List[Dict[str, Any]]:
    """Macro y splits de cartera entre start y end (incluidos), de lo guardado (`_stored`)."""
    held = sorted({t.upper() for t in held})
    key = f"{start.isoformat()}:{end.isoformat()}"
    by_desc = {s["desc"]: s for s in MACRO.values()}   # textos al leer: un cambio de etiqueta no espera a la caché
    out = [{**e, **by_desc.get(e.get("desc"), {}), "period": _period(e.get("period"))}
           for e in cache("agenda_macro", key, lambda: _fetch_macro(start, end), ttl_hours=TTL_HOURS) or []]
    if held:
        out += cache("agenda_splits", key + ":" + ",".join(held), lambda: _fetch_splits(start, end, held),
                     ttl_hours=TTL_HOURS) or []
    return out


def week_events(today: datetime.date, held: Iterable[str], cache: Callable[..., Any] = _stored) -> List[Dict[str, Any]]:
    """Los de esta semana y la próxima (de lunes a domingo): la Agenda de la portada."""
    monday = today - datetime.timedelta(days=today.weekday())
    return events_between(monday, monday + datetime.timedelta(days=13), held, cache)


def month_events(today: datetime.date, held: Iterable[str], cache: Callable[..., Any] = _stored) -> List[Dict[str, Any]]:
    """Los del calendario del mes: desde el lunes de la semana del día 1 hasta 4 semanas por delante (Yahoo no da más)."""
    first = today.replace(day=1)
    start = first - datetime.timedelta(days=first.weekday())
    return events_between(start, today + datetime.timedelta(days=28), held, cache)
