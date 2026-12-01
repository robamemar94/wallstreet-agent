"""Pilar 2 en la ficha: las dos partes (trayectoria y pista) en sub-pestañas, con la respuesta en una línea arriba.

Las partes se guardan aparte (`assets.data['rules_pilar2_parts']`) además del texto junto (`rules_pilar2`, el que leen
los demás agentes). El HTML lo genera el servidor: lo usan la ficha al cargar y la tarea al terminar (`result_html`),
así se ve igual sin recargar. Los informes antiguos, sin partes, se ven como siempre.
"""
import html
import re
from typing import Any, Dict, Optional

import markdown

from utils.number_format import es

RUNWAY_CLASSES = ("larga", "media", "corta")


def _num(score) -> Optional[float]:
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)", str(score or ""))
    return float(m.group(1).replace(",", ".")) if m else None


def runway_facts(raw: str) -> Dict[str, str]:
    """Clase de pista y crecimiento sostenible por acción: de <pista>/<crecimiento> del resumen o, si no están
    (informes de antes), de las líneas «**Pista:**» y «**Crecimiento sostenible por acción a 5 años:**»."""
    raw = raw or ""
    cls = re.search(r"<pista>\s*(\w+)", raw, re.IGNORECASE) or \
        re.search(r"\*\*Pista:\*\*\s*\[?\s*(Larga|Media|Corta)", raw, re.IGNORECASE)
    growth = re.search(r"<crecimiento>(.*?)</crecimiento>", raw, re.IGNORECASE | re.DOTALL) or \
        re.search(r"\*\*Crecimiento sostenible por acción a 5 años:\*\*\s*([^\n]+)", raw, re.IGNORECASE)
    clase = cls.group(1).lower() if cls else ""
    growth = re.sub(r"\s+", " ", growth.group(1)).strip().strip("[]") if growth else ""
    growth = re.sub(r"\s*(?:al|/)\s*año\.?$", "", growth)[:40]   # la línea ya dice «por acción a 5 años»
    return {"clase": clase if clase in RUNWAY_CLASSES else "",
            "crecimiento": growth}


def build_parts(text_past: str, score_past, text_runway: str, cap, raw_runway: str) -> Dict[str, Any]:
    past, top = _num(score_past), _num(cap)
    return {"past": {"text": text_past.strip(), "score": past},
            "runway": {"text": text_runway.strip(), "cap": top, **runway_facts(raw_runway)},
            "capped": past is not None and top is not None and top < past}


def summary_line(parts: Dict[str, Any]) -> str:
    """«Nota 1,5 = trayectoria 1,8 con tope 1,5 por pista media · 7-10 % por acción a 5 años»."""
    past, run = parts.get("past") or {}, parts.get("runway") or {}
    p, cap = past.get("score"), run.get("cap")
    clase = f"pista {run['clase']}" if run.get("clase") else "pista"
    if p is None:
        head = "Sin nota de la trayectoria"
    elif parts.get("capped"):
        head = f"Nota {es(cap, 1)} = trayectoria {es(p, 1)} con tope {es(cap, 1)} por {clase}"
    else:
        head = f"Nota {es(p, 1)} = trayectoria {es(p, 1)} · {clase}, sin tope"
    if run.get("crecimiento"):
        head += f" · {run['crecimiento']} por acción a 5 años"
    return head


def render_html(parts: Optional[Dict[str, Any]]) -> str:
    if not isinstance(parts, dict) or not (parts.get("past") or {}).get("text"):
        return ""
    past, run = parts["past"], parts.get("runway") or {}

    def md(text):
        return markdown.markdown(text or "", extensions=["tables", "fenced_code"])

    p_label = f"Trayectoria · {es(past['score'], 1)}" if past.get("score") is not None else "Trayectoria"
    r_label = f"Pista · {run['clase']}" if run.get("clase") else "Pista"
    return (
        f'<p class="fw-semibold mb-2" style="font-size:.82rem">{html.escape(summary_line(parts))}</p>'
        '<ul class="nav nav-underline af-subtabs mb-2" role="tablist">'
        '<li class="nav-item" role="presentation"><button class="nav-link active py-1" data-bs-toggle="pill" '
        f'data-bs-target="#p2-trayectoria" type="button" role="tab">{html.escape(p_label)}</button></li>'
        '<li class="nav-item" role="presentation"><button class="nav-link py-1" data-bs-toggle="pill" '
        f'data-bs-target="#p2-pista" type="button" role="tab">{html.escape(r_label)}</button></li></ul>'
        '<div class="tab-content">'
        f'<div class="tab-pane fade show active" id="p2-trayectoria" role="tabpanel">{md(past["text"])}</div>'
        f'<div class="tab-pane fade" id="p2-pista" role="tabpanel">{md(run.get("text"))}</div>'
        '</div>')
