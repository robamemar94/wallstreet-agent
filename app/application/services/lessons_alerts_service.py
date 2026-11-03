"""
Avisos que nacen de las lecciones (Diario → Lecciones), sobre lo que tienes en cartera. Solo reglas medibles con datos que
la app ya guarda: sin descargas ni IA. Cada aviso nombra la lección y sigue mientras se dé; se resuelve actuando
(anotando por qué).
- «lesson_averaging»: `averaging_buys` compras seguidas a precio cada vez menor, la última hace menos de `recent_days` y sin
  una nota tuya desde la primera (promediar a la baja solo vale si la tesis sigue en pie).
Umbrales en Ajustes → «Avisos de las lecciones» (`settings['lessons']`).
Ya existen aparte los avisos de compra sin porqué y de concentración. El de múltiplo absurdo lo sustituye el plan de salida
(`exit_plan_service`, 31/10/2026).
"""
import datetime
import time
from typing import Any, Dict, List, Optional

from utils.number_format import es

NO_CENTS = {"JPY", "KRW", "HUF", "CLP", "IDR", "ISK", "VND"}   # monedas sin céntimos (como market_views.NO_CENTS)

DEFAULTS = {"averaging_buys": 3,       # compras seguidas a la baja
            "recent_days": 45}         # la última compra, de hace menos de esto
_TX_TTL = 60                           # las operaciones se releen del CSV del broker como mucho cada minuto
_tx_cache: Dict[str, Any] = {"at": 0.0, "value": None}


def thresholds(db=None, override: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    """Umbrales: los de Ajustes → Avisos de las lecciones (`settings['lessons']`) sobre los de serie."""
    saved = override
    if saved is None and db is not None:
        from app.infrastructure.dependencies import get_settings_from_db
        saved = (get_settings_from_db(db).get("lessons") or {})
    out = dict(DEFAULTS)
    for k in DEFAULTS:
        try:
            v = float((saved or {}).get(k))
            if v > 0:
                out[k] = v
        except (TypeError, ValueError):
            pass
    return out


def transactions(db):
    """Operaciones y splits (`price_monitor_service.load_transactions`), guardados un minuto para no releer el CSV en cada carga del panel."""
    if _tx_cache["value"] is None or time.time() - _tx_cache["at"] > _TX_TTL:
        from app.application.services import price_monitor_service as pm
        from app.infrastructure.dependencies import get_portfolio_service
        _tx_cache.update(at=time.time(), value=pm.load_transactions(get_portfolio_service(db), db))
    return _tx_cache["value"]


def averaging_notices(held: set, txs: List[Dict[str, Any]], splits: Dict[str, List[tuple]], assets: Dict[str, Dict[str, Any]],
                      note_dates: Dict[str, List[str]], today: Optional[datetime.date] = None,
                      th: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    from app.application.services.decision_review_service import _split_factor, group_decisions
    th = th or DEFAULTS
    today = today or datetime.date.today()
    out = []
    for t in sorted(held):
        mine = [x for x in txs if x["ticker"] == t]
        last_sell = max((x["date"][:10] for x in mine if x["type"] == "SELL"), default="")
        buys = [g for g in group_decisions([x for x in mine if x["type"] == "BUY" and x["date"][:10] >= last_sell], assets, None, splits)]
        buys.sort(key=lambda g: g["date"])
        prices = [(g["date"], g["price"] / _split_factor(g["date"], splits.get(t, [])), g["note"]) for g in buys if g["price"]]
        run = prices[-1:]                       # la racha final de compras a precio cada vez menor
        for item in reversed(prices[:-1]):
            if item[1] <= run[0][1]:
                break
            run.insert(0, item)
        if len(run) < th["averaging_buys"] or (today - datetime.date.fromisoformat(run[-1][0])).days > th["recent_days"]:
            continue
        start = run[0][0]
        if any(r[2] for r in run) or any(n >= start for n in note_dates.get(t, [])):
            continue                            # ya hay algo tuyo escrito desde que empezó la racha
        cur = (assets.get(t) or {}).get("currency") or ""
        dec = 0 if cur.upper() in NO_CENTS else 2
        out.append({"key": f"lecciones|att|lesson_averaging|{t}|{start}", "ticker": t, "kind": "lesson_averaging", "href": f"/ticker/{t}#diario",
                    "text": f"{len(run)} compras seguidas a la baja ({es(run[0][1], dec)} → {es(run[-1][1], dec)} {cur}) sin una nota tuya · "
                            f"lección: promediar a la baja solo vale si la tesis sigue en pie"})
    return out


def notices(db, txs: List[Dict[str, Any]], splits: Dict[str, List[tuple]]) -> List[Dict[str, Any]]:
    th = thresholds(db)
    from app.application.services.notification_service import held_tickers
    from app.infrastructure.db.models import DBAsset, DBCompanyNote
    held = held_tickers(db)
    if not held:
        return []
    assets = {a.ticker: a.data or {} for a in db.query(DBAsset).filter(DBAsset.ticker.in_(held)).all()}
    note_dates: Dict[str, List[str]] = {}
    for t, d in db.query(DBCompanyNote.ticker, DBCompanyNote.date).filter(DBCompanyNote.ticker.in_(held)).all():
        note_dates.setdefault(t, []).append(d)
    return averaging_notices(held, txs, splits, assets, note_dates, th=th)
