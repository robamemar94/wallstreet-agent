"""
Arquitecto de cartera: análisis de la cartera entera con Gemini Pro, solo al pulsar «Analizar cartera» (Portfolio ideal →
Análisis). El prompt está en config/portfolio_architect.md (se lee en cada llamada: editarlo no requiere reiniciar).

La app le pasa los datos ya calculados (pesos, roles, notas de los análisis, valoración, tesis, lecciones) y, por bloque
(rol), la diversificación interna: N efectivo, peso de la mayor, reparto por sector/país/divisa y correlación media de
1 año. Así la IA opina sobre motores económicos y decisiones, no sobre cifras que se inventaría.

Cada análisis se guarda (settings, clave RUNS_KEY; los MAX_RUNS últimos) para ver el último y compararlo con el anterior.
"""
import datetime
import json
import logging
import os
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

from app.infrastructure.db.models import DBSetting

logger = logging.getLogger(__name__)

PROMPT_PATH = os.path.join("config", "portfolio_architect.md")
RUNS_KEY = "portfolio_architect_runs"
MAX_RUNS = 8
CORR_DAYS = 252          # un año de sesiones
CORR_MIN_WEEKS = 30      # con menos semanas en común, sin correlación
CORR_HIGH = 0.6          # pares de la cartera que se mueven juntos (semanal)
ACTIONS = ("mantener", "ampliar", "reducir", "sustituir", "vender", "comprar")
CONFIDENCE = ("alta", "media", "baja")
SCORE_KEYS = ("moat", "model", "mgmt", "cap", "fin", "audit", "verdict")
METRIC_KEYS = ("roic", "operating_margin", "gross_margin", "expected_growth", "fcf_yield", "forward_pe", "peg_ratio",
               "net_debt_to_ebitda", "beta", "dividend_yield")

SCHEMA = """
Responde SOLO con un objeto JSON válido (sin ``` ni texto fuera), en español, con esta forma:
{"headline": "una frase: el diagnóstico de la cartera",
 "diagnosis": {"quality": "2-3 frases sobre la calidad general",
               "real_diversification": "2-3 frases: diversificación real frente a la aparente",
               "strengths": ["3-4 fortalezas"], "weaknesses": ["3-4 debilidades"], "structural_risks": ["2-4 riesgos"]},
 "blocks": [{"role": "CORE|QUALITY|GROWTH|OPTIONALITY",
             "verdict": "bien diversificado|mejorable|concentrado",
             "dominant_driver": "motor económico del que más depende el bloque",
             "diversification": "2 frases sobre la diversificación interna del bloque",
             "weight_target_pct": 0,
             "missing": ["qué le falta al bloque"], "excess": ["qué le sobra o se repite"],
             "fix": "el cambio concreto que más lo mejoraría"}],
 "positions": [{"ticker": "", "role": "rol que debería tener", "role_change": "solo si cambia: rol anterior, si no null",
                "function": "su función en una frase", "unique": "qué aporta que no aporten las demás",
                "quality": 0, "valuation": "atractiva|razonable|exigente|sin datos", "driver": "motor económico principal",
                "main_risk": "", "action": "mantener|ampliar|reducir|sustituir|vender|comprar",
                "weight_now_pct": 0, "weight_target_pct": 0, "confidence": "alta|media|baja",
                "why": "por qué esa acción (hecho / estimación / juicio)", "wrong_if": "qué tendría que pasar para equivocarte",
                "replace_with": "ticker candidato si la acción es sustituir, si no null"}],
 "drivers": [{"driver": "", "tickers": [""], "weight_pct": 0, "comment": ""}],
 "redundancies": [{"tickers": [""], "keep": "", "why": ""}],
 "missing": [{"function": "", "role": "", "why": "", "candidates": ["tickers de las candidatas"], "external_idea": "idea externa o null"}],
 "priorities": [{"action": "", "impact": "alto|medio|bajo", "why": ""}],
 "missing_data": ["datos que faltan y que cambiarían el análisis"]}
Reglas del JSON: «positions» lleva TODAS las empresas en cartera y las candidatas con acción «comprar» (no el resto);
«quality» de 1 a 10; los weight_target_pct de positions suman 100; «priorities», como mucho 5, de más a menos impacto;
todo lo que no sea «mantener» cuenta como cambio (como mucho 5)."""


