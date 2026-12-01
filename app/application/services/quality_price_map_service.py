"""Plano calidad × precio (Watchlist → pestaña «Plano»): una empresa = un punto.

X: nota global de calidad (`quality_notes_service.notes()["media"]`, la media de Normas y Veredicto), de 6 a 10; por debajo
de MIN_QUALITY no se mira, así que no entra. Entran las que tienen el estudio y las normas completos y al día con Claude (`ai_review_service.state`; la cartera, aun con informes por rehacer) y el Justo
razonado por Claude en la ficha (`exit_plan_cfg.fair_multiple`). Y: precio actual / precio justo de su plan de salida (`exit_plan_service`), con
los niveles Barato, Justo (1,0×), Recortar y Salir de la propia empresa. Entran las de cartera, Tier 1, Tier 2 y seguimiento
con nota y valoración. Sin IA: solo datos guardados y el histórico de precios (caché de 30 min)."""
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Optional, Set

from app.application.services import exit_plan_service as ep
from app.application.services import market_cap_service as mc
from app.application.services import price_monitor_service as pm
from app.application.services import quality_notes_service as qn
from app.application.services import tier_service


logger = logging.getLogger(__name__)

MIN_QUALITY = 6.0


def _point(t: str, d: Dict[str, Any], price: float, tier: str, missing: Optional[list] = None, prices: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    quality = qn.notes(d)["media"]
    if quality is None or quality < MIN_QUALITY:
        return None
    try:
        plan = ep.for_ticker(t, d, price, with_check=False)
    except Exception:
        logger.exception("Plano calidad×precio: fallo con %s", t)
        return None
    if not plan or not plan.get("ratio") or len(plan.get("steps") or []) < 2:
        return None
    fair = plan["fair_price"]
    e = ep.entry_level(t, d, price)   # Barato: tu PER de compra (el mismo nivel que Watchlist y ficha) frente al justo
    buy = e["price"] / fair if e else None
    cap = mc.describe(d.get(mc.SHARES_KEY), price, d.get("currency"), prices or {})
    return {"ticker": t, "name": d.get("company_name") or t, "tier": tier, "quality": round(quality, 2), "missing": len(missing or []),
            "cap": cap["tier"]["key"] if cap else None, "cap_label": cap["label"] if cap else None,
            "ratio": round(plan["ratio"], 3), "zone": ep.zone(price, e), "price": price, "fair_price": round(fair, 2),
            "levels": {"barato": round(buy, 3) if buy else None, "justo": 1.0,
                       "recortar": round(plan["steps"][0]["level"], 3), "salir": round(plan["steps"][1]["level"], 3)}}


def points(db, held: Set[str], prices: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{points, pending (sin análisis completo de Claude), low (nota < 5 o sin cálculo)} con las empresas de Claude completas (≥ MIN_QUALITY) y con su valoración."""
    from app.application.services import ai_review_service as ai
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    repo = SqlAlchemyAssetRepository(db)
    tiers = {}
    for a in tier_service.light_assets(db):
        tier = tier_service.tier_of(a.is_favorite, a.data, a.ticker in held)
        if not tier and (a.data or {}).get("status") == "STANDBY":
            tier = "dudas"   # en dudas: solo se ven con su filtro
        if tier:
            tiers[a.ticker] = tier
    all_t = sorted(tiers)
    if not all_t:
        return {"points": [], "pending": 0, "low": 0}
    dates, made = ai.dates(db), ai.report_dates(db)
    data = {t: repo.get_asset_data(t) for t in all_t}   # solo las empresas con nivel, no toda la base
    # análisis completo y al día de Claude + Justo razonado por Claude (si no, no se pinta)
    # la cartera entra con su valoración y su nota aunque tenga informes por rehacer (V); el resto, con todo al día
    states = {t: ai.state(data[t], dates[0].get(t), dates[1].get(t), made.get(t)) for t in all_t}
    tickers = [t for t in all_t if (data[t].get(ep.CFG_KEY) or {}).get("fair_multiple")
               and (states[t]["complete"] or tiers[t] == "cartera")]
    df = pm.download_history(tickers) if tickers else None

    def one(t):
        s = df[t].dropna() if df is not None and t in df.columns else None
        return _point(t, data[t], float(s.iloc[-1]), tiers[t], states[t]["missing"], prices) if s is not None and not s.empty else None

    with ThreadPoolExecutor(max_workers=8) as pool:
        pts = [p for p in pool.map(one, tickers) if p]
    return {"points": pts, "pending": len(all_t) - len(tickers), "low": len(tickers) - len(pts)}
