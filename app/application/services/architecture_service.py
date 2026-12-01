"""
Arquitectura → Plano: la cartera como 15 plazas repartidas por rol (bloque), con un motor económico por empresa.
Sin IA y sin descargas propias (usa lo que ya calcula el Portfolio ideal).

Reglas (pensadas para mantener 20-30 años):
- como mucho `max_positions` empresas; las plazas de cada rol (`slots`) salen de config/portfolio_roles.yaml y se pueden
  cambiar desde la pantalla (settings['architecture']);
- dentro de un bloque, dos plazas no comparten motor (config/portfolio_motors.yaml);
- los rangos de peso dirigen el DINERO NUEVO: un bloque por debajo es donde aportar; por encima, «no aportar», nunca
  «vender» (vender es cosa del plan de salida y de la tesis);
- las empresas cambian de bloque con los años (graduación): se señala, no se fuerza;
- con las plazas llenas no se proponen compras sino cambios, cada uno con su impuesto y lo que tendría que rendir de más la
  sustituta para compensarlo; tope de cambios al año.
"""
import datetime
import os
from typing import Any, Dict, List, Optional

import yaml

from app.application.services.exit_plan_service import savings_tax
from utils.number_format import es

ROLES_PATH = os.path.join("config", "portfolio_roles.yaml")
MOTORS_PATH = os.path.join("config", "portfolio_motors.yaml")
SETTINGS_KEY = "architecture"
MOTOR_KEY = "motor"
RESIDUAL_PCT = 1.0          # una posición por debajo no ocupa plaza de verdad
GROWTH_NORMAL = 0.10        # GROWTH con crecimiento esperado por debajo: ¿pasa a CORE?
OVERSIZE = 1.5              # una posición que pesa más de 1,5 plazas de su bloque: ¿sigue siendo de ese bloque?
SWAP_YEARS = 10             # horizonte para repartir el impuesto de un cambio
SWAP_MIN_EDGE = 2.0         # la sustituta tiene que puntuar al menos esto más que la que sale
USD_HEAVY_PCT = 70.0        # por encima, una candidata en otra divisa suma un poco
ZONE_POINTS = {"ganga": 3.0, "barata": 2.0, "justo": 1.0, "cara": -2.0}
WEAK_VERDICTS = ("DEBILITADA", "ROTA")


# --- configuración ---------------------------------------------------------------------------------------------------

def load_config(overrides: Optional[Dict[str, Any]] = None, roles_path: str = ROLES_PATH,
                motors_path: str = MOTORS_PATH) -> Dict[str, Any]:
    """Roles con sus plazas, motores y topes. overrides = settings['architecture'] (lo cambiado en la pantalla)."""
    with open(roles_path, encoding="utf-8") as f:
        rc = yaml.safe_load(f)
    with open(motors_path, encoding="utf-8") as f:
        motors = yaml.safe_load(f)["motors"]
    ov = overrides or {}
    slots = ov.get("slots") or {}
    roles = [{**r, "slots": int(slots.get(r["key"], r.get("slots") or 0))} for r in rc["roles"]]
    return {"roles": roles, "motors": motors,
            "max_positions": int(ov.get("max_positions") or rc.get("max_positions") or 15),
            "max_swaps_per_year": int(ov.get("max_swaps_per_year") if ov.get("max_swaps_per_year") is not None
                                      else rc.get("max_swaps_per_year", 2))}


def resolve_motor(ticker: str, data: Dict[str, Any], motors: List[Dict[str, Any]]) -> Optional[str]:
    """El motor elegido en la pantalla; si no, el que lista el ticker; si no, el de su industria de Yahoo."""
    keys = {m["key"] for m in motors}
    chosen = (data or {}).get(MOTOR_KEY)
    if chosen in keys:
        return chosen
    for m in motors:
        if ticker in (m.get("tickers") or []):
            return m["key"]
    industry = (data or {}).get("industry")
    for m in motors:
        if industry and industry in (m.get("industries") or []):
            return m["key"]
    return None


def _verdict(d: Dict[str, Any]) -> Optional[float]:
    try:
        return float(str(d.get("verdict_score") or "").split("/")[0])
    except ValueError:
        return None


def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


# --- puntuación ------------------------------------------------------------------------------------------------------