# --- cifras calculadas ---------------------------------------------------------------------------------------------

def _shares(rows: List[Dict[str, Any]], key: str, total: float) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for r in rows:
        k = r.get(key) or "Desconocido"
        out[k] = out.get(k, 0.0) + r["value_eur"]
    return {k: round(100 * v / total, 1) for k, v in sorted(out.items(), key=lambda x: -x[1])} if total else {}


def avg_corr(corr: Optional[pd.DataFrame], tickers: Iterable[str]) -> Optional[float]:
    """Correlación media de los pares (sin la diagonal); None si hay menos de dos con histórico."""
    if corr is None:
        return None
    ts = [t for t in tickers if t in corr.columns]
    vals = [corr.at[a, b] for i, a in enumerate(ts) for b in ts[i + 1:] if pd.notna(corr.at[a, b])]
    return round(float(sum(vals) / len(vals)), 2) if vals else None


def concentration(rows: List[Dict[str, Any]], total_portfolio: float, corr: Optional[pd.DataFrame] = None) -> Dict[str, Any]:
    """Diversificación de un grupo de posiciones (un bloque o la cartera entera).
    rows: [{ticker, value_eur, sector, industry, country, currency}]. Los repartos son % del propio grupo."""
    rows = [r for r in rows if (r.get("value_eur") or 0) > 0]
    total = sum(r["value_eur"] for r in rows)
    if not total:
        return {"n": 0, "weight_pct": 0.0}
    w = [r["value_eur"] / total for r in rows]
    top = max(rows, key=lambda r: r["value_eur"])
    return {
        "n": len(rows),
        "weight_pct": round(100 * total / total_portfolio, 1) if total_portfolio else None,
        "effective_n": round(1 / sum(x * x for x in w), 1),      # 1/Σw²: cuántas posiciones iguales equivaldrían
        "largest": {"ticker": top["ticker"], "share_of_group_pct": round(100 * top["value_eur"] / total, 1)},
        "by_sector": _shares(rows, "sector", total),
        "by_industry": _shares(rows, "industry", total),
        "by_country": _shares(rows, "country", total),
        "by_currency": _shares(rows, "currency", total),
        "avg_corr_1y": avg_corr(corr, [r["ticker"] for r in rows]),
    }


def high_pairs(corr: Optional[pd.DataFrame], tickers: List[str], threshold: float = CORR_HIGH) -> List[Dict[str, Any]]:
    if corr is None:
        return []
    ts = [t for t in tickers if t in corr.columns]
    pairs = [{"a": a, "b": b, "corr": round(float(corr.at[a, b]), 2)} for i, a in enumerate(ts) for b in ts[i + 1:]
             if pd.notna(corr.at[a, b]) and corr.at[a, b] >= threshold]
    return sorted(pairs, key=lambda p: -p["corr"])


def closest_held(corr: Optional[pd.DataFrame], ticker: str, held: List[str]) -> Optional[Dict[str, Any]]:
    """La posición de la cartera que más se parece (en precio) a una candidata."""
    if corr is None or ticker not in corr.columns:
        return None
    vals = [(h, corr.at[ticker, h]) for h in held if h in corr.columns and h != ticker and pd.notna(corr.at[ticker, h])]
    if not vals:
        return None
    h, c = max(vals, key=lambda x: x[1])
    return {"ticker": h, "corr": round(float(c), 2)}


def correlations(tickers: List[str], cached_only: bool = False) -> Optional[pd.DataFrame]:
    """Correlación de los rendimientos semanales del último año. Semanales y no diarios: las bolsas europeas cierran antes
    que las de EE. UU. y, con datos diarios, la correlación entre ellas sale artificialmente baja.
    cached_only: solo con el histórico que ya esté en caché (al abrir una página: sin ir a Yahoo)."""
    from app.application.services import price_monitor_service as pm
    try:
        df = pm.cached_history(tickers) if cached_only else pm.download_history(tickers, fill=False)
    except Exception as e:
        logger.warning("Arquitecto de cartera: sin histórico para las correlaciones (%s)", str(e)[:120])
        return None
    if df is None or df.empty:
        return None
    closes = df[[t for t in tickers if t in df.columns]].tail(CORR_DAYS + 5)
    closes.index = pd.to_datetime(closes.index)
    rets = closes.resample("W-FRI").last().pct_change(fill_method=None).iloc[1:]
    return rets.corr(min_periods=CORR_MIN_WEEKS)


