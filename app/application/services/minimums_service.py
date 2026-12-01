"""«Mínimos que exigimos»: lo que no toleramos en una empresa, sea cual sea su nota.

Sin IA ni descargas: con las cuentas guardadas (`full_audit_structure`, las mismas cifras que ven los pilares) y las
notas de los informes. Las notas miden la calidad; los mínimos solo avisan de lo intolerable.

- Crecimiento: FCF por acción y BPA por debajo del 6 % al año (CAGR de medias de 3 años, hasta 10 años, desde el último
  salto anómalo de acciones; con menos de 5 años, «sin datos»). Por acción, así la dilución ya queda descontada: una
  empresa joven que diluye pero crece mucho por acción cumple. Un beneficio o FCF que pasa a negativo incumple.
- Foso: Franquicia ≤ 5, o Pilar 1 < 1.0 con Franquicia ≤ 6. No Franquicia ≤ 6 sola: el 6 es el tope del foso ancho con
  poca pista de crecimiento, y eso ya lo mide el mínimo de crecimiento.
- Rentabilidad: ROIC medio con fondo de comercio < 10 % y ROIIC a 5 años < 10 % (o sin reinversión), salvo que el FCF
  por acción crezca ≥ 12 % al año (la misma prueba por acción que Dirección: compras caras que sí rinden).
- Deuda: deuda neta (con arrendamientos) / EBITDA > 3x en el último año con dato y de media en 3.
- Veredicto: lo descarta. Los descartes de los demás informes quedan «a revisar», no incumplen.
- A revisar también: abogado del diablo ≤ 5/10 (inmunidad baja: frágil o trampa de valor). No incumple ni cambia notas;
  en una de cartera, aviso `destroyer_low`.
Sin rentabilidad ni deuda: bancos, aseguradoras (no los corredores de seguros), bolsas con cámara de compensación y
fabricantes con financiera propia (Deere, Caterpillar: su deuda es la de la financiera).
"""
from typing import Any, Dict, List, Optional

from app.application.services.forensic_ratios_service import COLLAPSE, minimum_metrics
from app.application.services.quality_notes_service import _num
from utils.number_format import es
from utils.parsers import SITUATION_LABELS

MIN_GROWTH = 0.06
MIN_YEARS = 5
MAX_FRANCHISE = 5.0
MIN_PILLAR1 = 1.0
PILLAR1_WITH_FRANCHISE = 6.0   # el Pilar 1 bajo solo cuenta si la Franquicia tampoco pasa de 6 (un pilar viejo y duro
                               # frente a una Franquicia de 8 no basta: tienen que apuntar a lo mismo)
MIN_ROIC = 0.10
PER_SHARE_PROOF = 0.12         # FCF por acción ≥ 12 % al año: el ROIC bajo es por lo pagado en compras que sí rinden
MAX_ND_EBITDA = 3.0
MAX_DESTROYER = 5.0            # abogado del diablo: nota de inmunidad; hasta aquí, alta vulnerabilidad → «a revisar»
# su balance lleva dinero de clientes o una financiera propia: ROIC y deuda / EBITDA no dicen nada del negocio
OWN_FINANCE = {"CME", "ICE", "DB1.DE", "LSEG.L", "0388.HK", "ENX.PA",   # bolsas con cámara de compensación
               "DE", "CAT", "PCAR", "CNH", "HOG", "TOELY"}                 # fabricantes con financiera propia

LABELS = {"growth": "crecimiento", "moat": "foso", "returns": "rentabilidad", "debt": "deuda", "verdict": "veredicto"}
REPORT_NAMES = {"audit": "Auditoría", "franchise": "Franquicia", "mgmt_alloc": "Dirección",
                **{f"rules_pilar{i}": f"Pilar {i}" for i in range(1, 6)}}
MISSING = object()   # una regla sin datos para juzgar


def _pct(v: Optional[float]) -> str:
    if v is None:
        return "—"
    return "negativo" if v == COLLAPSE else f"{es(v * 100, 1)} %"


def is_financial(data: Dict[str, Any], ticker: str = "") -> bool:
    """Banco, aseguradora, bolsa con cámara de compensación o fabricante con financiera propia: el ROIC y la deuda /
    EBITDA no tienen sentido en ellos."""
    industry = (data.get("industry") or "").lower()
    return ("bank" in industry or ("insurance" in industry and "broker" not in industry)
            or ticker.upper() in OWN_FINANCE)


# Cada regla devuelve MISSING (sin datos), None (cumple o no aplica) o el porqué de que no cumple (corto).

def _growth(m, data, ticker):
    fcf_ps, eps = m.get("growth_fcf_ps"), m.get("growth_eps")
    growth = [g for g in (fcf_ps, eps) if g is not None]
    if m.get("growth_years", 0) < MIN_YEARS or not growth:
        return MISSING
    if max(growth) >= MIN_GROWTH:
        return None
    parts = ([f"FCF por acción {_pct(fcf_ps)}"] if fcf_ps is not None else []) + \
            ([f"BPA {_pct(eps)}"] if eps is not None else [])
    return f"{' y '.join(parts)} al año en {m['growth_years']} años (mínimo {_pct(MIN_GROWTH)})"


