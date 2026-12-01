"""
Icono de «ha presentado resultados» en las filas de la Actividad del día: explica el movimiento del precio.

Sale el día en que el precio reacciona:
- antes de la apertura, en sesión o sin hora fiable (Europa y el resto, donde Yahoo no la da): el mismo día de los resultados;
- tras el cierre (EE. UU.): el siguiente día hábil, que es cuando se mueve el precio (un viernes tras el cierre, el lunes).

Solo usa lo ya guardado (caché de resultados de Yahoo y calendario propio): nunca descarga ni llama a la IA.
La hora de la última presentación la guarda `thesis_review_service._download_earnings_info` (`last.time`); una caché anterior
a ese cambio no la tiene, y entonces en EE. UU. no se enseña nada hasta que se renueva (mejor que enseñarlo un día antes).
"""
import time
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from app.application.services import market_cache, results_calendar
from utils.number_format import es

RECENT_DAYS = 6   # más allá no puede ser la reacción de hoy (fin de semana largo incluido)
DAYS = ["el lunes", "el martes", "el miércoles", "el jueves", "el viernes", "el sábado", "el domingo"]
WHEN = {"pre": "antes de la apertura", "time": "en sesión", "after": "tras el cierre"}
_own: Dict[str, Any] = {"at": 0.0, "data": {}}   # calendario propio: se lee del disco como mucho cada 30 s


def reaction_day(event_date: date, kind: Optional[str]) -> date:
    """El día en que se ve la reacción: el de los resultados, o el siguiente hábil si fueron tras el cierre."""
    if kind != "after":
        return event_date
    day = event_date + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _own_calendar() -> Dict[str, Any]:
    if time.time() - _own["at"] > 30:
        _own.update(at=time.time(), data=results_calendar._load())
    return _own["data"]


def _is_us(ticker: str) -> bool:
    return bool(ticker) and not any(c in ticker for c in ".^=-")


def _events(ticker: str) -> List[Dict[str, Any]]:
    """Presentaciones recientes de la empresa: [{date, kind, surprise}] (kind: pre|time|after o None si no hay hora fiable)."""
    info = market_cache.peek("earnings_v4", ticker) or {}
    out: List[Dict[str, Any]] = []
    last = info.get("last") or {}
    if last.get("date"):
        if "time" in last or not _is_us(ticker):
            out.append({"date": last["date"], "kind": ((last.get("time") or {}).get("kind")), "surprise": last.get("surprise_pct")})
        # EE. UU. con la caché de antes de guardar la hora: se ignora (ver el docstring del módulo)
    if info.get("next"):   # aún sin renovar tras publicar: la fecha y la hora previstas siguen valiendo
        out.append({"date": info["next"], "kind": (info.get("next_time") or {}).get("kind"), "surprise": None})
    cal = _own_calendar().get(ticker) or {}
    for item in list(cal.get("past") or []) + ([{"date": cal["date"]}] if cal.get("date") else []):
        out.append({"date": item["date"], "kind": None, "surprise": None})
    return out


def icon(ticker: str, row_day: date, today: Optional[date] = None) -> Optional[Dict[str, str]]:
    """{tip} si el precio que enseña la fila (el de `row_day`) es la reacción a unos resultados; None si no."""
    today = today or date.today()
    for ev in sorted(_events(ticker), key=lambda e: e["kind"] is None):   # primero los que traen hora
        try:
            day = date.fromisoformat(str(ev["date"])[:10])
        except ValueError:
            continue
        if not 0 <= (today - day).days <= RECENT_DAYS or reaction_day(day, ev["kind"]) != row_day:
            continue
        when = "hoy" if day == today else "ayer" if day == today - timedelta(days=1) else DAYS[day.weekday()]
        tip = f"Resultados {when}" + (f" {WHEN[ev['kind']]}" if ev["kind"] in WHEN else "")
        if ev.get("surprise") is not None:
            tip += f" · BPA {es(ev['surprise'], 1, sign=True)} % frente a lo esperado"
        return {"tip": tip}
    return None
