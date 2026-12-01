"""
Supuestos de la valoración base frente a lo que ha hecho de verdad la empresa.

- Crecimiento (g) de la métrica (BPA o FCF por acción) frente a su crecimiento anual real a 3, 5 y 10 años
  (cuentas anuales de la ficha, sin el LTM). Referencia: 5 años (si no hay, 3; si no, 10).
- Múltiplo de salida (PER o P/FCF) frente a su múltiplo real: cierre de cada año / métrica de ese año; media de 5 años
  y mediana de 10. Referencia: la media de 5 años (si no hay, la mediana de 10).
Veredicto de cada uno: conservador (pides lo mismo o menos que la realidad), ajustado (hasta 5 puntos de crecimiento
o un 20 % de múltiplo por encima) u optimista (más). El global, el peor de los dos. Solo contrasta: no cambia nada.
Sin IA: cuentas guardadas y precios (cierres de fin de año, caché de 24 h).
"""
import statistics
from typing import Any, Dict, List, Optional

from app.application.services import market_cache
from app.application.services.insider_service import annual_shares

GROWTH_MARGIN_PP = 5.0     # hasta 5 puntos por encima del real: ajustado; más: optimista
MULTIPLE_MARGIN = 1.20     # hasta un 20 % por encima del múltiplo real: ajustado; más: optimista
MAX_PLAUSIBLE_PCT = 60.0   # un crecimiento anual de más de ±60 % (parte de casi cero) no es comparable
LABELS = {"good": "conservador", "mid": "ajustado", "bad": "optimista"}
RANK = {"good": 0, "mid": 1, "bad": 2}


def stored_financials(data: Dict[str, Any]) -> Dict[str, Any]:
    """Las cuentas guardadas de la ficha (sin descargar nada), con la misma prioridad que get_financials_history."""
    full = data.get("full_audit_structure")
    if full and full.get("years"):
        out = dict(full)
        for k, v in (full.get("chart_metrics") or {}).items():
            out.setdefault(k, v)
        return out
    for key in ("financials_hist_manual", "financials_hist_15y", "financials_hist_10y"):
        if (data.get(key) or {}).get("years"):
            return data[key]
    return {}


