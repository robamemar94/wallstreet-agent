"""
Plan de salida de una posición: cuándo recortar por valoración y cuándo salir por el negocio.

Valoración contra el PER justo de la propia empresa, sacado de la valoración base del usuario (crecimiento y múltiplo de
salida): el precio que da REQUIRED_RETURN_PCT al año. Ratio = precio / precio justo (= PER / PER justo).
- ≤ 1,0×: se puede ampliar; > 1,0×: no se amplía (regla del usuario).
- ≥ trim1 (1,5×) → recortar ⅓; ≥ trim2 (2,0×) → salir (vender lo que quede): dos escalones, sin núcleo (02/11/2026).
  El plan propone y avisa; decide el usuario («No lo hago»). Antes: el último tercio no salía nunca por valoración.
- Confirmación: el cierre de cada semana de los últimos CONFIRM_DAYS por encima del corte (así pasan unos resultados).
- En pausa aunque llegue al corte: beneficio hundido (el PER es alto porque cae el beneficio, no porque suba el precio)
  o beneficio acelerando muy por encima del crecimiento supuesto (toca revisar el supuesto, no vender).
Salidas por el negocio: tesis ROTA o kill switch disparado → vender todo.

Cortes y confirmación sacados de una simulación 2019-2026 con 148 empresas (31/10/2026). Sin IA: valoración guardada,
cuentas guardadas e histórico de precios (download_history, 30 min; cierres anuales, 24 h).
"""
import logging
import statistics
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from app.application.services import base_valuation_service as bv
from utils.number_format import es

logger = logging.getLogger(__name__)

REQUIRED_RETURN_PCT = 10.0
STATE_KEY = "exit_plan_state"   # en assets.data: el ciclo de recortes en curso (next_state)
SUMMARY_KEY = "exit_plan_last"   # el último plan calculado (lo leen los avisos sin descargar nada)
DECLINED_KEY = "exit_plan_declined"   # «No lo hago»: ese escalón de ese ciclo ya no avisa
BASE_KEY = "exit_plan_base"    # "ttm": medir sobre el BPA real de 12 meses (cíclica en pico); si no, el BPA a 12 meses de los analistas
CFG_KEY = "exit_plan_cfg"        # justo y cortes de la empresa (ficha ↔ YAML de la tesis): {fair_multiple, trim1_multiple, trim2_multiple, rationale}
LOG_KEY = "exit_plan_log"        # cada «No lo hago», con su porqué (para revisarlo después)
ACTIONS = ("sell_all", "deadline", "trim1", "trim2")
FWD_MAX_GAP = 0.35               # estimación del año en curso a más de un 35 % de la métrica del plan: no cuadra
NEAR_PCT = 10.0                  # aviso «cerca»: le falta esto o menos para el próximo corte
SUMMARY_MAX_DAYS = 8             # un resumen más viejo no avisa (la empresa dejó de calcularse)
DEFAULTS = {"trim1": 1.5, "trim2": 2.0}
CONFIRM_DAYS = 91
DEPRESSED = 0.90                     # BPA por debajo del 90 % de su máximo anterior: beneficio hundido
ESTIMATE_CUT_PCT = 10.0             # previsiones de BPA −10 % o más en 90 días: el PER sube por el beneficio esperado
ACCEL_FACTOR, ACCEL_PP = 2.0, 0.10   # crece más del doble de lo supuesto y más de 10 puntos por encima: acelera
# Múltiplo que justifica el negocio: (1 − gL/ROIC) / (RT − gL), con gL = g/2 entre 3 % y 6 %
TERMINAL_RATE, GL_MIN, GL_MAX, ROIC_CAP = 0.09, 0.03, 0.06, 0.60
BUBBLE_YEARS = ("2020", "2021")      # tipos al 0 %: fuera de la referencia histórica
EXIT_MARGIN = 1.15                   # tu múltiplo de salida más de un 15 % por encima de la referencia prudente: aviso
# Tramos del ahorro (IRPF, desde 2025)
TAX_BRACKETS = ((6000, 0.19), (50000, 0.21), (200000, 0.23), (300000, 0.27), (float("inf"), 0.30))