def score(c: Dict[str, Any], block_motors: List[str], portfolio_motors: List[str], usd_heavy: bool,
          max_corr: Optional[float] = None, own_motor_count: int = 0) -> Dict[str, Any]:
    """Lo que aportaría una empresa a un bloque: motor nuevo, precio, calidad, correlación y divisa.
    own_motor_count: para las que ya están, cuántas del bloque comparten su motor (incluida ella); 0 = candidata.
    La que ya está con motor propio puntúa igual que una candidata con motor nuevo: si no, cualquier candidata
    parecida ganaría siempre y el Plano empujaría a rotar."""
    pts, why = 0.0, []
    motor = c.get("motor")
    if not motor:
        why.append("sin motor asignado")
    elif own_motor_count > 1 or (own_motor_count == 0 and motor in block_motors):
        pts -= 3
        why.append("repite motor en el bloque")
    else:
        pts += 3
        why.append("motor propio en el bloque" if own_motor_count else "motor nuevo en el bloque")
        if portfolio_motors.count(motor) <= (1 if own_motor_count else 0):
            pts += 1
            why.append("y en la cartera")
    zone = c.get("zone")
    if zone in ZONE_POINTS:
        pts += ZONE_POINTS[zone]
        why.append(f"zona {zone}")
    else:
        pts -= 1
        why.append("sin valoración")
    v = c.get("verdict")
    if v is not None:
        pts += v - 7
        why.append(f"veredicto {es(v, 1)}")
    if max_corr is not None and max_corr > 0.4:
        pts -= 2 * (max_corr - 0.4)
        why.append(f"correlación {es(max_corr, 2)}")
    if usd_heavy and c.get("currency") and c["currency"] != "USD":
        pts += 0.5
        why.append(f"diversifica divisa ({c['currency']})")
    if c.get("sold_on"):
        pts -= 1
        why.append(f"vendida el {c['sold_on'][8:10]}/{c['sold_on'][5:7]}/{c['sold_on'][:4]}")
    return {"points": round(pts, 1), "why": why}


# --- el plano --------------------------------------------------------------------------------------------------------