# --- datos de cada empresa ------------------------------------------------------------------------------------------

def _list(v, n: int = 2, size: int = 170) -> List[str]:
    if isinstance(v, str) and v.strip().startswith("["):
        try:
            v = json.loads(v)
        except ValueError:
            v = [v]
    if isinstance(v, str):
        v = [v]
    return [str(x)[:size] for x in (v or [])[:n] if x]


def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 3) if f == f else None


def profile(ticker: str, d: Dict[str, Any], thesis: Optional[Dict[str, Any]], val: Optional[Dict[str, Any]],
            light: bool = False) -> Dict[str, Any]:
    """Lo que la IA necesita de una empresa. light=True (candidatas): sin pros y contras."""
    from app.application.services.distribution_service import COUNTRY_ES, SECTOR_ES
    out: Dict[str, Any] = {
        "ticker": ticker, "name": d.get("company_name") or ticker,
        "business": (d.get("business_summary") or "")[:220] or None,
        "sector": SECTOR_ES.get(d.get("sector"), d.get("sector")), "industry": d.get("industry"),
        "country": COUNTRY_ES.get(d.get("country"), d.get("country")), "currency": d.get("currency"),
        "scores": {k: d[f"{k}_score"] for k in SCORE_KEYS if d.get(f"{k}_score")} or None,
        "metrics": {k: _num(d.get(k)) for k in METRIC_KEYS if _num(d.get(k)) is not None} or None,
    }
    if val and val.get("cagr") is not None:
        out["valuation"] = {"cagr": round(val["cagr"], 1), "zone": val.get("zone")}
    if thesis:
        out["thesis"] = thesis
    if not light:
        out["pros"] = _list(d.get("verdict_pros")) + _list(d.get("moat_pros"), 1)
        out["cons"] = _list(d.get("verdict_cons")) + _list(d.get("moat_cons"), 1)
    return {k: v for k, v in out.items() if v not in (None, [], {})}


def build_context(db, companies: List[Dict[str, Any]], exposure: Dict[str, Any], data: Dict[str, Dict[str, Any]],
                  roles: List[Dict[str, Any]], corr: Optional[pd.DataFrame] = "auto") -> Dict[str, Any]:
    """companies: las del Portfolio ideal (ticker, role, held, value_eur, val…); data: assets.data por ticker."""
    from app.application.services import lessons_service
    from app.infrastructure.db.models import DBThesis
    total = exposure.get("total_eur") or 0.0
    positions = exposure.get("positions") or {}
    theses = {t.ticker: {"verdict": t.verdict, "summary": (t.summary or "")[:260] or None}
              for t in db.query(DBThesis).filter(DBThesis.status != "CERRADA").all()}
    held = [c for c in companies if c.get("held")]
    cands = [c for c in companies if not c.get("held") and c.get("role")]
    if isinstance(corr, str):
        corr = correlations([c["ticker"] for c in held + cands])

    def row(c):   # para las cifras de concentración
        p = profile(c["ticker"], data.get(c["ticker"], {}), None, None, light=True)
        return {"ticker": c["ticker"], "value_eur": c.get("value_eur") or 0.0, **{k: p.get(k) for k in ("sector", "industry", "country", "currency")}}
    rows = {c["ticker"]: row(c) for c in held}
    held_t = [c["ticker"] for c in held]

    out_held = []
    for c in sorted(held, key=lambda c: -(c.get("value_eur") or 0)):
        p = positions.get(c["ticker"]) or {}
        out_held.append({**profile(c["ticker"], data.get(c["ticker"], {}), theses.get(c["ticker"]), c.get("val")),
                         "role": c.get("role"), "weight_pct": round(100 * (c.get("value_eur") or 0) / total, 1) if total else None,
                         "pnl_pct": round(p["pnl_pct"], 1) if p.get("pnl_pct") is not None else None})
    out_cands = []
    for c in cands:
        out_cands.append({**profile(c["ticker"], data.get(c["ticker"], {}), theses.get(c["ticker"]), c.get("val"), light=True),
                          "role": c["role"], "most_similar_held": closest_held(corr, c["ticker"], held_t)})

    blocks = []
    for r in roles:
        members = [rows[c["ticker"]] for c in held if c.get("role") == r["key"]]
        blocks.append({"role": r["key"], "name": r["name"], "target_min_pct": r["min"], "target_max_pct": r["max"],
                       "objective": r["objective"], **concentration(members, total, corr),
                       "tickers": [m["ticker"] for m in sorted(members, key=lambda m: -m["value_eur"])]})
    no_role = [c["ticker"] for c in held if not c.get("role")]
    return {
        "date": datetime.date.today().isoformat(),
        "portfolio_value_eur": round(total),
        "portfolio": concentration(list(rows.values()), total, corr),
        "blocks": blocks,
        "held_without_role": no_role,
        "high_corr_pairs_1y": high_pairs(corr, held_t),
        "positions": out_held,
        "candidates": out_cands,
        "lessons": lessons_service.decalogue(db),
    }