def settings_for(settings: Optional[Dict[str, Any]], thesis_exit: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Cortes: los de serie, los de Ajustes (settings['exit_plan']) y, encima, los de la tesis (`exit:` del YAML)."""
    out = dict(DEFAULTS)
    for src in ((settings or {}).get("exit_plan") or {}, thesis_exit or {}):
        out.update({k: float(v) for k, v in src.items() if k in DEFAULTS and v})
    # cortes de la tesis en múltiplos absolutos (de sus bandas «muy cara»): mandan sobre los de × precio justo
    for k in ("trim1_multiple", "trim2_multiple", "fair_multiple"):
        if (thesis_exit or {}).get(k):
            out[k] = float(thesis_exit[k])
    out["valuation"] = (thesis_exit or {}).get("valuation", True) is not False
    return out


def savings_tax(gain_eur: float) -> float:
    """IRPF del ahorro de una ganancia (sola, sin otras del año)."""
    tax, prev = 0.0, 0.0
    for top, rate in TAX_BRACKETS:
        if gain_eur <= prev:
            break
        tax += (min(gain_eur, top) - prev) * rate
        prev = top
    return tax


def fair_price(live: Dict[str, Any], rate_pct: float = REQUIRED_RETURN_PCT) -> Optional[float]:
    """Precio que da rate_pct al año con la valoración base (live = base_valuation_service.live)."""
    v = {**live["inputs"], "years": live["years"], "growth": live["inputs"].get("growth") or 0.0}
    p = bv.present_value(v, live["metric_n"], rate_pct)
    return p if p > 0 else None


def earnings_guard(annual: Dict[str, float], growth: float, label: str = "BPA",
                   multiple: str = "PER", estimate_chg: Optional[float] = None) -> Optional[Dict[str, str]]:
    """Motivo para no recortar aunque el precio esté en el corte (None si no hay). annual: {ejercicio: BPA o FCF/acción}.
    El máximo, de los 5 ejercicios anteriores (el FCF oscila: uno muy viejo lo pondría en pausa siempre)."""
    if estimate_chg is not None and estimate_chg <= -ESTIMATE_CUT_PCT:
        # fin de ciclo: los analistas recortan y el PER a 12 meses se dispara con la acción cayendo
        return {"type": "estimates_cut", "short": f"previsiones de {label} {es(estimate_chg, 0)} % en 90 días",
                "text": f"Los analistas recortan las previsiones de {label} un {es(-estimate_chg, 0)} % en 90 días: el "
                        f"{multiple} sube por el beneficio esperado, no por el precio"}
    vals = [annual[y] for y in sorted(annual)]
    if len(vals) < 2:
        return None
    last, prev = vals[-1], vals[-2]
    peak = max(vals[-6:-1])
    if peak > 0 and last < DEPRESSED * peak:
        drop = 100 * (1 - last / peak)
        return {"type": "depressed", "short": f"{label} hundido, un {drop:.0f} % bajo su máximo",
                "text": f"{label} hundido: un {drop:.0f} % por debajo de su máximo; el {multiple} sube por el {label}, "
                        "no por el precio"}
    if prev > 0 and last / prev - 1 > max(ACCEL_FACTOR * growth, growth + ACCEL_PP):
        up = 100 * (last / prev - 1)
        return {"type": "accelerating", "short": f"el {label} crece un {up:.0f} %: revisa tu crecimiento",
                "text": f"El {label} crece un {up:.0f} % frente al {100 * growth:.0f} % supuesto: revisa tu crecimiento "
                        "antes de vender"}
    return None


def confirmation(weekly: List[tuple], level_price: float, today: Optional[date] = None) -> Dict[str, Any]:
    """weekly: [(fecha, cierre)] de los últimos meses, en orden. Desde cuándo cierra cada semana por encima de
    level_price y si ya se cumplen CONFIRM_DAYS."""
    today = today or date.today()
    since = None
    for d, close in reversed(weekly):
        if close < level_price:
            break
        since = d
    if since is None:
        return {"above": False, "since": None, "confirmed": False, "days_left": None}
    covered = bool(weekly) and weekly[0][0] <= today - timedelta(days=CONFIRM_DAYS)
    days = (today - since).days
    # la serie entera por encima pero más corta que la confirmación: sin datos para darla por buena
    confirmed = days >= CONFIRM_DAYS or (since == weekly[0][0] and covered)
    return {"above": True, "since": since, "confirmed": confirmed, "days_left": max(0, CONFIRM_DAYS - days)}


def business_exit(thesis: Optional[Dict[str, Any]], ev: Optional[Dict[str, Any]]) -> Optional[str]:
    """Salida por el negocio: vender todo."""
    if thesis and thesis.get("verdict") == "ROTA":
        return "Tesis ROTA"
    if ev and ev.get("kill_triggered"):
        return "Kill switch disparado: " + ", ".join(k["name"] for k in ev["kill_triggered"])
    return None


def trial(thesis: Optional[Dict[str, Any]], ev: Optional[Dict[str, Any]], today: date) -> Optional[Dict[str, Any]]:
    """Plazo de prueba de la tesis (`exit: {deadline: {date, kpi, text}}` en el YAML): la hipótesis crítica tiene que
    estar en verde (su KPI) antes de esa fecha. Pasada la fecha sin el KPI en verde → vender o revisar la tesis."""
    d = (((thesis or {}).get("extra") or {}).get("exit") or {}).get("deadline") or {}
    try:
        when = date.fromisoformat(str(d.get("date"))[:10])
    except (TypeError, ValueError):
        return None
    status = next((k["eval"]["status"] for p in (ev or {}).get("pillars", []) for k in p["kpis"]
                   if k.get("key") == d.get("kpi")), None)
    return {"date": when.isoformat(), "kpi": d.get("kpi"), "text": d.get("text") or d.get("kpi") or "hipótesis crítica",
            "status": status, "met": status == "green", "due": today > when and status != "green"}


def justified_multiple(roic: Optional[float], growth: float) -> Optional[float]:
    """Múltiplo de salida que justifica el negocio con su ROIC y un crecimiento a largo plazo prudente."""
    if not roic or roic <= 0:
        return None
    roic = min(roic, ROIC_CAP)
    gl = min(max(growth / 2, GL_MIN), GL_MAX)
    return (1 - gl / roic) / (TERMINAL_RATE - gl) if roic > gl else None


def historical_multiple(per_share: Dict[str, float], closes: Dict[str, float], unit: float = 1.0) -> Optional[float]:
    """Mediana del múltiplo de cierre de ejercicio de hasta 10 años, sin 2020 ni 2021."""
    mult = [closes[y] / (v * unit) for y, v in sorted(per_share.items())[-10:]
            if v > 0 and closes.get(y) and y not in BUBBLE_YEARS]
    return statistics.median(mult) if len(mult) >= 3 else None


def exit_check(exit_multiple: Optional[float], fund: Optional[float], hist: Optional[float]) -> Dict[str, Any]:
    """Tu múltiplo de salida frente a las dos referencias; la prudente es la menor."""
    refs = [m for m in (fund, hist) if m]
    prudent = min(refs) if refs else None
    return {"fundamentals": fund, "history": hist, "prudent": prudent,
            "high": bool(exit_multiple and prudent and exit_multiple > EXIT_MARGIN * prudent),
            "bubble": bool(fund and hist and hist > 1.3 * fund)}


def forward_metric(estimates: Optional[Dict[str, Any]], metric0: Optional[float], today: date,
                   ttm: Optional[float] = None) -> Optional[float]:
    """BPA de los próximos 12 meses: lo que queda del ejercicio en curso más la parte del siguiente (estimaciones de los
    analistas). Es la base de las bandas de las tesis. None si no hay estimaciones o no cuadran con la métrica del plan
    (p. ej. un ADR con otra unidad)."""
    rows = {e.get("period"): e for e in (estimates or {}).get("estimates") or []}
    e0, e1 = rows.get("0y"), rows.get("+1y")
    if not e0 or not e1 or not metric0 or not e0.get("value") or not e1.get("value") or not e0.get("fy_end"):
        return None
    if abs(e0["value"] / metric0 - 1) > FWD_MAX_GAP:
        return None
    if ttm and ttm > 0 and not 1 / bv.UNIT_RATIO <= e0["value"] / ttm <= bv.UNIT_RATIO:
        return None   # otra escala que el BPA real (ADR): no vale como base
    left = min(max((date.fromisoformat(str(e0["fy_end"])[:10]) - today).days / 365, 0.0), 1.0)
    return left * e0["value"] + (1 - left) * e1["value"]


def tranche_shares(shares: Optional[float]) -> tuple:
    """Acciones del recorte (un tercio, al menos 1) y de la salida (el resto). Con 1 sola acción, solo la salida."""
    if not shares:
        return 0, 0
    first = max(1, round(shares / 3)) if shares >= 2 else 0
    return first, shares - first


def next_state(state: Optional[Dict[str, Any]], ratio: float, above: bool, shares: Optional[float],
               today: date) -> Optional[Dict[str, Any]]:
    """Ciclo de recortes: empieza al pasar el primer corte (guarda las acciones que tenías) y acaba al volver a ≤ 1,0×.
    Así los tercios se cuentan sobre lo que tenías al entrar, y lo ya vendido no se vuelve a pedir."""
    if ratio <= 1.0 or not shares:
        return None              # sin posición (o vendida entera) no hay ciclo que recordar
    if state and shares > (state.get("base_shares") or 0):
        state = None             # has comprado más: el ciclo viejo ya no vale
    if state or not above:
        return state
    return {"cycle_start": today.isoformat(), "base_shares": shares}


def plan(price: Optional[float], live: Optional[Dict[str, Any]], cfg: Dict[str, Any], *,
         weekly: Optional[List[tuple]] = None, annual: Optional[Dict[str, float]] = None,
         position: Optional[Dict[str, Any]] = None, business: Optional[str] = None,
         check: Optional[Dict[str, Any]] = None, state: Optional[Dict[str, Any]] = None,
         declined: Optional[Dict[str, Any]] = None, deadline: Optional[Dict[str, Any]] = None,
         band_metric: Optional[float] = None, estimate_chg: Optional[float] = None,
         today: Optional[date] = None, ttm_base: bool = False) -> Optional[Dict[str, Any]]:
    """El plan de una empresa. position: {shares, value_eur, cost_eur} si está en cartera; state: el ciclo de recortes
    guardado (next_state); deadline: el plazo de prueba (trial). Sin valoración, solo lo del negocio (o None)."""
    today = today or date.today()
    fair = fair_price(live) if price and live else None
    late = deadline if deadline and deadline["due"] else None
    if not fair:
        if business:
            return _declined({"status": "sell_all", "text": f"{business}: vender todo", "business": business,
                              "ratio": None, "steps": [], "state": state, "ref": business, "deadline": deadline}, declined)
        if late:
            return _declined({"status": "deadline", "text": _late_text(late), "business": None, "ratio": None,
                              "steps": [], "state": state, "ref": late["date"], "deadline": deadline}, declined)
        return None
    metric = live.get("metric", "eps")
    # base de los múltiplos: el BPA a 12 meses (la de las bandas de la tesis) si lo hay; si no, el del año en curso
    # ttm_base (cíclicas en pico): el BPA real de los últimos 12 meses, no el que esperan los analistas
    metric0 = band_metric or (live.get("metric0") if ttm_base else None) or live.get("metric_year0") or live.get("metric0")
    auto_fair = fair
    if cfg.get("fair_multiple") and metric0:   # el justo fijado (ficha o tesis) (con datos reales) manda sobre la base
        fair = cfg["fair_multiple"] * metric0
    label = bv.METRICS.get(metric, {}).get("label", "BPA")
    multiple = bv.METRICS.get(metric, {}).get("multiple", "PER") + (" 12 m" if band_metric else " TTM" if ttm_base else "")
    ratio = price / fair
    growth = live["inputs"].get("growth") or 0.0
    guard = earnings_guard(annual or {}, growth, label, multiple, estimate_chg if band_metric else None)
    shares = (position or {}).get("shares")
    eur_per_unit = (position["value_eur"] / shares / price) if position and shares else None
    targets = [cfg[f"{key}_multiple"] * metric0 if cfg.get(f"{key}_multiple") and metric0 else cfg[key] * fair
               for key in ("trim1", "trim2")]
    confs = [confirmation(weekly or [], target, today) for target in targets]
    new_state = next_state(state, ratio, confs[0]["above"], shares, today)
    base = (new_state or {}).get("base_shares") or shares
    tranches = tranche_shares(base)
    sold = max(0.0, (base or 0) - (shares or 0))
    steps = []
    for k, key in enumerate(("trim1", "trim2"), 1):
        conf, target = confs[k - 1], targets[k - 1]
        level = target / fair
        n, tax = tranches[k - 1], None
        done = bool(n) and sold >= sum(tranches[:k])
        if n and not done and eur_per_unit:
            gain = n * target * eur_per_unit - position["cost_eur"] * n / shares
            tax = savings_tax(max(0.0, gain))
        steps.append({"key": key, "n": k, "level": level, "price": target, "done": done,
                      "multiple": target / metric0 if metric0 else None, "shares": n, "tax_eur": tax, **conf,
                      "actionable": bool(n) and not done})
    on = cfg.get("valuation", True)
    cycle = (new_state or {}).get("cycle_start")
    for st in steps:   # «No lo hago» a este escalón en este ciclo: se salta y se mira el siguiente
        st["declined"] = bool(declined and declined.get("status") == st["key"] and declined.get("ref") == cycle)
    active = [s for s in steps if s["confirmed"]] if on else []
    todo = [s for s in active if s["actionable"] and not s["declined"]]
    near = [s for s in steps if s["above"] and s["actionable"] and not s["declined"]] if on and position else []
    skipped = [s for s in active if s["actionable"] and s["declined"]]
    if business:
        status, text = "sell_all", f"{business}: vender todo"
    elif late:
        status, text = "deadline", _late_text(late)
    elif active and not position:
        status, text = "expensive", f"A {es(ratio, 2)}× su {multiple} justo: muy cara, no comprar"
    elif todo and guard:
        status, text = "paused", "En el corte, pero en pausa"
    elif todo:
        s = todo[0]
        status = s["key"]
        text = "Recortar ⅓ de la posición" if s["n"] == 1 else "Salir: vender lo que queda"
    elif near:
        s = near[0]
        status = "confirming"
        what = "recortar ⅓" if s["n"] == 1 else "salir"
        text = f"A {es(ratio, 2)}× su {multiple} justo: si sigue así {s['days_left']} días más, {what}"
    elif skipped:
        status = "declined"
        text = f"Decidiste no recortar el {date.fromisoformat(declined['date']).strftime('%d/%m/%Y')}"
    elif active:
        pending = [s for s in steps if s["actionable"]]
        status = ("trimmed" if steps[0]["done"] else "above_fair") if pending else "core_only"
        text = (f"Recorte hecho; salir, a {es(pending[0]['level'], 1)}×" if pending and steps[0]["done"]
                else "En el corte de recorte, pero con tan pocas acciones se espera a salir" if pending
                else "Plan cumplido: ya has vendido lo que tocaba")
    elif ratio > 1.0:
        status, text = "above_fair", "Por encima de su precio justo: no ampliar"
    else:
        status, text = "below_fair", "Por debajo de su precio justo: se puede ampliar"
    out = {"ratio": ratio, "fair_price": fair, "fair_multiple": fair / metric0 if metric0 else None,
           "auto_fair_multiple": auto_fair / metric0 if metric0 else None, "metric0": metric0,
           "fair_is_manual": bool(cfg.get("fair_multiple") and metric0),
           "trim_is_manual": [bool(cfg.get(f"{k}_multiple")) for k in ("trim1", "trim2")],
            "multiple_now": price / metric0 if metric0 else None, "multiple_label": multiple, "metric_label": label,
            "growth": growth, "exit_multiple": live["inputs"].get("exit_multiple"), "required": REQUIRED_RETURN_PCT,
            "steps": steps, "status": status, "text": text, "business": business,
            # la pausa solo importa en el corte o camino de él; lejos, sería ruido
            "guard": guard if status in ("paused", "confirming") else None,
            "core_shares": (shares - sum(s["shares"] for s in steps if not s["done"])) if shares else None,
            "valuation_on": on, "check": check, "state": new_state, "deadline": deadline,
            # sin cierres semanales (Yahoo falló) no se sabe si sigue en el corte: no se guarda (no cierra avisos)
            "stale": not weekly, "price_now": price,
            "step": next((s["key"] for s in todo + near), None),
            "ref": business if status == "sell_all" else late["date"] if status == "deadline" else cycle}
    return _declined(out, declined)


def _late_text(late: Dict[str, Any]) -> str:
    return (f"Plazo de prueba vencido el {date.fromisoformat(late['date']).strftime('%d/%m/%Y')} sin {late['text']} "
            "en verde: vender o revisar la tesis")


def _declined(p: Dict[str, Any], declined: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Si dijiste «No lo hago» a este mismo escalón (y ciclo), queda anotado y deja de pedirse."""
    if declined and p["status"] in ACTIONS and declined.get("status") == p["status"] and declined.get("ref") == p.get("ref"):
        p = {**p, "status": "declined", "declined": declined,
             "text": f"Decidiste no hacerlo el {date.fromisoformat(declined['date']).strftime('%d/%m/%Y')}: {p['text'].lower()}"}
    return p


# --- Datos (caché y cuentas guardadas) ---

def weekly_closes(ticker: str) -> List[tuple]:
    """Último cierre de cada semana (con su fecha real, no la del domingo) de los últimos ~4 meses. Del histórico
    diario de download_history (se descarga si no está; caché de 30 min)."""
    from app.application.services.price_monitor_service import download_history
    try:
        df = download_history([ticker], fill=False)
        s = df[ticker].dropna() if ticker in df.columns else None
    except Exception:
        return []
    if s is None or s.empty:
        return []
    s = s[s.index >= s.index[-1] - timedelta(days=CONFIRM_DAYS + 21)]
    last = s.groupby(s.index.to_period("W")).tail(1)
    return [(ix.date(), float(v)) for ix, v in last.items()]


def for_ticker(ticker: str, asset_data: Dict[str, Any], price: Optional[float], *,
               settings: Optional[Dict[str, Any]] = None, thesis: Optional[Dict[str, Any]] = None,
               ev: Optional[Dict[str, Any]] = None, position: Optional[Dict[str, Any]] = None,
               with_check: bool = True, with_weekly: bool = True, levels_only: bool = False,
               live: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Plan de salida con los datos guardados de la empresa (valoración base, cuentas, ciclo de recortes
    `exit_plan_state`) y el histórico de precios. El ciclo nuevo va en el resultado (`state`): lo guarda quien llama."""
    from app.application.services import forensic_ratios_service as fr
    from app.application.services import valuation_reality_service as vr
    from app.application.services.thesis_service import quote_unit_factor
    if live is None and price:
        live = bv.live(ticker, asset_data, price)
    business = business_exit(thesis, ev)
    deadline = trial(thesis, ev, date.today())
    if not live:
        return plan(price, None, {}, business=business, state=asset_data.get(STATE_KEY),
                    declined=asset_data.get(DECLINED_KEY), deadline=deadline)
    metric = live.get("metric", "eps")
    # levels_only (Watchlist, Base de datos, Plano…): solo niveles y cortes; el guardián del beneficio y las revisiones de
    # estimaciones no cambian los precios y piden cambios de divisa y estimaciones (lo más lento en frío)
    fin = None if levels_only else vr.stored_financials(asset_data)
    annual = vr.per_share(fin, metric, vr.fx_by_year(ticker, asset_data.get("currency"))) if fin else {}   # ya en la moneda de cotización
    check = None
    if with_check and fin:
        roics = list(fr.roic_history(fin).values())[-10:]
        roic = sum(roics) / len(roics) if len(roics) >= 3 else None
        unit = quote_unit_factor(asset_data.get("currency"))
        hist = historical_multiple(annual, vr.yearly_closes(ticker), unit)
        # cuentas en otra moneda que la cotización (ADR, EVO en euros y coronas): el múltiplo histórico no vale
        last = annual[sorted(annual)[-1]] if annual else None
        now = live.get("multiple_now")
        if hist and (not last or last <= 0 or not now or not 0.5 <= (price / (last * unit)) / now <= 2):
            hist = None
        check = exit_check(live["inputs"].get("exit_multiple"),
                           justified_multiple(roic, live["inputs"].get("growth") or 0.0), hist)
        check["roic"] = roic
    cfg = settings_for(settings, exit_cfg(asset_data, thesis))
    band, est_chg = None, None
    if metric == "eps" and not levels_only:
        try:   # solo la caché (la llena la precarga): no frena la página
            from app.application.services import estimate_revisions_service
            est_chg = ((estimate_revisions_service.revisions(ticker, fetch=False) or {}).get("chg") or {}).get("90d")
        except Exception:
            est_chg = None
    ttm_base = asset_data.get(BASE_KEY) == "ttm"
    if metric == "eps" and not live["inputs"].get("metric_value") and not ttm_base:
        try:
            band = forward_metric(bv.analyst_eps_estimates(ticker), live.get("metric_year0"), date.today(),
                                  ttm=(live.get("year0") or {}).get("ttm"))
        except Exception:
            band = None
    return plan(price, live, cfg, band_metric=band, estimate_chg=est_chg, weekly=weekly_closes(ticker) if with_weekly else None, annual=annual, position=position,
                business=business, check=check, state=asset_data.get(STATE_KEY), declined=asset_data.get(DECLINED_KEY),
                deadline=deadline, ttm_base=ttm_base)


def entry_level(ticker: str, asset_data: Dict[str, Any], price: Optional[float]) -> Optional[Dict[str, Any]]:
    """Niveles de compra de la empresa, la única base de «barato/caro» en Watchlist, Base de datos, Plano y ficha:
    `price` = Barato (tu PER de compra, `buy_multiple` de la valoración base, por la métrica a 12 meses del plan), `pe`,
    `ganga` (precio al 18 %), `fair` (Justo, solo si lo fijaste tú) y `trim` (primer corte de recorte). Sin PER de compra
    o sin métrica: None («sin valorar»). No descarga cierres semanales."""
    pe = (asset_data.get("base_valuation") or {}).get("buy_multiple")
    if not pe or not price:
        return None
    try:
        live = bv.live(ticker, asset_data, price)   # una sola vez: sirve al plan y a Ganga
        p = for_ticker(ticker, asset_data, price, with_check=False, with_weekly=False, levels_only=True, live=live) or {}
    except Exception:
        logger.exception("Nivel Barato: fallo con %s", ticker)
        return None
    base = p.get("metric0")
    if not base or base <= 0 or pe * base < 0.01:   # BPA negativo o nulo: no hay nivel
        return None
    steps = p.get("steps") or []
    fair = round(p["fair_price"], 2) if p.get("fair_is_manual") and p.get("fair_price") else None
    on = settings_for(None, exit_cfg(asset_data)).get("valuation", True)   # plan apagado: sin corte, sin Burbuja
    return {"price": round(pe * base, 2), "pe": pe, "ganga": (live or {}).get("buy_price"), "fair": fair,
            # el corte sale del Justo: sin Justo fijado tampoco hay Burbuja (no se inventa)
            "trim": round(steps[0]["price"], 2) if fair and on and steps and steps[0].get("price") else None}


ZONE_LABELS = {"ganga": "Ganga", "barato": "Barato", "justo": "Justo", "caro": "Caro", "burbuja": "Burbuja",
               "sobre": "Sobre Barato"}


def zone(price: Optional[float], e: Optional[Dict[str, Any]]) -> Optional[str]:
    """Zona del precio con los niveles razonados de la empresa (`entry_level`), sin porcentajes comunes:
    ganga (≤ precio al 18 % y ≤ Barato) · barato (≤ Barato) · justo (horquilla: hasta la mitad entre Justo y el primer
    corte) · caro (hasta el corte) · burbuja (≥ corte). «sobre»: por encima de Barato sin Justo fijado. None: sin valorar.
    Recortar/Salir son acciones del plan (solo lo que tienes), no zonas."""
    if not e or not price:
        return None
    if e.get("ganga") and price <= min(e["ganga"], e["price"]):
        return "ganga"
    if price <= e["price"]:
        return "barato"
    fair, trim = e.get("fair"), e.get("trim")
    if not fair:
        return "sobre"
    if not trim or trim <= fair:
        return "justo" if price <= fair else "caro"
    if price >= trim:
        return "burbuja"
    return "justo" if price <= (fair + trim) / 2 else "caro"


def full_plan(db, portfolio_service, ticker: str, price: Optional[float] = None) -> Dict[str, Any]:
    """El plan de cualquier empresa (con o sin tesis, en cartera o no) más lo que pinta la ficha: la configuración propia,
    las referencias y el estado. Si la tienes, guarda el ciclo y el resumen como la tesis."""
    from app.application.services.thesis_service import evaluate_thesis
    from app.infrastructure.dependencies import get_settings_from_db
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    from app.infrastructure.repositories.sqlalchemy_thesis_repository import SqlAlchemyThesisRepository
    from app.interfaces.views.thesis_views import INDEX_CACHE, ensure_prices_cached, portfolio_exposure
    asset_repo = SqlAlchemyAssetRepository(db)
    repo = SqlAlchemyThesisRepository(db)
    if price is None:
        ensure_prices_cached([ticker], asset_repo)
        price = (INDEX_CACHE["data"].get(ticker) or {}).get("price")
    brief = next((t for t in repo.list_theses() if t["ticker"] == ticker), None)
    thesis = repo.get_thesis(brief["id"]) if brief else None
    data = asset_repo.get_asset_data(ticker)
    position = portfolio_exposure(portfolio_service, asset_repo)["positions"].get(ticker)
    p = for_ticker(ticker, data, price, settings=get_settings_from_db(db), thesis=thesis,
                   ev=evaluate_thesis(thesis) if thesis else None, position=position) if price else None
    if p and position:
        persist(asset_repo, ticker, data, p)
    own = exit_cfg(data, thesis)
    pe_ia = data.get("fair_pe_data") or {}
    return {"plan": p, "price": price, "held": bool(position), "thesis_id": thesis["id"] if thesis else None,
            "base": data.get(BASE_KEY) or "fwd",
            "cfg": {k: own.get(k) for k in EXIT_FIELDS} | {"rationale": own.get("rationale")},
            "ia_pe": {"value": pe_ia.get("fair_forward_pe"), "manual": bool(pe_ia.get("is_manual"))} if pe_ia else None}


def plan_json(r: Dict[str, Any]) -> Dict[str, Any]:
    """Lo anterior, en JSON (sin fechas ni objetos) para la ficha."""
    p = r.get("plan")
    out = {"price": r.get("price"), "held": r["held"], "thesis_id": r["thesis_id"], "cfg": r["cfg"], "ia_pe": r["ia_pe"],
           "base": r.get("base", "fwd"),
           "defaults": {"trim1": DEFAULTS["trim1"], "trim2": DEFAULTS["trim2"]}, "plan": None}
    if not p:
        return out
    chk = p.get("check") or {}
    out["plan"] = {
        "status": p["status"], "text": p["text"], "ratio": p.get("ratio"), "fair_price": p.get("fair_price"),
        "fair_multiple": p.get("fair_multiple"), "auto_fair_multiple": p.get("auto_fair_multiple"),
        "metric0": p.get("metric0"), "multiple_now": p.get("multiple_now"), "multiple_label": p.get("multiple_label"),
        "metric_label": p.get("metric_label"), "guard": (p.get("guard") or {}).get("text"),
        "valuation_on": p.get("valuation_on"), "step": p.get("step"),
        "steps": [{k: st.get(k) for k in ("n", "level", "multiple", "price", "shares", "done", "declined", "confirmed",
                                          "above", "days_left")} for st in p.get("steps", [])],
        "refs": {"business": chk.get("fundamentals"), "history": chk.get("history"), "high": chk.get("high"),
                 "bubble": chk.get("bubble"), "roic": chk.get("roic")} if chk else None}
    return out


# --- Guardado, «No lo hago», avisos y recálculo en segundo plano ---

def summary(p: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
    """Lo que necesitan los avisos y el Seguimiento, sin volver a calcular."""
    near = next((s for s in p.get("steps", []) if s.get("above") and s.get("actionable")), None)
    return {"date": (today or date.today()).isoformat(), "status": p["status"], "text": p["text"], "ratio": p.get("ratio"),
            "ref": p.get("ref"), "multiple": p.get("multiple_label"), "guard": (p.get("guard") or {}).get("short"),
            "step": p.get("step"), "last_price": p.get("price_now"),
            # para la tabla conjunta (Tesis → Plan de salida), sin recalcular
            "multiple_now": p.get("multiple_now"), "fair_price": p.get("fair_price"), "fair_multiple": p.get("fair_multiple"),
            "steps": [{k: st.get(k) for k in ("n", "multiple", "price", "shares", "done", "declined", "confirmed", "above",
                                               "days_left")} for st in p.get("steps", [])],
            "price": next((s["price"] for s in p.get("steps", []) if s["key"] == p["status"]), None),
            "until": (date.fromisoformat((today or date.today()).isoformat()) + timedelta(days=near["days_left"])).isoformat()
            if near and p["status"] == "confirming" else None}


EXIT_FIELDS = ("fair_multiple", "trim1_multiple", "trim2_multiple")


def set_yaml_exit(text: str, values: Dict[str, Optional[float]], rationale: Optional[str] = None) -> str:
    """Cambia los múltiplos (y su porqué) del bloque `exit:` del YAML de la tesis (o lo crea delante de `pillars:`), sin
    tocar lo demás. Un valor vacío (None) quita su línea: ese múltiplo queda en automático."""
    import re
    import yaml
    fmt = lambda v: str(int(v)) if float(v).is_integer() else str(v)
    lines = {k: (f"  {k}: {fmt(values[k])}\n" if values.get(k) else None) for k in EXIT_FIELDS}
    if rationale is not None:   # "" quita el porqué; None lo deja como está
        lines["rationale"] = ("  rationale: " + yaml.safe_dump(rationale, allow_unicode=True, width=10 ** 6).split("\n...")[0].strip() + "\n"
                              if rationale else None)
    m = re.search(r"^exit:\n((?:[ #].*\n|\n)*)", text, re.M)
    if m:
        block = m.group(1)
        for k, line in lines.items():
            block, n = re.subn(rf"^  {k}:.*\n", lambda _: line or "", block, flags=re.M)
            if not n and line:
                block = line + block
        new = text[:m.start(1)] + block + text[m.end(1):]
    else:
        body = "".join(v for v in lines.values() if v)
        if not body:
            return text
        j = text.index("\npillars:")
        new = text[:j + 1] + "exit:\n" + body + "\n" + text[j + 1:]
    got = (yaml.safe_load(new) or {}).get("exit") or {}
    assert all((float(got[k]) == float(values[k])) if values.get(k) else not got.get(k) for k in EXIT_FIELDS), \
        "el YAML no quedó como se esperaba"
    assert rationale is None or (got.get("rationale") or "") == rationale, "el porqué no quedó como se esperaba"
    return new


def exit_cfg(asset_data: Optional[Dict[str, Any]], thesis: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Lo que vale para el cálculo: la configuración de la empresa (ficha) si existe; si no, el bloque `exit:` de la
    tesis. Lo demás del bloque (valuation, deadline) sigue viviendo solo en la tesis."""
    out = dict(((thesis or {}).get("extra") or {}).get("exit") or {})
    own = (asset_data or {}).get(CFG_KEY)
    if own is not None:
        for k in (*EXIT_FIELDS, "rationale"):
            out.pop(k, None)
        out.update({k: own[k] for k in EXIT_FIELDS if own.get(k)})
        if own.get("rationale"):
            out["rationale"] = own["rationale"]
    return out


def validate_cfg(values: Dict[str, Optional[float]]) -> Dict[str, Optional[float]]:
    """Justo < recortar < salir, cada uno opcional (vacío = automático). Devuelve los valores limpios o ValueError."""
    clean = {}
    for k in EXIT_FIELDS:
        v = values.get(k)
        v = float(v) if v not in (None, "", 0) else None
        if v is not None and v <= 0:
            raise ValueError("Los múltiplos deben ser mayores que 0")
        clean[k] = v
    given = [clean[k] for k in EXIT_FIELDS if clean[k]]
    if given != sorted(given) or len(set(given)) != len(given):
        raise ValueError("Los múltiplos deben ir de menor a mayor: justo, recortar ⅓, salir")
    return clean


def save_cfg(db, ticker: str, values: Dict[str, Optional[float]], rationale: Optional[str] = None,
             reason: Optional[str] = None, period: Optional[str] = None) -> Dict[str, Any]:
    """Guarda justo y cortes de la empresa y, si tiene tesis con YAML, los escribe también ahí (con anotación en el
    timeline): una sola fuente, vista igual en la ficha y en la tesis."""
    import os
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    from app.infrastructure.repositories.sqlalchemy_thesis_repository import SqlAlchemyThesisRepository
    clean = validate_cfg(values)
    asset_repo = SqlAlchemyAssetRepository(db)
    repo = SqlAlchemyThesisRepository(db)
    brief = next((t for t in repo.list_theses() if t["ticker"] == ticker), None)
    thesis = repo.get_thesis(brief["id"]) if brief else None
    data = asset_repo.get_asset_data(ticker)
    before = exit_cfg(data, thesis)
    # rationale None: se deja el que había; "": se borra
    rationale = (before.get("rationale") or "") if rationale is None else rationale.strip()
    same_cfg = all((before.get(k) or None) == clean[k] for k in EXIT_FIELDS)
    if same_cfg and (before.get("rationale") or "") == rationale and data.get(CFG_KEY) is not None:
        return data[CFG_KEY]   # nada ha cambiado: ni YAML, ni reimportación, ni timeline
    cfg = {**clean, "rationale": rationale or None, "updated": date.today().isoformat()}
    if thesis:
        spec_path = (thesis.get("extra") or {}).get("spec_path")
        if spec_path and os.path.exists(spec_path):
            from app.application.services.thesis_service import load_thesis_yaml
            with open(spec_path, encoding="utf-8") as f:
                text = f.read()
            new = set_yaml_exit(text, clean, rationale)   # primero: si falla, no se guarda nada
            with open(spec_path, "w", encoding="utf-8") as f:
                f.write(new)
            repo.import_spec(load_thesis_yaml(spec_path))
        if not same_cfg:   # solo cambiar el porqué no es un ajuste del plan
            was = " · ".join(f"{before[k]:g}x" if before.get(k) else "auto" for k in EXIT_FIELDS)
            now = " · ".join(f"{clean[k]:g}x" if clean[k] else "auto" for k in EXIT_FIELDS)
            body = f"Justo · recortar ⅓ · salir: {was} → {now}" + (f"\nMotivo: {reason}" if reason else "")
            repo.add_event(thesis["id"], date.today().isoformat(), "thesis",
                           f"Plan de salida ajustado{' · ' + period if period else ''}", body, "neutral")
    asset_repo.save_asset_data(ticker, CFG_KEY, cfg)
    return cfg


def sync_from_thesis(asset_repo, ticker: str, thesis: Optional[Dict[str, Any]]) -> bool:
    """Tras importar una tesis (YAML editado a mano, reimportación): su bloque `exit:` manda y se copia a la empresa.
    Un YAML sin múltiplos no borra lo fijado en la ficha (se escribirá en él al guardar); un valor que no es número
    se ignora (no debe romper la importación)."""
    block = ((thesis or {}).get("extra") or {}).get("exit") or {}
    vals = {}
    for k in EXIT_FIELDS:
        try:
            if block.get(k) and float(block[k]) > 0:
                vals[k] = float(block[k])
        except (TypeError, ValueError):
            continue
    if not vals:
        return False
    rationale = block.get("rationale") if isinstance(block.get("rationale"), str) else None
    cfg = {**{k: vals.get(k) for k in EXIT_FIELDS}, "rationale": rationale, "updated": date.today().isoformat()}
    old = asset_repo.get_asset_data(ticker).get(CFG_KEY)
    if old and all(old.get(k) == cfg[k] for k in (*EXIT_FIELDS, "rationale")):
        return False
    asset_repo.save_asset_data(ticker, CFG_KEY, cfg)
    return True


def fresh_summary(asset_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """El último plan guardado si es reciente (uno viejo ya no dice nada: la empresa dejó de calcularse)."""
    last = asset_data.get(SUMMARY_KEY)
    oldest = (date.today() - timedelta(days=SUMMARY_MAX_DAYS)).isoformat()
    return last if last and (last.get("date") or "") >= oldest else None


def persist(asset_repo, ticker: str, asset_data: Dict[str, Any], p: Optional[Dict[str, Any]]) -> None:
    """Guarda el ciclo de recortes (si cambia) y el resumen del plan."""
    if not p:
        if asset_data.get(SUMMARY_KEY):
            asset_repo.save_asset_data(ticker, SUMMARY_KEY, None)
        return
    if p.get("stale"):
        return   # Yahoo no dio los cierres: se queda el plan anterior (y sus avisos) hasta el siguiente cálculo
    if p.get("state") != asset_data.get(STATE_KEY):
        asset_repo.save_asset_data(ticker, STATE_KEY, p.get("state"))
    asset_repo.save_asset_data(ticker, SUMMARY_KEY, summary(p))


def decline(db, asset_repo, ticker: str, reason: str) -> Dict[str, Any]:
    """«No lo hago»: anota el porqué en el Diario y en el registro, y ese escalón (de ese ciclo) deja de avisar."""
    from app.application.services import company_notes_service
    data = asset_repo.get_asset_data(ticker)
    last = data.get(SUMMARY_KEY) or {}
    fresh = (last.get("date") or "") >= (date.today() - timedelta(days=SUMMARY_MAX_DAYS)).isoformat()
    if last.get("status") not in ACTIONS or not fresh:
        raise ValueError("No hay nada pendiente en el plan de salida")
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Escribe por qué")
    today = date.today().isoformat()
    entry = {"date": today, "status": last["status"], "ref": last.get("ref"), "ratio": last.get("ratio"),
             "price": last.get("last_price")}
    asset_repo.save_asset_data(ticker, DECLINED_KEY, entry)
    asset_repo.save_asset_data(ticker, LOG_KEY, (data.get(LOG_KEY) or []) + [{**entry, "text": last["text"], "reason": reason}])
    ratio = f" (a {es(last['ratio'], 2)}× su {last.get('multiple') or 'PER'} justo)" if last.get("ratio") else ""
    company_notes_service.add(db, ticker, f"Plan de salida: no hago «{last['text']}»{ratio}. Porqué: {reason}", today)
    return entry


def notices(db) -> List[Dict[str, Any]]:
    """Avisos del plan de salida de lo que tienes, desde el último plan guardado (sin descargas ni IA):
    exit_trigger (recortar o vender: Bandeja y campana), exit_review (en el corte pero en pausa: revisa la tesis o tu
    crecimiento) y exit_countdown (cuenta atrás de un recorte: solo en Avisos → Otros). La clave lleva el escalón y su
    ciclo: un ciclo nuevo vuelve a avisar."""
    from app.application.services.notification_service import held_tickers
    from app.infrastructure.db.models import DBAsset, DBThesis
    held = held_tickers(db)
    if not held:
        return []
    thesis_ids = {t: i for i, t in db.query(DBThesis.id, DBThesis.ticker).all()}
    out = []
    for a in db.query(DBAsset).filter(DBAsset.ticker.in_(held)).all():
        last = fresh_summary(a.data or {})
        if not last:
            continue
        t, st = a.ticker, last["status"]
        href = f"/tesis/{thesis_ids[t]}#salida" if t in thesis_ids else f"/ticker/{t}#valoracion"
        ref = last.get("ref") or ""
        if st in ACTIONS:
            out.append({"key": f"salida|att|exit_trigger|{t}|{st}|{ref}", "ticker": t, "kind": "exit_trigger", "href": href,
                        "text": f"Plan de salida: {last['text'][0].lower()}{last['text'][1:]}"})
        elif st == "paused":
            out.append({"key": f"salida|att|exit_review|{t}|{ref}|{last.get('step') or ''}", "ticker": t,
                        "kind": "exit_review", "href": href,
                        "text": f"Recorte en pausa: {last.get('guard') or 'revisa la tesis'}"})
        elif st in ("below_fair", "above_fair", "trimmed") and (near := _near(last)):
            out.append({"key": f"salida|att|exit_near|{t}|{ref}|{near['n']}", "ticker": t, "kind": "exit_near", "href": href,
                        "text": f"A un {es(near['gap'], 0)} % de {'recortar ⅓' if near['n'] == 1 else 'salir'} "
                                f"({es(near['price'], 2)})"})
        elif st == "confirming":
            until = date.fromisoformat(last["until"]).strftime("%d/%m") if last.get("until") else None
            text = f"A {es(last['ratio'], 2)}× su {last.get('multiple') or 'PER'} justo"
            text += f": si sigue así hasta el {until}, toca recortar" if until else ": en cuenta atrás para recortar"
            out.append({"key": f"salida|att|exit_countdown|{t}|{ref}|{last.get('step') or ''}", "ticker": t,
                        "kind": "exit_countdown", "href": href,
                        "text": text})
    return out


def _near(last: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """El próximo corte pendiente si le falta NEAR_PCT % o menos (del resumen guardado)."""
    step = next((s for s in last.get("steps") or [] if not s.get("done") and s.get("price")), None)
    price = last.get("last_price")
    if not step or not price:
        return None
    gap = 100 * (step["price"] / price - 1)
    return {"n": step["n"], "gap": gap, "price": step["price"]} if 0 < gap <= NEAR_PCT else None


def refresh_all(db) -> int:
    """Recalcula y guarda el plan de cada posición (lo llama la precarga, cada pocas horas). Devuelve cuántas."""
    from app.application.services.thesis_service import evaluate_thesis
    from app.infrastructure.dependencies import get_portfolio_service, get_settings_from_db
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    from app.infrastructure.repositories.sqlalchemy_thesis_repository import SqlAlchemyThesisRepository
    from app.interfaces.views.thesis_views import INDEX_CACHE, portfolio_exposure
    asset_repo = SqlAlchemyAssetRepository(db)
    exposure = portfolio_exposure(get_portfolio_service(db), asset_repo)
    settings = get_settings_from_db(db)
    repo = SqlAlchemyThesisRepository(db)
    theses = {t["ticker"]: t for t in repo.list_theses()}
    n = 0
    for ticker, position in exposure["positions"].items():
        price = (INDEX_CACHE["data"].get(ticker) or {}).get("price")
        if not price:
            continue
        thesis = theses.get(ticker)
        thesis = repo.get_thesis(thesis["id"]) if thesis else None
        data = asset_repo.get_asset_data(ticker)
        try:
            p = for_ticker(ticker, data, price, settings=settings, thesis=thesis,
                           ev=evaluate_thesis(thesis) if thesis else None, position=position, with_check=False)
        except Exception:
            logger.exception("Plan de salida de %s", ticker)
            continue
        persist(asset_repo, ticker, data, p)
        n += 1
    from app.infrastructure.db.models import DBAsset
    keys = (STATE_KEY, SUMMARY_KEY, DECLINED_KEY)
    for a in db.query(DBAsset).all():   # vendidas enteras: el ciclo viejo no debe valer si vuelves a comprar
        if a.ticker not in exposure["positions"] and any((a.data or {}).get(k) for k in keys) and exposure["positions"]:
            for k in keys:
                asset_repo.save_asset_data(a.ticker, k, None)
    return n
