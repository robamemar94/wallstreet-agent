"""Qué informes de IA de la ficha están rehechos con Claude y cuáles siguen siendo de Gemini.

Se rehacen poco a poco con Claude (skill `informes-claude`, sin gastar Gemini). No se apunta nada aparte: cada informe
guarda en `<tipo>_usage.models` quién lo hizo (`claude_reports.py` pone «claude (Claude Code)») y cada guardado deja
una tarea con fecha en `analysis_tasks` (las de Claude llevan «_claude_» en el id).

La cola va por nivel (cartera → Tier 1 → Tier 2 → Tier 3 → Dudas) y, dentro de cada nivel, primero el análisis más antiguo.
"""
from typing import Any, Dict, List, Optional, Tuple

STUDY = ["audit", "franchise", "mgmt_alloc", "thesis_destroyer", "verdict"]   # «1. Estudio de calidad»
RULES = [f"rules_pilar{i}" for i in range(1, 6)]                             # «3.1 Normas de calidad»
REPORTS = STUDY + RULES
TIER_ORDER = {"cartera": 0, "1": 1, "2": 2, "seg": 3, "dudas": 4}   # las dudas, al final de la cola
# Informes cuyo prompt cambió de forma que mueve la nota: los hechos con Claude antes de esa fecha cuentan como «por
# rehacer» («old», letra V). Al rehacerlos, su fecha nueva los da por hechos. 16/11/2026: Dirección (fondo de comercio,
# recompras, fuera de EE. UU.), Veredicto (sin restar dos veces) y Pilares 3 y 5 (tendencia del ROIC, compradores en
# serie, recompras que compensan la SBC). El abogado del diablo también: su prompt no cambió, pero el viejo ataca la
# Dirección anterior y el veredicto lo lee (sin rehacerlo, la nota vieja se colaría). Pilares 1, 2 y 4, auditoría y
# franquicia: cambios menores, no se rehacen.
# 16/11/2026 tarde: retoques tras probar con CLH y RBC (ROIC que mejora, ROIIC de Python, qué es comprador en serie,
# tramos de Dirección alineados con el coste de capital y una válvula de un tramo con dato).
PROMPT_UPDATES = {"mgmt_alloc": "2026-11-16 10:54", "thesis_destroyer": "2026-11-16 10:54",
                  "verdict": "2026-11-16 10:54", "rules_pilar3": "2026-11-16 10:31", "rules_pilar5": "2026-11-16"}
LETTER = {"claude": "C", "old": "V", "gemini": "G"}


def source(data: Dict[str, Any], key: str, made_on: Optional[str] = None) -> Optional[str]:
    """'claude' (al día), 'old' (de Claude, con un prompt anterior al cambio de PROMPT_UPDATES), 'gemini' (hecho por la
    app) o None (no está hecho). made_on: fecha del último guardado de ese informe (sin ella, se da por al día)."""
    if not data.get(f"{key}_score"):
        return None
    models = (data.get(f"{key}_usage") or {}).get("models") or []
    if not any("claude" in str(m).lower() for m in models):
        return "gemini"
    cutoff = PROMPT_UPDATES.get(key)
    return "old" if cutoff and made_on and made_on[:len(cutoff)] < cutoff else "claude"


def runway_missing(data: Dict[str, Any]) -> bool:
    """Pilar 2 hecho con Claude antes de la pista de aterrizaje: falta solo la pista (`rules_pilar2_parts.runway`).
    Aparte de `source`: no quita el «al día» (la criba y el Plano siguen igual), solo mantiene la empresa en la cola."""
    if source(data, "rules_pilar2") != "claude":
        return False
    parts = data.get("rules_pilar2_parts")
    runway = parts.get("runway") if isinstance(parts, dict) else None
    return not (isinstance(runway, dict) and (runway.get("text") or runway.get("clase")))


