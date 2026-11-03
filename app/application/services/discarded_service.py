"""
Empresas descartadas (Diario → pestaña «Descartadas»): las que decides no comprar, con el cierre de ese día y el porqué.
Sirve para saber con datos, y no de memoria, si no entrar fue un acierto: cuánto ha hecho la acción desde entonces
frente al S&P 500 (los dos con cierres ajustados, del mismo histórico). Sin IA.
Pasados ~18 meses (el histórico de `download_history`) el seguimiento sigue con los cierres guardados al descartar (empresa
e índice) y el último precio: ya no se reajustan los dividendos, pero la cifra no se pierde.
El seguimiento descarga precios, así que se calcula al abrir la pestaña (`/api/descartadas`) y no al cargar el Diario.
"""
import datetime
from typing import Any, Dict, List, Optional

import pandas as pd

from app.infrastructure.db.models import DBAsset, DBDiscarded

MAX_REASON = 300
NO_CENTS = {"JPY", "KRW", "HUF", "CLP", "IDR", "ISK", "VND"}   # monedas sin céntimos (como market_views.NO_CENTS)


def _close_on(s: pd.Series, date: str) -> Optional[float]:
    """Cierre del primer día de mercado desde «date»; None si la fecha cae antes del histórico o después del último dato."""
    s = s.dropna()
    if s.empty or pd.Timestamp(date) < s.index[0] - pd.Timedelta(days=5):
        return None
    pos = s.index.searchsorted(pd.Timestamp(date))
    return float(s.iloc[pos]) if pos < len(s) else float(s.iloc[-1])


def _row(d: DBDiscarded) -> Dict[str, Any]:
    return {"id": d.id, "ticker": d.ticker, "date": d.date, "price": d.price, "currency": d.currency or "", "reason": d.reason or "",
            "dec": 0 if (d.currency or "").upper() in NO_CENTS else 2}


def add(db, ticker: str, reason: Optional[str] = None, date: Optional[str] = None) -> Dict[str, Any]:
    """Descarta una empresa: guarda su cierre del día (hoy, o la fecha dada, hasta ~18 meses atrás). ValueError si no se puede."""
    from app.application.services import decision_review_service as dr, price_monitor_service as pm
    t = (ticker or "").strip().upper()
    asset = db.get(DBAsset, t) if t else None
    if not asset:
        raise ValueError(f"{t or 'La empresa'} no está en la base: ábrela primero o escribe su ticker completo (p. ej. ADYEN.AS)")
    day = datetime.date.fromisoformat(str(date)[:10]) if date else datetime.date.today()   # ValueError si no es una fecha
    if day > datetime.date.today():
        raise ValueError("La fecha no puede ser futura")
    df = pm.download_history([t, dr.BENCHMARK])
    price = _close_on(df[t], day.isoformat()) if t in df.columns else None
    if price is None:
        raise ValueError(f"No hay precio de {t} para esa fecha")
    index = _close_on(df[dr.BENCHMARK], day.isoformat()) if dr.BENCHMARK in df.columns else None
    d = DBDiscarded(ticker=t, date=day.isoformat(), price=round(price, 4), currency=(asset.data or {}).get("currency"),
                    index_price=round(index, 4) if index else None,
                    reason=(reason or "").strip()[:MAX_REASON] or None,
                    created_at=datetime.datetime.now().isoformat(timespec="seconds"))
    db.add(d)
    db.commit()
    return _row(d)


def delete(db, discarded_id: int) -> bool:
    d = db.get(DBDiscarded, discarded_id)
    if not d:
        return False
    db.delete(d)
    db.commit()
    return True


def tracking(db) -> List[Dict[str, Any]]:
    """Cada descartada, de la más reciente, con lo que ha hecho desde entonces (move_pct) y frente al S&P 500 (vs_index).
    verdict: «acierto» si ha rendido menos que el índice (no entrar fue bueno), «escapó» si más, None si no hay datos."""
    from app.application.services import decision_review_service as dr, price_monitor_service as pm
    rows = db.query(DBDiscarded).order_by(DBDiscarded.date.desc(), DBDiscarded.id.desc()).all()
    if not rows:
        return []
    df = pm.download_history(sorted({r.ticker for r in rows} | {dr.BENCHMARK}))
    names = {a.ticker: a.company_name for a in db.query(DBAsset).filter(DBAsset.ticker.in_({r.ticker for r in rows})).all()}
    out = []
    for r in rows:
        item = {**_row(r), "name": names.get(r.ticker) or "", "now": None, "move_pct": None, "index_pct": None, "vs_index": None, "verdict": None}
        s = df[r.ticker].dropna() if r.ticker in df.columns else pd.Series(dtype=float)
        b = df[dr.BENCHMARK].dropna() if dr.BENCHMARK in df.columns else pd.Series(dtype=float)
        p0 = _close_on(s, r.date) or r.price         # sin histórico de ese día (más de ~18 meses): el cierre guardado
        b0 = _close_on(b, r.date) or r.index_price
        if p0 and len(s):
            item["price"] = round(p0, 4)        # el cierre de ese día con el ajuste de hoy (dividendos), para que cuadre con lo que sube
            item["now"] = round(float(s.iloc[-1]), 4)
            item["move_pct"] = round(100 * (float(s.iloc[-1]) / p0 - 1), 1)
            if b0 and len(b):
                item["index_pct"] = round(100 * (float(b.iloc[-1]) / b0 - 1), 1)
                item["vs_index"] = round(item["move_pct"] - item["index_pct"], 1)
                item["verdict"] = "acierto" if item["vs_index"] < 0 else "escapo"
        out.append(item)
    return out