# --- prompt, llamada y guardado -------------------------------------------------------------------------------------

def load_prompt(path: str = PROMPT_PATH) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def build_prompt(context: Dict[str, Any], template: Optional[str] = None) -> str:
    head = (template or load_prompt()).replace("{fecha}", context.get("date") or datetime.date.today().isoformat())
    data = json.dumps(context, ensure_ascii=False, default=str)
    return f"{head}\n\n## DATOS\n{data}\n{SCHEMA}"


def _str(v, size: int = 400) -> Optional[str]:
    return str(v).strip()[:size] if v not in (None, "", "null") else None


def _strs(v, n: int = 8) -> List[str]:
    if not isinstance(v, list):   # un texto suelto en lugar de una lista no se parte letra a letra
        return []
    return [s for s in (_str(x) for x in v[:n] if not isinstance(x, (dict, list))) if s]


def _by_weight(rows: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    """De más a menos peso; sin peso, al final (en Jinja, ordenar None junto a números rompe la página)."""
    return sorted(rows, key=lambda r: (r.get(key) is None, -(r.get(key) or 0)))


def normalize(data: Dict[str, Any], role_keys: List[str], held: List[str]) -> Dict[str, Any]:
    """Lo que devuelve la IA, limpio: acciones y roles válidos, números como números, nada fuera de lo esperado."""
    def f(v):
        n = _num(v)
        return round(n, 1) if n is not None else None

    def role(v):
        v = (v or "").strip().upper() if isinstance(v, str) else None
        return v if v in role_keys else None

    diag = data.get("diagnosis") if isinstance(data.get("diagnosis"), dict) else {}
    positions = []
    for p in data.get("positions") or []:
        if not isinstance(p, dict) or not p.get("ticker"):
            continue
        action = (_str(p.get("action"), 20) or "").lower()
        confidence = (_str(p.get("confidence"), 10) or "").lower()
        positions.append({
            "ticker": str(p["ticker"]).strip(), "held": str(p["ticker"]).strip() in held,
            "role": role(p.get("role")), "role_change": role(p.get("role_change")),
            "function": _str(p.get("function")), "unique": _str(p.get("unique")), "quality": f(p.get("quality")),
            "valuation": _str(p.get("valuation"), 20), "driver": _str(p.get("driver"), 80), "main_risk": _str(p.get("main_risk")),
            "action": action if action in ACTIONS else "mantener",
            "weight_now_pct": f(p.get("weight_now_pct")), "weight_target_pct": f(p.get("weight_target_pct")),
            "confidence": confidence if confidence in CONFIDENCE else None,
            "why": _str(p.get("why"), 600), "wrong_if": _str(p.get("wrong_if")), "replace_with": _str(p.get("replace_with"), 20),
        })
    blocks = [{"role": role(b.get("role")), "verdict": _str(b.get("verdict"), 40), "dominant_driver": _str(b.get("dominant_driver"), 120),
               "diversification": _str(b.get("diversification"), 600), "weight_target_pct": f(b.get("weight_target_pct")),
               "missing": _strs(b.get("missing")), "excess": _strs(b.get("excess")), "fix": _str(b.get("fix"))}
              for b in data.get("blocks") or [] if isinstance(b, dict) and role(b.get("role"))]
    return {
        "headline": _str(data.get("headline")) or "",
        "diagnosis": {"quality": _str(diag.get("quality"), 800), "real_diversification": _str(diag.get("real_diversification"), 800),
                      "strengths": _strs(diag.get("strengths")), "weaknesses": _strs(diag.get("weaknesses")),
                      "structural_risks": _strs(diag.get("structural_risks"))},
        "blocks": blocks,
        "positions": _by_weight(positions, "weight_target_pct"),
        "drivers": _by_weight([{"driver": _str(d.get("driver"), 120), "tickers": _strs(d.get("tickers"), 20),
                                "weight_pct": f(d.get("weight_pct")), "comment": _str(d.get("comment"))}
                               for d in data.get("drivers") or [] if isinstance(d, dict) and d.get("driver")], "weight_pct"),
        "redundancies": [{"tickers": _strs(r.get("tickers"), 6), "keep": _str(r.get("keep"), 20), "why": _str(r.get("why"))}
                         for r in data.get("redundancies") or [] if isinstance(r, dict) and _strs(r.get("tickers"))],
        "missing": [{"function": _str(m.get("function"), 160), "role": role(m.get("role")), "why": _str(m.get("why")),
                     "candidates": _strs(m.get("candidates"), 6), "external_idea": _str(m.get("external_idea"), 160)}
                    for m in data.get("missing") or [] if isinstance(m, dict) and m.get("function")],
        "priorities": [{"action": _str(p.get("action")), "impact": _str(p.get("impact"), 10), "why": _str(p.get("why"))}
                       for p in (data.get("priorities") or [])[:5] if isinstance(p, dict) and p.get("action")],
        "missing_data": _strs(data.get("missing_data"), 10),
    }


def runs(db) -> List[Dict[str, Any]]:
    row = db.get(DBSetting, RUNS_KEY)
    return list(row.value) if row and isinstance(row.value, list) else []


def latest(db) -> Dict[str, Any]:
    """El último análisis y, para comparar, la acción que tenía cada empresa en el anterior."""
    rs = runs(db)
    if not rs:
        return {"run": None, "previous": None, "prev_actions": {}, "history": []}
    prev = rs[1] if len(rs) > 1 else None
    return {"run": rs[0], "previous": prev,
            "prev_actions": {p["ticker"]: p["action"] for p in (prev or {}).get("result", {}).get("positions", [])},
            "history": [{"created_at": r["created_at"], "headline": r["result"].get("headline")} for r in rs]}


def save_run(db, run: Dict[str, Any]) -> None:
    row = db.get(DBSetting, RUNS_KEY)
    value = ([run] + runs(db))[:MAX_RUNS]
    if row:
        row.value = value
    else:
        db.add(DBSetting(key=RUNS_KEY, value=value))
    db.commit()


def analyze(db, context: Dict[str, Any], role_keys: List[str]) -> Dict[str, Any]:
    """Una llamada a Gemini Pro (sin búsqueda); si falla, Flash. Guarda el resultado con las cifras que se le pasaron."""
    from google.genai import types
    from app.application.services import thesis_ai_service as ai
    from utils import llm_usage
    prompt = build_prompt(context)

    def call(model):
        client = ai._client()
        with llm_usage.track_usage("portfolio-architect"):
            response = client.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json"))
            return ai.parse_json_or_repair(client, response.text or "", model)

    pro = os.getenv("GEMINI_PRO_MODEL", "gemini-3.1-pro-preview")
    try:
        data, model = call(pro), pro
    except Exception as e:
        logger.warning("Arquitecto de cartera con %s falló (%s): se repite con %s", pro, str(e)[:160], ai.GEMINI_MODEL)
        data, model = call(ai.GEMINI_MODEL), ai.GEMINI_MODEL
    weights = {p["ticker"]: p.get("weight_pct") for p in context.get("positions") or []}
    result = normalize(data, role_keys, list(weights))
    for p in result["positions"]:   # el peso de hoy, el de la app (el que repite la IA puede no cuadrar)
        p["weight_now_pct"] = weights.get(p["ticker"]) or 0.0
    run = {"created_at": datetime.datetime.now().isoformat(timespec="seconds"), "model": model,
           "result": result,
           "stats": {"portfolio": context.get("portfolio"), "blocks": context.get("blocks"),
                     "high_corr_pairs_1y": context.get("high_corr_pairs_1y"), "held_without_role": context.get("held_without_role")}}
    save_run(db, run)
    return run