def build(cfg: Dict[str, Any], companies: List[Dict[str, Any]], exposure: Dict[str, Any], data: Dict[str, Dict[str, Any]],
          theses: Optional[Dict[str, str]] = None, corr=None, sales: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """companies: las del Portfolio ideal (ticker, name, role, held, value_eur, val); exposure: portfolio_exposure();
    data: assets.data por ticker; theses: veredicto de la tesis por ticker; corr: correlaciones (o None);
    sales: ventas completas recientes {ticker: fecha} (recent_sales)."""
    theses, sales = theses or {}, sales or {}
    motors = cfg["motors"]
    mname = {m["key"]: m["name"] for m in motors}
    positions = exposure.get("positions") or {}

    def enrich(c):
        d = data.get(c["ticker"], {})
        val = c.get("val") or {}
        p = positions.get(c["ticker"]) or {}
        return {"ticker": c["ticker"], "name": c.get("name") or c["ticker"], "role": c.get("role"), "held": bool(c.get("held")),
                "motor": resolve_motor(c["ticker"], d, motors), "motor_set": bool(d.get(MOTOR_KEY)),
                "weight": round(p["weight"], 1) if p.get("weight") is not None else 0.0,
                "value_eur": p.get("value_eur") or 0.0, "cost_eur": p.get("cost_eur") or 0.0,
                "zone": val.get("zone"), "cagr": val.get("cagr"), "verdict": _verdict(d),
                "growth": _num(d.get("expected_growth")), "thesis": theses.get(c["ticker"]),
                "sold_on": None if c.get("held") else sales.get(c["ticker"]),
                "currency": "GBP" if d.get("currency") == "GBp" else d.get("currency")}
    rows = [enrich(c) for c in companies]
    held = [r for r in rows if r["held"]]
    held_t = [r["ticker"] for r in held]
    # con repeticiones: score() cuenta cuántas de la cartera comparten motor
    portfolio_motors = [r["motor"] for r in held if r["motor"] and r["weight"] >= RESIDUAL_PCT]
    usd = sum(r["weight"] for r in held if r["currency"] == "USD")
    usd_heavy = usd > USD_HEAVY_PCT

    def corr_with_held(t):
        if corr is None or t not in getattr(corr, "columns", []):
            return None
        vals = [corr.at[t, h] for h in held_t if h in corr.columns and h != t and corr.at[t, h] == corr.at[t, h]]
        return float(max(vals)) if vals else None

    blocks = []
    for r in cfg["roles"]:
        mine = sorted((h for h in held if h["role"] == r["key"]), key=lambda h: -h["weight"])
        real = [h for h in mine if h["weight"] >= RESIDUAL_PCT]
        motors_in = [h["motor"] for h in real if h["motor"]]
        weight = round(sum(h["weight"] for h in mine), 1)
        band = "bajo" if weight < r["min"] else "alto" if weight > r["max"] else "en_rango"
        plaza_pct = r["max"] / r["slots"] if r["slots"] else None
        for h in mine:
            n = motors_in.count(h["motor"]) if h["motor"] else 0
            h["dup_motor"] = n > 1
            h["score"] = score(h, motors_in, portfolio_motors, usd_heavy, corr_with_held(h["ticker"]), own_motor_count=n)
            h["signals"] = signals(h, r["key"], plaza_pct)
        cands = []
        for c in rows:
            if c["held"] or c["role"] != r["key"]:
                continue
            mc = corr_with_held(c["ticker"])
            cands.append({**c, "max_corr": round(mc, 2) if mc is not None else None,
                          "score": score(c, motors_in, portfolio_motors, usd_heavy, mc)})
        cands.sort(key=lambda c: -c["score"]["points"])
        blocks.append({"key": r["key"], "name": r["name"], "emoji": r.get("emoji"), "color": r.get("color"),
                       "min": r["min"], "max": r["max"], "slots": r["slots"], "weight": weight, "band": band,
                       "gap_pct": round(r["min"] - weight, 1) if band == "bajo" else 0.0,
                       "positions": mine, "occupied": len(real), "free": max(r["slots"] - len(real), 0),
                       "over": max(len(real) - r["slots"], 0),
                       "motors": [{"key": k, "name": mname.get(k, k), "n": motors_in.count(k)} for k in dict.fromkeys(motors_in)],
                       "dup_motors": sorted({k for k in motors_in if motors_in.count(k) > 1}),
                       "candidates": cands[:4], "n_candidates": len(cands)})

    occupied = sum(b["occupied"] for b in blocks)
    full = occupied >= cfg["max_positions"]
    return {"blocks": blocks, "occupied": occupied, "max_positions": cfg["max_positions"], "full": full,
            "free": max(cfg["max_positions"] - occupied, 0),
            "next_money": next_money(blocks, full),
            # con todo lleno, en cualquier bloque; si no, solo donde se repite motor (lo demás se arregla con plazas libres)
            "swaps": swap_options([b for b in blocks if full or b["dup_motors"]], portfolio_motors, usd_heavy),
            "swaps_this_year": swaps_this_year(sales), "max_swaps_per_year": cfg["max_swaps_per_year"],
            "sales": sales,
            "usd_pct": round(usd, 1), "motor_names": mname,
            "top_motors": top_motors(held, mname),
            "no_motor": [h["ticker"] for h in held if not h["motor"]]}


def signals(h: Dict[str, Any], role: str, plaza_pct: Optional[float]) -> List[Dict[str, str]]:
    """Avisos de una posición: cambio de bloque (graduación), tesis débil o posición residual. No obligan a nada."""
    out = []
    if h["weight"] < RESIDUAL_PCT:
        out.append({"kind": "residual", "text": "Residual: complétala o libera la plaza"})
    if plaza_pct and h["weight"] > OVERSIZE * plaza_pct and role in ("OPTIONALITY", "QUALITY"):
        out.append({"kind": "move", "text": f"Pesa {es(h['weight'], 1)} %, más de lo que da una plaza del bloque: ¿sigue siendo {role}?"})
    if role == "GROWTH" and h["growth"] is not None and h["growth"] < GROWTH_NORMAL:
        out.append({"kind": "move", "text": "Su crecimiento esperado se normaliza (< 10 %): ¿pasa a CORE?"})
    if h.get("thesis") in WEAK_VERDICTS:
        out.append({"kind": "review", "text": f"Tesis {h['thesis'].lower()}: revisar"})
    return out


def next_money(blocks: List[Dict[str, Any]], full: bool) -> Optional[Dict[str, Any]]:
    """Dónde va el próximo dinero: el bloque más por debajo de su rango (si no hay, el más lejos del máximo) y, si tiene
    plaza libre y no está todo lleno, su mejor candidata si puntúa en positivo; si no, ampliar lo que ya tiene (si tiene)."""
    if not blocks:
        return None
    below = sorted((b for b in blocks if b["band"] == "bajo"), key=lambda b: -b["gap_pct"])
    b = below[0] if below else max(blocks, key=lambda b: b["max"] - b["weight"])
    best = b["candidates"][0] if b["candidates"] else None
    cand = best if best and best["score"]["points"] > 0 and b["free"] > 0 and not full else None
    return {"block": b["key"], "name": b["name"], "emoji": b.get("emoji"), "gap_pct": b["gap_pct"], "band": b["band"],
            "candidate": cand, "add_existing": not cand and b["occupied"] > 0}


def top_motors(held: List[Dict[str, Any]], names: Dict[str, str], n: int = 4) -> List[Dict[str, Any]]:
    w: Dict[str, float] = {}
    for h in held:
        if h["motor"]:
            w[h["motor"]] = w.get(h["motor"], 0.0) + h["weight"]
    return [{"key": k, "name": names.get(k, k), "pct": round(v, 1)} for k, v in sorted(w.items(), key=lambda x: -x[1])[:n]]


def swap_cost(value_eur: float, cost_eur: float, years: int = SWAP_YEARS) -> Dict[str, Any]:
    """Impuesto de vender (IRPF del ahorro, sin compensar con otras del año) y cuánto tiene que rendir de más al año la
    sustituta, durante `years`, para recuperarlo: (valor / (valor − impuesto))^(1/years) − 1."""
    gain = value_eur - cost_eur
    tax = savings_tax(gain) if gain > 0 else 0.0
    edge = ((value_eur / (value_eur - tax)) ** (1 / years) - 1) * 100 if value_eur > tax > 0 else 0.0
    return {"gain_eur": round(gain), "tax_eur": round(tax), "edge_pp": round(edge, 1), "loss": gain < 0}


def swap_options(blocks: List[Dict[str, Any]], portfolio_motors: List[str], usd_heavy: bool, limit: int = 3) -> List[Dict[str, Any]]:
    """Cambios uno por uno dentro de cada bloque: la peor puntuada por la mejor candidata, si la mejora con claridad."""
    out = []
    for b in blocks:
        real = [p for p in b["positions"] if p["weight"] >= RESIDUAL_PCT]
        if not real or not b["candidates"]:
            continue
        worst = min(real, key=lambda p: p["score"]["points"])
        motors_without = [p["motor"] for p in real if p is not worst and p["motor"]]
        pm_without = list(portfolio_motors)
        if worst["motor"] in pm_without:
            pm_without.remove(worst["motor"])
        best = None
        for c in b["candidates"]:   # puntuada como si la otra ya no estuviera (puede heredar su motor)
            s = score(c, motors_without, pm_without, usd_heavy, c.get("max_corr"))
            if best is None or s["points"] > best[1]["points"]:
                best = (c, s)
        if best and best[1]["points"] - worst["score"]["points"] >= SWAP_MIN_EDGE:
            out.append({"block": b["key"], "out": worst, "in": best[0], "in_score": best[1],
                        "edge_points": round(best[1]["points"] - worst["score"]["points"], 1),
                        "cost": swap_cost(worst["value_eur"], worst["cost_eur"])})
    return sorted(out, key=lambda s: -s["edge_points"])[:limit]


def recent_sales(db, held: List[str], days: int = 365, today: Optional[datetime.date] = None) -> Dict[str, str]:
    """Empresas vendidas del todo en los últimos `days` días: {ticker: fecha de la última venta}."""
    from sqlalchemy import func
    from app.infrastructure.db.models import DBTransaction
    since = ((today or datetime.date.today()) - datetime.timedelta(days=days)).isoformat()
    rows = (db.query(DBTransaction.ticker, func.max(DBTransaction.date))
            .filter(DBTransaction.type == "SELL", DBTransaction.date >= since).group_by(DBTransaction.ticker).all())
    return {t: d[:10] for t, d in rows if t not in set(held)}


def swaps_this_year(sales: Dict[str, str], today: Optional[datetime.date] = None) -> int:
    """Empresas vendidas del todo este año (de recent_sales)."""
    year = str((today or datetime.date.today()).year)
    return sum(1 for d in sales.values() if d[:4] == year)


def compact(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Lo esencial del plano para el prompt del arquitecto de cartera."""
    return {"max_positions": plan["max_positions"], "occupied": plan["occupied"],
            "swaps_this_year": plan["swaps_this_year"], "max_swaps_per_year": plan["max_swaps_per_year"],
            "sold_last_12_months": plan.get("sales") or {},
            "blocks": [{"role": b["key"], "slots": b["slots"], "occupied": b["occupied"], "free": b["free"], "band": b["band"],
                        "positions": [{"ticker": p["ticker"], "motor": plan["motor_names"].get(p["motor"]) if p["motor"] else None,
                                       "signals": [s["text"] for s in p["signals"]]} for p in b["positions"]],
                        "repeated_motors": [plan["motor_names"].get(k, k) for k in b["dup_motors"]],
                        "best_candidates": [{"ticker": c["ticker"], "motor": plan["motor_names"].get(c["motor"]) if c["motor"] else None,
                                             "points": c["score"]["points"]} for c in b["candidates"][:3]]}
                       for b in plan["blocks"]],
            "candidate_motors": {c["ticker"]: plan["motor_names"].get(c["motor"]) for b in plan["blocks"] for c in b["candidates"] if c["motor"]}}