def _num(v) -> Optional[float]:
    try:
        v = float(v)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def per_share(fin: Dict[str, Any], metric: str, fx: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """{ejercicio: métrica por acción} de los ejercicios completos (BPA tal cual; FCF / acciones diluidas medias).
    fx: {año: cambio medio de la moneda de las cuentas a la de cotización} (`fx_by_year`); con él, el resultado ya va en la
    moneda de cotización, y los años sin cambio se dejan fuera."""
    years = [str(y) for y in fin.get("years") or []]
    if metric == "eps":
        vals = fin.get("eps") or []
        out = {y: v for y, v in ((y, _num(vals[i]) if i < len(vals) else None) for i, y in enumerate(years))
               if y.upper() != "LTM" and v is not None}
    else:
        shares = dict(annual_shares(fin) or [])
        fcf = fin.get("fcf") or []
        out = {}
        for i, y in enumerate(years):
            f, s = (_num(fcf[i]) if i < len(fcf) else None), shares.get(y)
            if y.upper() != "LTM" and f is not None and s:
                out[y] = f / s
    return {y: v * fx[y] for y, v in out.items() if y in fx} if fx else out


def fx_by_year(ticker: str, quote_currency: Optional[str]) -> Dict[str, float]:
    """Cambio medio de cada año de la moneda de las cuentas a la de cotización (Accelleron: cuentas en USD, cotiza en CHF).
    {} si es la misma moneda o no hay dato. Sin esto, el cierre en francos se divide por un BPA en dólares y el múltiplo
    real sale un 20 % más bajo (03/11/2026). Caché de 24 h."""
    from app.application.services.thesis_service import MINOR_UNITS

    def download():
        try:
            import yfinance as yf
            info = yf.Ticker(ticker).info or {}
            rep = info.get("financialCurrency")
            quote = MINOR_UNITS.get(quote_currency or "", (quote_currency, 1.0))[0]
            if not rep or not quote or rep == quote:
                return {}
            h = yf.Ticker(f"{rep}{quote}=X").history(period="11y", interval="1mo")["Close"].dropna()
            by_year = h.groupby(h.index.year).mean()
            return {str(y): float(v) for y, v in by_year.items()}
        except Exception:
            return None
    return market_cache.cached("fx_by_year_v1", f"{ticker}|{quote_currency}", download, ttl_hours=24) or {}


def _cagr(series: Dict[str, float], n: int) -> Optional[float]:
    ys = sorted(series)
    if len(ys) <= n:
        return None
    a, b = series[ys[-1 - n]], series[ys[-1]]
    if a <= 0 or b <= 0:
        return None
    g = 100 * ((b / a) ** (1 / n) - 1)
    return g if abs(g) <= MAX_PLAUSIBLE_PCT else None


def yearly_closes_from(dates: List[str], close: List[float]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for d, c in zip(dates or [], close or []):
        if c is not None:
            out[str(d)[:4]] = float(c)   # el último cierre de cada año
    return out


def yearly_closes(ticker: str) -> Dict[str, float]:
    """Último cierre de cada año (10 años, mensual). Caché de 24 h."""
    def download():
        try:
            import yfinance as yf
            h = yf.Ticker(ticker).history(period="10y", interval="1mo", auto_adjust=False)["Close"].dropna()
            return yearly_closes_from([d.strftime("%Y-%m-%d") for d in h.index], list(h))
        except Exception:
            return None
    return market_cache.cached("yearly_closes_v1", ticker, download, ttl_hours=24) or {}


TTM_TOLERANCE = 2.0   # el último ejercicio y el TTM de Yahoo no pueden diferir más de 2x: si no, no son por la misma acción


BUBBLE_YEARS = ("2020", "2021")   # tipos al 0 %: fuera de la referencia histórica (como en exit_plan_service)


def _quantile(vals: List[float], q: float) -> float:
    """Percentil q (0-1) con interpolación."""
    v = sorted(vals)
    k = (len(v) - 1) * q
    lo = int(k)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (k - lo)


def forward_multiples(per_share_by_year: Dict[str, float], closes: Dict[str, float], unit: float = 1.0) -> List[float]:
    """Múltiplo a 12 meses que hubo de verdad: cierre del año Y entre la métrica del año Y+1 (últimos 10, sin 2020-21)."""
    out = []
    for y in sorted(per_share_by_year)[-11:]:
        nxt = per_share_by_year.get(str(int(y) + 1)) if y.isdigit() else None
        if nxt and nxt > 0 and closes.get(y) and y not in BUBBLE_YEARS:
            out.append(closes[y] / (nxt * unit))
    return out


def history(fin: Dict[str, Any], closes: Dict[str, float], unit: float = 1.0, fx: Optional[Dict[str, float]] = None,
            ttm: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """Lo real, por métrica: crecimiento anual a 3, 5 y 10 años y múltiplo (media de 5 años, mediana de 10).
    unit: de la divisa principal a la unidad en que cotiza (100 si cotiza en peniques: Londres).
    fx: cambio de la moneda de las cuentas a la de cotización por año (`fx_by_year`), si son distintas.
    ttm: {métrica: valor por acción de los últimos 12 meses según Yahoo, en la divisa principal}. Si el último ejercicio
    no cuadra con él (ADR: las cuentas son por acción ordinaria y el precio por ADR), el múltiplo no es comparable y
    se deja sin dato; el crecimiento sí (no depende de la escala)."""
    out = {}
    for metric in ("eps", "fcf"):
        s = per_share(fin, metric, fx)
        mult = [closes[y] / (v * unit) for y, v in sorted(s.items()) if v > 0 and closes.get(y)]
        ref = (ttm or {}).get(metric)
        s_ok = True
        if s and ref and ref > 0 and not 1 / TTM_TOLERANCE <= s[sorted(s)[-1]] / ref <= TTM_TOLERANCE:
            mult, s_ok = [], False
        last5, last10 = mult[-5:], mult[-10:]
        fwd = forward_multiples(s, closes, unit) if s_ok else []
        out[metric] = {"cagr3": _cagr(s, 3), "cagr5": _cagr(s, 5), "cagr10": _cagr(s, 9 if len(s) == 10 else 10),
                       "mult_avg5": sum(last5) / len(last5) if len(last5) >= 3 else None,
                       "mult_med10": statistics.median(last10) if len(last10) >= 5 else None,
                       "fwd_low10": _quantile(fwd, 0.25) if len(fwd) >= 5 else None,   # «bajo normal»: percentil 25, no el mínimo
                       "fwd_med10": statistics.median(fwd) if len(fwd) >= 5 else None,
                       "years": len(s)}
    return out


def verdict(v: Optional[Dict[str, Any]], hist: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Veredicto de los supuestos de la valoración guardada v frente a lo real (None si no hay con qué comparar)."""
    if not v or not hist:
        return None
    h = hist.get(v.get("metric", "eps")) or {}
    g = 100 * (v.get("growth") or 0.0)
    ref_g = next((h[k] for k in ("cagr5", "cagr3", "cagr10") if h.get(k) is not None), None)
    growth = None
    if ref_g is not None:
        d = g - ref_g
        growth = {"tone": "good" if d <= 0 else "mid" if d <= GROWTH_MARGIN_PP else "bad", "assumed": g, "real": ref_g, "diff_pp": d}
    m = v.get("exit_multiple")
    ref_m = h.get("mult_avg5") or h.get("mult_med10")
    multiple = None
    if m and ref_m:
        r = m / ref_m
        multiple = {"tone": "good" if r <= 1 else "mid" if r <= MULTIPLE_MARGIN else "bad", "assumed": m, "real": ref_m, "diff_pct": 100 * (r - 1)}
    parts = [p for p in (growth, multiple) if p]
    if not parts:
        return None
    tone = max((p["tone"] for p in parts), key=RANK.get)
    return {"tone": tone, "label": LABELS[tone], "growth": growth, "multiple": multiple}


def warning(vd: Optional[Dict[str, Any]], unit: str = "PER") -> Optional[str]:
    """Texto corto para los avisos: solo si los supuestos son optimistas."""
    from utils.number_format import es
    if not vd or vd["tone"] != "bad":
        return None
    why = []
    if vd["growth"] and vd["growth"]["tone"] == "bad":
        why.append(f"crecimiento {es(vd['growth']['assumed'], 1)}% frente a {es(vd['growth']['real'], 1)}% real")
    if vd["multiple"] and vd["multiple"]["tone"] == "bad":
        why.append(f"{unit} de salida {es(vd['multiple']['assumed'], 1)}x frente a {es(vd['multiple']['real'], 1)}x real")
    return "supuestos optimistas (" + "; ".join(why) + ")"


def for_ticker(ticker: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Veredicto con las cuentas guardadas y los cierres de fin de año en caché (para la Watchlist)."""
    from app.application.services import base_valuation_service as bv
    from app.application.services.thesis_service import quote_unit_factor
    v = bv.stored(data)
    fin = stored_financials(data)
    if not v or not fin:
        return None
    unit, metric = quote_unit_factor(data.get("currency")), v.get("metric", "eps")
    ttm = bv.ttm_metric(ticker, metric)   # en la unidad de cotización; ya en caché por la valoración
    return verdict(v, history(fin, yearly_closes(ticker), unit, fx_by_year(ticker, data.get("currency")),
                              {metric: ttm / unit} if ttm else None))
