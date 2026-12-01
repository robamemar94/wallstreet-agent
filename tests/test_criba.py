"""Criba de calidad (criba_service): combinaciones de notas ya guardadas, sin IA."""
from app.application.services import criba_service as cs


def _data(verdict=8.0, franchise=8.5, mgmt=8.0, audit=8.5, abogado=7.5, p=(1.8, 1.8, 1.8, 1.8, 1.8), **extra):
    d = {"verdict_score": f"{verdict}/10", "franchise_score": f"{franchise}/10", "mgmt_alloc_score": f"{mgmt}/10",
         "audit_score": f"{audit}/10", "thesis_destroyer": "x", "thesis_destroyer_score": f"{abogado}/10"}
    for i, v in enumerate(p, 1):
        d[f"rules_pilar{i}_score"] = f"{v}/2.0"
    for k in cs.REQUIRED + ["thesis_destroyer"]:      # hechos con Claude, como los que se juzgan
        d[f"{k}_usage"] = {"models": ["claude (Claude Code)"]}
    d.update(extra)
    return d


def _state(data, trend=None):
    return cs.check(data, {"kind": "ancho", "trend": trend})["state"]


def test_good_company_passes():
    assert _state(_data(), "ensanchándose") == "pasa"


def test_no_scores_is_not_judged():
    assert _state({}) is None


def test_low_growth_fails_even_with_a_huge_moat():
    r = cs.check(_data(franchise=9.5, p=(2.0, 1.2, 2.0, 2.0, 2.0)), {"trend": "estable"})
    assert r["state"] == "no_pasa" and any("crece poco" in x for x in r["reasons"])


def test_low_verdict_or_norms_fail():
    assert _state(_data(verdict=6.2)) == "no_pasa"
    assert _state(_data(p=(1.0, 1.5, 1.0, 1.0, 1.0))) == "no_pasa"      # normas 5,5


def test_eroding_moat_counts_as_weak_but_does_not_fail_alone():
    assert _state(_data(), "erosionándose") == "pasa"
    assert _state(_data(abogado=6.0), "erosionándose") == "no_pasa"          # erosión + riesgo alto
    assert _state(_data(p=(1.8, 1.8, 1.0, 1.8, 1.2)), "erosionándose") == "no_pasa"   # erosión + ROIC bajo


def test_weak_moat_plus_high_risk_fails_but_each_alone_does_not():
    assert _state(_data(franchise=6.0), "estable") == "pasa"
    assert _state(_data(abogado=6.0), "estable") == "pasa"
    assert _state(_data(franchise=6.0, abogado=6.0), "estable") == "no_pasa"


def test_weak_moat_plus_low_roic_fails_unless_capital_allocation_is_good():
    assert _state(_data(franchise=6.5, p=(1.8, 1.8, 1.0, 1.8, 1.2)), "estable") == "no_pasa"
    assert _state(_data(franchise=6.5, p=(1.8, 1.8, 1.0, 1.8, 1.6)), "estable") == "pasa"


def test_weak_management_with_debt_or_dubious_accounts_fails():
    assert _state(_data(mgmt=6.0, p=(1.8, 1.8, 1.8, 0.8, 1.8)), "estable") == "no_pasa"
    assert _state(_data(mgmt=6.0, audit=7.0), "estable") == "no_pasa"
    assert _state(_data(mgmt=6.0), "estable") == "pasa"


def test_moat_under_construction_when_it_grows_fast_and_widens():
    d = _data(franchise=6.5, abogado=5.5, verdict=6.8, p=(1.0, 1.8, 1.0, 1.5, 1.2), mgmt=6.0)
    # UBER: normas 6,5, crece fuerte, foso ensanchándose → en construcción, no descarte
    r = cs.check(d, {"trend": "ensanchándose"})
    assert r["state"] == "construccion" and "riesgo alto" in r["building"]
    assert _state(d, "estable") == "no_pasa"                      # sin tendencia al alza, se juzga como las demás
    d["rules_pilar2_parts"] = {"runway": {"clase": "corta"}}
    assert _state(d, "ensanchándose") == "no_pasa"                # pista corta: no vale


def test_construction_never_excuses_red_lines():
    d = _data(franchise=6.5, abogado=5.5, p=(1.0, 1.8, 1.0, 1.5, 1.2), verdict=6.2)
    assert _state(d, "ensanchándose") == "no_pasa"