def state(data: Dict[str, Any], claude_date: Optional[str] = None, last_date: Optional[str] = None,
          made_on: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Cuántos de los 10 informes (estudio + normas) son ya de Claude y al día, y cuáles faltan."""
    src = {k: source(data, k, (made_on or {}).get(k)) for k in REPORTS}
    done = sum(1 for v in src.values() if v == "claude")
    no_runway = runway_missing(data)
    rules = [LETTER.get(src[k], "–") for k in RULES]
    if no_runway:
        rules[RULES.index("rules_pilar2")] = "P"   # P = falta la pista de aterrizaje del Pilar 2
    return {"done": done, "total": len(REPORTS), "complete": done == len(REPORTS),
            "runway_missing": no_runway,
            "missing": [k for k, v in src.items() if v != "claude"],
            "old": sum(1 for v in src.values() if v == "old"),
            "study": "".join(LETTER.get(src[k], "–") for k in STUDY),
            "rules": "".join(rules),
            "claude_date": (claude_date or "")[:10] or None, "date": (last_date or "")[:10] or None}


def report_dates(db) -> Dict[str, Dict[str, str]]:
    """{empresa: {informe: fecha del último guardado}} de los informes con prompt cambiado (una consulta agrupada)."""
    from sqlalchemy import func
    from app.infrastructure.db.models import DBTask
    out: Dict[str, Dict[str, str]] = {}
    rows = (db.query(DBTask.ticker, DBTask.report_type, func.max(DBTask.created_at))
            .filter(DBTask.status == "success", DBTask.report_type.in_(list(PROMPT_UPDATES)))
            .group_by(DBTask.ticker, DBTask.report_type).all())
    for t, rt, d in rows:
        out.setdefault(t, {})[rt] = str(d)
    return out


def dates(db) -> Tuple[Dict[str, str], Dict[str, str]]:
    """(último informe guardado con Claude, último veredicto) por empresa: dos consultas agrupadas."""
    from sqlalchemy import func
    from app.infrastructure.db.models import DBTask
    ok = DBTask.status == "success"
    claude = dict(db.query(DBTask.ticker, func.max(DBTask.created_at))
                  .filter(ok, DBTask.task_id.like("%\\_claude\\_%", escape="\\")).group_by(DBTask.ticker).all())
    verdict = dict(db.query(DBTask.ticker, func.max(DBTask.created_at))
                   .filter(ok, DBTask.report_type == "verdict").group_by(DBTask.ticker).all())
    return claude, verdict


def order_key(tier: Optional[str], st: Dict[str, Any]) -> Tuple[int, int, str]:
    """Orden de la cola: nivel; dentro, primero las empezadas con Claude (terminarlas) y luego el análisis más antiguo
    (sin análisis, delante)."""
    started = 0 < (st.get("done") or 0) < len(REPORTS)
    return TIER_ORDER.get(tier or "", 9), 0 if started else 1, st.get("date") or ""


def queue(db, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Empresas que sigues (cartera, Tier 1-3 y Dudas) con algún informe aún sin rehacer con Claude, en orden."""
    from app.application.services import tier_service
    from app.infrastructure.db.models import DBAsset, DBPortfolioItem
    # la cartera, como en la Base de datos: posiciones abiertas
    held = {p.ticker for p in db.query(DBPortfolioItem.ticker).filter(DBPortfolioItem.is_closed.is_(False)).all()}
    tiers = {a.ticker: tier_service.tier_of(a.is_favorite, a.data, a.ticker in held) or ("dudas" if (a.data or {}).get("status") == "STANDBY" else None)
             for a in tier_service.light_assets(db)}
    claude, verdict = dates(db)
    made = report_dates(db)
    out = []
    for a in db.query(DBAsset).filter(DBAsset.ticker.in_([t for t, v in tiers.items() if v in TIER_ORDER])).all():
        st = state(a.data or {}, claude.get(a.ticker), verdict.get(a.ticker), made.get(a.ticker))
        if not st["complete"] or st["runway_missing"]:
            out.append({"ticker": a.ticker, "name": a.company_name or a.ticker, "tier": tiers[a.ticker], **st})
    out.sort(key=lambda r: order_key(r["tier"], r))
    return out[:limit] if limit else out
