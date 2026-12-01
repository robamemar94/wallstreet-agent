"""Notas de calidad de una empresa (0-10) para las tablas: Foso, Auditoría, Dirección, Normas, Veredicto y su media.

Solo claves actuales (`franchise_score`, `audit_score`, `mgmt_alloc_score`); las antiguas (`moat/fin/cap_score`) no se usan.
Sin nota, `None` (la tabla enseña «-»). La media es la de Normas y Veredicto; el Veredicto de la media se recalcula con
los pesos actuales (40/30/30) si están las tres notas (`verdict_ponderado`); la columna «Veredicto» enseña el guardado."""
from typing import Any, Dict, Optional

KEYS = ("moat", "fin", "cap", "rules", "verdict")
LABELS = {"moat": "Foso", "fin": "Auditoría", "cap": "Dirección", "rules": "Normas", "verdict": "Veredicto"}


def _num(v: Any) -> Optional[float]:
    """'8/10' → 8.0; '-', 'N/A' o ilegible → None."""
    try:
        return float(str(v).split("/")[0].strip().replace(",", "."))
    except ValueError:
        return None


def _rules(d: Dict[str, Any]) -> Optional[float]:
    n = _num(d.get("rules_score"))
    if n is not None:
        return n
    pilares = [_num(d.get(f"rules_pilar{i}_score")) for i in range(1, 6)]
    return sum(pilares) if all(p is not None for p in pilares) else None   # una suma parcial no es una nota


def notes(d: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """{moat, fin, cap, rules, verdict, media}: cada una 0-10 o None."""
    out = {"moat": _num(d.get("franchise_score")), "fin": _num(d.get("audit_score")),
           "cap": _num(d.get("mgmt_alloc_score")), "rules": _rules(d), "verdict": _num(d.get("verdict_score"))}
    out["verdict_pond"] = verdict_ponderado(out)
    base = [v for v in (out["rules"], out["verdict_pond"]) if v is not None]
    out["media"] = sum(base) / len(base) if base else None
    return out


# Pesos del Veredicto (los mismos que usa el Director de Inversiones en config/agents.yaml y tasks.yaml)
PESOS_VEREDICTO = {"moat": 0.40, "cap": 0.30, "fin": 0.30}


def verdict_ponderado(out: Dict[str, Optional[float]]) -> Optional[float]:
    """Veredicto con los pesos actuales a partir de Foso, Dirección y Auditoría: así la media no depende de los pesos con
    que se generó el informe. Sin las tres notas, el Veredicto guardado."""
    if all(out.get(k) is not None for k in PESOS_VEREDICTO):
        return sum(out[k] * w for k, w in PESOS_VEREDICTO.items())
    return out.get("verdict")