# Banco de casos reales (notas congeladas del 20/11/2026). Cuando el usuario da un ejemplo de algo que quiere descartar,
# avisar o dejar pasar, se añade una fila: (empresa, (veredicto, franquicia, dirección, auditoría, abogado, [P1..P5],
# tendencia del foso, pista), resultado esperado) y, si hace falta, se ajusta config/criba.yaml sin romper las demás.
CASOS = [
    ("LIFCO-B.ST", ('7.7', '7.0', '7.9', '8.5', '7.5', ['1.7', '1.7', '1.4', '1.5', '1.7'], 'estable', None), "pasa"),
    ("IDXX", ('8.5', '8.5', '8.4', '8.7', '7.8', ['1.8', '2.0', '2.0', '2.0', '1.8'], 'ensanchándose', 'larga'), "pasa"),
    ("HEI", ('8.0', '8.0', '7.8', '8.3', '7.5', ['1.7', '2.0', '1.5', '1.5', '1.5'], 'ensanchándose', 'larga'), "pasa"),
    ("ASSA-B.ST", ('7.4', '7.5', '6.5', '8.0', '7.0', ['1.7', '1.6', '1.2', '1.2', '1.2'], 'estable', None), "revisar"),
    ("SYK", ('7.0', '7.5', '6.0', '7.5', '7.0', ['1.6', '1.7', '1.2', '1.4', '1.2'], 'estable', None), "revisar"),
    ("HUBB", ('7.0', '6.5', '7.0', '7.5', '6.5', ['1.4', '1.5', '1.6', '1.2', '1.7'], 'estable', None), "revisar"),
    # irregulares, no del montón: foso justo pero crecimiento y dirección fuertes (MELI); Normas justo en 7,5 (AME)
    ("MELI", ('7.4', '7.0', '8.3', '7.0', '6.5', ['1.3', '1.8', '1.7', '1.3', '1.8'], 'estable', None), "pasa"),
    ("AME", ('7.3', '7.0', '7.0', '8.0', '7.5', ['1.6', '1.6', '1.3', '1.5', '1.5'], 'estable', None), "pasa"),
    ("MAD.AX", ('6.9', '5.5', '8.0', '7.8', '6.0', ['1.2', '1.8', '2.0', '2.0', '1.7'], 'estable', None), "no_pasa"),
    ("UBER", ('6.8', '6.5', '6.0', '8.0', '5.5', ['1.0', '1.8', '1.0', '1.5', '1.2'], 'ensanchándose', None), "construccion"),
    ("WCN", ('6.7', '7.5', '5.2', '7.0', '7.5', ['1.7', '1.4', '0.3', '1.0', '1.4'], 'estable', 'larga'), "no_pasa"),
    ("EVO.ST", ('7.7', '7.0', '8.3', '8.0', '6.5', ['1.5', '1.6', '2.0', '2.0', '1.8'], 'erosionándose', None), "pasa"),
    ("ALLE", ('7.8', '8.0', '7.5', '8.0', '7.5', ['1.7', '1.2', '1.9', '1.6', '1.8'], 'estable', None), "no_pasa"),
    ("NORBT.OL", ('6.7', '6.0', '7.4', '7.0', '6.0', ['1.2', '1.8', '1.5', '1.7', '1.5'], 'estable', None), "no_pasa"),
    ("MSFT", ('8.1', '8.5', '7.8', '8.0', '7.5', ['1.8', '1.7', '2.0', '2.0', '1.7'], 'estable', None), "pasa"),
]


def _case(row):
    verdict, franchise, mgmt, audit, abogado, p, trend, runway = row
    d = _data(verdict=verdict, franchise=franchise, mgmt=mgmt, audit=audit, abogado=abogado or "7.5", p=p)
    if not abogado:
        d.pop("thesis_destroyer")
    if runway:
        d["rules_pilar2_parts"] = {"runway": {"clase": runway}}
    return d, {"trend": trend}


def test_real_cases():
    wrong = {t: (cs.check(*_case(row))["state"], want) for t, row, want in CASOS if cs.check(*_case(row))["state"] != want}
    assert not wrong, f"resultado distinto del esperado (obtenido, esperado): {wrong}"


def test_report_rejection_text_alone_does_not_fail():
    # como en los mínimos: el motivo de descarte de un informe es «a revisar»; manda la nota (ERF.PA tenía Pilar 2 = 2,0)
    d = _data(rules_pilar2_rejection="el FCF por acción crece un 9,5 % y no el 10 %")
    assert _state(d, "estable") == "pasa"


def test_incomplete_or_odd_data_does_not_break():
    assert _state(_data(rules_pilar2_parts="no es un dict"), None) == "pasa"
    assert cs.check(_data(rules_pilar2_parts={"runway": {"clase": None}}), None)["state"] == "pasa"
    d = _data(verdict="N/A")
    assert cs.check(d, None)["state"] is None                    # sin veredicto legible, no se juzga
    d = _data()
    d.pop("rules_pilar3_score")
    assert cs.check(d, None)["state"] is None                    # falta un pilar: no se juzga (antes daba «pasa» sin avisar)


def test_only_claude_reports_are_judged():
    d = _data(franchise=6.0, abogado=6.0)
    assert _state(d, "estable") == "no_pasa"
    d["verdict_usage"] = {"models": ["gemini-2.5-pro"]}       # un informe de Gemini: no se juzga la empresa
    assert cs.check(d, {"trend": "estable"}) == {"state": None, "reasons": [], "building": None}
    d = _data(franchise=6.0, abogado=6.0)
    d["rules_pilar3_usage"] = {}                              # sin autor guardado = de Gemini
    assert _state(d, "estable") is None


def test_gemini_devils_advocate_is_ignored():
    d = _data(franchise=6.0, abogado=6.0)
    d["thesis_destroyer_usage"] = {"models": ["gemini-2.5-pro"]}
    assert _state(d, "estable") == "pasa"                     # sin el abogado no hay riesgo con el que cruzar el foso


def test_plain_company_is_flagged_softly_only_when_both_summary_notes_are_low():
    plain = _data(verdict=7.0, p=(1.5, 1.5, 1.5, 1.5, 1.5))                 # Normas 7,5 justo: no
    assert _state(plain, "estable") == "pasa"
    r = cs.check(_data(verdict=7.0, p=(1.4, 1.5, 1.5, 1.5, 1.5)), {"trend": "estable"})   # Normas 7,4: sí
    assert r["state"] == "revisar" and "sin destacar" in r["reasons"][0]
    assert _state(_data(verdict=7.6, p=(1.4, 1.5, 1.5, 1.5, 1.5)), "estable") == "pasa"    # Veredicto bueno: no
