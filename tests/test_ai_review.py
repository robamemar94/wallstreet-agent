"""Control de los informes rehechos con Claude (pestaña «Rehacer IA» de la Base de datos y `claude_reports.py cola`)."""
from app.application.services import ai_review_service as ar

CLAUDE = {"models": ["claude (Claude Code)"]}
GEMINI = {"models": ["gemini-2.5-flash"]}


def test_source_por_informe():
    data = {"audit_score": "8.0/10", "audit_usage": CLAUDE, "verdict_score": "7.0/10", "verdict_usage": GEMINI,
            "franchise_score": "6.0/10"}   # sin uso guardado: de la app (Gemini)
    assert ar.source(data, "audit") == "claude"
    assert ar.source(data, "verdict") == "gemini"
    assert ar.source(data, "franchise") == "gemini"
    assert ar.source(data, "mgmt_alloc") is None


def test_state_completo_solo_con_los_diez():
    data = {**{f"{k}_score": "1" for k in ar.REPORTS}, **{f"{k}_usage": CLAUDE for k in ar.REPORTS},
            "rules_pilar2_parts": {"runway": {"clase": "larga"}}}
    assert ar.state(data)["complete"] and ar.state(data)["done"] == 10
    data["rules_pilar3_usage"] = GEMINI
    st = ar.state(data, last_date="2026-07-04 10:00:00")
    assert not st["complete"] and st["missing"] == ["rules_pilar3"]
    assert st["study"] == "CCCCC" and st["rules"] == "CCGCC" and st["date"] == "2026-07-04"


def test_orden_de_la_cola():
    rows = [("2", "2026-06-01", 0), ("cartera", "2026-07-04", 0), ("1", "2026-06-25", 0), ("cartera", "2026-06-26", 0),
            ("cartera", None, 0), ("cartera", "2026-11-09", 5)]
    keys = sorted(rows, key=lambda r: ar.order_key(r[0], {"date": r[1], "done": r[2]}))
    assert keys == [("cartera", "2026-11-09", 5),   # empezada con Claude: primero, para terminarla
                    ("cartera", None, 0), ("cartera", "2026-06-26", 0), ("cartera", "2026-07-04", 0),
                    ("1", "2026-06-25", 0), ("2", "2026-06-01", 0)]


def test_claude_report_before_prompt_update_is_old():
    """Un informe de Claude hecho antes de que cambiara su prompt cuenta como «por rehacer» (V); al rehacerlo, al día."""
    from app.application.services import ai_review_service as ar
    claude = {"usage": {"models": ["claude (Claude Code)"]}}
    data = {f"{k}_score": "8/10" for k in ar.REPORTS} | {f"{k}_usage": claude["usage"] for k in ar.REPORTS}
    old = ar.state(data, made_on={"mgmt_alloc": "2026-11-11 10:36:32", "verdict": "2026-11-16 23:00:00"})
    assert old["study"] == "CCVCC" and old["old"] == 1 and "mgmt_alloc" in old["missing"] and not old["complete"]
    assert ar.state(data)["complete"]                       # sin fecha, se da por al día
    assert ar.source({"audit_score": "7/10", "audit_usage": claude["usage"]}, "audit", "2020-01-01") == "claude"


def test_pilar2_sin_pista_sigue_en_la_cola_sin_quitar_el_al_dia():
    """Un Pilar 2 de Claude sin `rules_pilar2_parts.runway` sale con «P» y en la cola, pero cuenta como al día (criba, Plano)."""
    data = {f"{k}_score": "1" for k in ar.REPORTS} | {f"{k}_usage": CLAUDE for k in ar.REPORTS}
    st = ar.state(data)
    assert st["runway_missing"] and st["complete"] and st["rules"] == "CPCCC"
    assert ar.source(data, "rules_pilar2") == "claude"
    data["rules_pilar2_parts"] = {"past": {"text": "a"}, "runway": {"text": "b", "clase": "larga"}}
    st = ar.state(data)
    assert not st["runway_missing"] and st["rules"] == "CCCCC"
    data["rules_pilar2_usage"] = GEMINI   # de Gemini: se rehace entero, no es solo la pista
    data.pop("rules_pilar2_parts")
    assert not ar.state(data)["runway_missing"]