def _moat(m, data, ticker):
    franchise, pillar1 = _num(data.get("franchise_score")), _num(data.get("rules_pilar1_score"))
    if franchise is None and pillar1 is None:
        return MISSING
    if franchise is not None and franchise <= MAX_FRANCHISE:
        return f"Franquicia {es(franchise, 1)}/10 (mínimo más de {es(MAX_FRANCHISE, 0)})"
    if pillar1 is not None and pillar1 < MIN_PILLAR1 and (franchise is None or franchise <= PILLAR1_WITH_FRANCHISE):
        with_franchise = f" con Franquicia {es(franchise, 1)}" if franchise is not None else ""
        return f"Pilar 1 {es(pillar1, 1)}/2{with_franchise}: sin foso"
    return None


def _returns(m, data, ticker):
    if is_financial(data, ticker):
        return None
    roic, roiic, fcf_ps = m.get("roic_avg"), m.get("roiic5"), m.get("growth_fcf_ps")
    if roic is None:
        return MISSING
    if roic < MIN_ROIC and (roiic is None or roiic < MIN_ROIC) and (fcf_ps is None or fcf_ps < PER_SHARE_PROOF):
        return f"ROIC medio {_pct(roic)} y ROIIC a 5 años {_pct(roiic)}: no cubren el coste de capital"
    return None


def _debt(m, data, ticker):
    if is_financial(data, ticker):
        return None
    last, avg3 = m.get("nd_ebitda_last"), m.get("nd_ebitda_avg3")
    if last is None:
        return MISSING
    if last > MAX_ND_EBITDA and (avg3 or 0) > MAX_ND_EBITDA:
        return f"Deuda neta / EBITDA {es(last, 1)}x, media de 3 años {es(avg3, 1)}x (máximo {es(MAX_ND_EBITDA, 0)}x)"
    return None


def _verdict(m, data, ticker):
    return "El veredicto la descarta" if (data.get("verdict_rejection") or "").strip() else None


def _situation_label(data) -> str:
    """La situación especial que marcó el Pilar 2 (bache, perímetro…), para explicar un crecimiento que incumple."""
    situation = data.get("rules_pilar2_situation")
    if not isinstance(situation, dict) or not situation.get("texto"):
        return ""
    return SITUATION_LABELS.get(situation.get("tipo"), situation.get("tipo") or "")


RULES = (("growth", _growth), ("moat", _moat), ("returns", _returns), ("debt", _debt), ("verdict", _verdict))


def check(data: Dict[str, Any], ticker: str = "") -> Dict[str, Any]:
    """{fails: [{key, label, detail}], review: [texto], missing: [label]}. `missing`: mínimos sin datos para juzgarlos
    (no es «cumple»: la ficha lo dice en el globo)."""
    data = data or {}
    m = minimum_metrics(data.get("full_audit_structure"))
    fails: List[Dict[str, str]] = []
    missing: List[str] = []
    for key, rule in RULES:
        res = rule(m, data, ticker)
        if res is MISSING:
            missing.append(LABELS[key])
        elif res:
            if key == "growth" and _situation_label(data):
                res += f"; situación especial: {_situation_label(data)}"   # sigue incumpliendo: solo explica el porqué
            fails.append({"key": key, "label": LABELS[key], "detail": res})
    review = [f"{name}: {data[f'{key}_rejection'].strip()}" for key, name in REPORT_NAMES.items()
              if (data.get(f"{key}_rejection") or "").strip()]
    destroyer = destroyer_low(data)
    if destroyer is not None:
        review.append(f"Abogado del diablo: {es(destroyer, 1)}/10, alta vulnerabilidad")
    return {"fails": fails, "review": review, "missing": missing}


def destroyer_low(data: Dict[str, Any]) -> Optional[float]:
    """La nota del abogado del diablo si es de alta vulnerabilidad (≤ MAX_DESTROYER); si no, None."""
    score = _num(data.get("thesis_destroyer_score")) if data.get("thesis_destroyer") else None
    return score if score is not None and score <= MAX_DESTROYER else None


def notices(db) -> List[Dict[str, Any]]:
    """Un aviso `min_fail` por empresa de tu cartera que incumple algún mínimo (solo cartera: lo demás se ve como marca
    en la ficha y la Base de datos). La clave lleva qué incumple: si cambia, vuelve a avisar; se cierra al cumplir.
    Aparte, `destroyer_low` si su abogado del diablo es de alta vulnerabilidad."""
    from app.application.services.notification_service import held_tickers
    from app.infrastructure.db.models import DBAsset
    held = held_tickers(db)
    if not held:
        return []
    out = []
    for a in db.query(DBAsset).filter(DBAsset.ticker.in_(held)).all():
        fails = check(a.data or {}, a.ticker)["fails"]
        if fails:
            keys = "+".join(f["key"] for f in fails)
            labels = ", ".join(f["label"] for f in fails)
            out.append({"key": f"minimos|att|min_fail|{a.ticker}|{keys}", "ticker": a.ticker, "kind": "min_fail",
                        "href": f"/ticker/{a.ticker}", "text": f"No cumple los mínimos: {labels}"})
        destroyer = destroyer_low(a.data or {})
        if destroyer is not None:
            out.append({"key": f"minimos|att|destroyer_low|{a.ticker}", "ticker": a.ticker, "kind": "destroyer_low",
                        "href": f"/ticker/{a.ticker}",
                        "text": f"Abogado del diablo {es(destroyer, 1)}/10: alta vulnerabilidad"})
    return out
