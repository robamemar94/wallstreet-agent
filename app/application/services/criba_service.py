"""Criba de calidad: ¿pasa esta empresa tus normas? Sin IA ni descargas: solo las notas ya guardadas.

Complementa a `minimums_service` (lo intolerable en las cuentas); aquí se mira el conjunto de notas de los informes.
Umbrales en `config/criba.yaml`. Tres resultados:
- `pasa`: no sale nada en la ficha;
- `construccion`: foso aún flojo, pero crece mucho y se ensancha (sale en ámbar);
- `revisar`: pasa, pero sin destacar: Veredicto y Normas por debajo de 7,5 a la vez (sale en gris);
- `no_pasa`: una línea roja, o una combinación de notas flojas que juntas descartan (sale en rojo).
Crecer poco es línea roja aunque el foso sea enorme: el precio se espera, el crecimiento no.
Solo juzga las empresas analizadas con Claude (los 9 informes que lee: veredicto, franquicia, dirección, auditoría y los
5 pilares); si alguno es de Gemini o falta, no dice nada (`state` None). El abogado del diablo de Gemini se ignora.
El veredicto con contexto sigue siendo el del informe; esto es la lista de control, igual para todas.
"""
import os
from typing import Any, Dict, List, Optional

import yaml

from app.application.services import ai_review_service
from app.application.services.quality_notes_service import _num
from utils.number_format import es

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "..", "config", "criba.yaml")
_cfg_cache: Dict[str, Any] = {}


def config() -> Dict[str, Any]:
    """Los umbrales del YAML; se vuelven a leer si el archivo cambia (el servidor en desarrollo no vigila los .yaml)."""
    mtime = os.path.getmtime(CONFIG_PATH)
    if _cfg_cache.get("mtime") != mtime:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            _cfg_cache.update(mtime=mtime, data=yaml.safe_load(f))
    return _cfg_cache["data"]


def _below(value: Optional[float], limit: float) -> bool:
    return value is not None and value < limit


REQUIRED = ["verdict", "franchise", "mgmt_alloc", "audit", *[f"rules_pilar{i}" for i in range(1, 6)]]


def _by_claude(data: Dict[str, Any], key: str) -> bool:
    return ai_review_service.source(data, key) == "claude"


def _scores(data: Dict[str, Any]) -> Dict[str, Optional[float]]:
    # el abogado del diablo es opcional; el de Gemini no cuenta (las notas viejas no se juzgan)
    destroyer = _num(data.get("thesis_destroyer_score")) if data.get("thesis_destroyer") and _by_claude(data, "thesis_destroyer") else None
    s = {"veredicto": _num(data.get("verdict_score")), "franquicia": _num(data.get("franchise_score")),
         "direccion": _num(data.get("mgmt_alloc_score")), "auditoria": _num(data.get("audit_score")),
         "abogado": destroyer}
    pillars = [_num(data.get(f"rules_pilar{i}_score")) for i in range(1, 6)]
    for i, p in enumerate(pillars, 1):
        s[f"pilar{i}"] = p
    s["normas"] = round(sum(pillars), 1) if all(p is not None for p in pillars) else None
    return s


def _runway(data: Dict[str, Any]) -> str:
    parts = data.get("rules_pilar2_parts")
    run = parts.get("runway") if isinstance(parts, dict) else None
    return (run.get("clase") or "").lower() if isinstance(run, dict) else ""


def _weak(s: Dict[str, Optional[float]], topic: str) -> Optional[str]:
    """El porqué de que un tema esté flojo (con su cifra), o None."""
    names = {"franquicia": "Franquicia", "pilar1": "Pilar 1", "pilar3": "Pilar 3", "direccion": "Dirección",
             "pilar5": "Pilar 5", "pilar4": "Pilar 4", "auditoria": "Auditoría", "abogado": "Abogado del diablo"}
    for key, limit in config()["flojo"][topic].items():
        if _below(s.get(key), limit):
            scale = 2 if key.startswith("pilar") else 10
            return f"{names[key]} {es(s[key], 1)}/{scale}"
    return None


def check(data: Dict[str, Any], moat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{state: pasa | construccion | no_pasa | None (sin notas para juzgar), reasons: [texto], building: texto|None}.
    `moat` es el resumen del foso de la ficha (`moat_summary`: kind y trend)."""
    data, cfg = data or {}, config()
    if not all(_by_claude(data, k) for k in REQUIRED):   # solo las analizadas con Claude y los prompts nuevos
        return {"state": None, "reasons": [], "building": None}
    s = _scores(data)
    if s["veredicto"] is None:
        return {"state": None, "reasons": [], "building": None}
    trend = (moat or {}).get("trend")
    hard: List[str] = []      # líneas rojas y combinaciones que no se perdonan
    foso: List[str] = []      # combinaciones de foso: las perdona el foso en construcción

    red = cfg["rojas"]
    if _below(s["veredicto"], red["veredicto_min"]):
        hard.append(f"Veredicto {es(s['veredicto'], 1)}/10")
    if _below(s["normas"], red["normas_min"]):
        hard.append(f"Normas {es(s['normas'], 1)}/10")
    if _below(s["pilar2"], red["crecimiento_min"]):
        hard.append(f"crece poco (Pilar 2 {es(s['pilar2'], 1)}/2)")

    # un foso que se erosiona cuenta como flojo en las combinaciones, pero no descarta solo: el informe puede decir
    # «ligeramente» y una palabra no es un descarte (Evolution)
    foso_flojo = _weak(s, "foso") or ("foso erosionándose" if trend == "erosionándose" else None)
    riesgo = _weak(s, "riesgo")
    roic = _weak(s, "roic")
    if roic and (s.get("pilar5") or 0) >= cfg["roic_compensado_por_pilar5"]:
        roic = None   # ROIC bajo por compras que sí rinden (compradoras en serie)
    if foso_flojo and riesgo:
        foso.append(f"foso flojo ({foso_flojo}) y riesgo alto ({riesgo})")
    if foso_flojo and roic:
        foso.append(f"foso flojo ({foso_flojo}) y ROIC bajo ({roic})")

    direccion, deuda, cuentas = _weak(s, "direccion"), _weak(s, "deuda"), _weak(s, "cuentas")
    if direccion and deuda:
        hard.append(f"dirección floja ({direccion}) con deuda ({deuda})")
    if cuentas and direccion:
        hard.append(f"cuentas dudosas ({cuentas}) y dirección floja ({direccion})")

    build = cfg["construccion"]
    building = (foso and not hard and (s["pilar2"] or 0) >= build["crecimiento_min"] and trend == build["tendencia"]
                and _runway(data) != build["pista_excluida"])
    if hard or (foso and not building):
        return {"state": "no_pasa", "reasons": hard + foso, "building": None}
    if foso:
        return {"state": "construccion", "reasons": [], "building": "; ".join(foso)}
    plain = cfg["justito"]
    if _below(s["veredicto"], plain["veredicto"]) and _below(s["normas"], plain["normas"]):
        return {"state": "revisar", "building": None,
                "reasons": [f"sin destacar: Veredicto {es(s['veredicto'], 1)} y Normas {es(s['normas'], 1)}"]}
    return {"state": "pasa", "reasons": [], "building": None}
