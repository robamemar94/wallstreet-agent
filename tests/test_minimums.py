"""Mínimos que exigimos (minimums_service): sin IA, con las cuentas guardadas y las notas de los informes."""
from app.application.services import minimums_service as ms

YEARS = [str(y) for y in range(2015, 2026)] + ["LTM"]


def _struct(growth=0.12, roic=0.20, nd_ebitda=1.0, shares_growth=0.0):
    """Cuentas sintéticas de 11 ejercicios + LTM: FCF y BPA crecen `growth`, el ROIC (NOPAT / capital) es `roic` y la
    deuda neta es `nd_ebitda` veces el EBITDA."""
    n = len(YEARS)
    k = [min(i, n - 2) for i in range(n)]                    # el LTM repite el último ejercicio
    ebit = [100.0 * (1 + growth) ** i for i in k]
    shares = [1000.0 * (1 + shares_growth) ** i for i in k]
    nopat = [e * 0.75 for e in ebit]
    ebitda = [e * 1.2 for e in ebit]
    capital = [p / roic for p in nopat]
    net_debt = [d * nd_ebitda for d in ebitda]
    cash = [10.0] * n
    debt = [nd + c for nd, c in zip(net_debt, cash)]
    equity = [c - nd for c, nd in zip(capital, net_debt)]
    return {"years": YEARS,
            "income_statement": {"Operating Profit": ebit, "EBITDA": ebitda, "Effective Tax Rate": [0.25] * n,
                                 "Diluted EPS": [e * 0.7 / s for e, s in zip(ebit, shares)],
                                 "Diluted Weighted Average Shares Outstanding": shares},
            "balance_sheet": {"Total Shareholders' Equity": equity, "Total Debt": debt,
                              "Total Cash and Cash Equivalents": cash},
            "cash_flow": {"Free Cash Flow": [e * 0.8 for e in ebit]}}


def _data(**kw):
    notes = {k: kw.pop(k) for k in list(kw) if k.endswith(("_score", "_rejection")) or k in ("industry", "sector")}
    return {"full_audit_structure": _struct(**kw), **notes}


def _fails(data):
    return [f["key"] for f in ms.check(data)["fails"]]


def test_good_company_passes():
    r = ms.check(_data(franchise_score="8/10", rules_pilar1_score="1.8/2.0"))
    assert r["fails"] == [] and r["missing"] == []


def test_low_growth_fails_but_dilution_is_already_in_per_share():
    assert _fails(_data(growth=0.03, franchise_score="8/10")) == ["growth"]
    # diluye un 3 % al año pero crece un 25 %: por acción, ~21 %; cumple
    assert "growth" not in _fails(_data(growth=0.25, shares_growth=0.03, franchise_score="8/10"))


def test_moat_thresholds():
    assert "moat" in _fails(_data(franchise_score="5/10"))
    assert "moat" not in _fails(_data(franchise_score="6/10"))               # el 6 es el tope por poca pista
    assert "moat" in _fails(_data(franchise_score="6/10", rules_pilar1_score="0.8/2.0"))
    assert "moat" not in _fails(_data(franchise_score="8/10", rules_pilar1_score="0.0/2.0"))   # pilar viejo frente a 8
    assert "foso" in ms.check(_data())["missing"]


def test_returns_with_per_share_proof():
    assert "returns" in _fails(_data(roic=0.07, growth=0.08, franchise_score="8/10"))
    # ROIC bajo por lo pagado en compras, pero el FCF por acción crece un 15 %: cumple
    assert "returns" not in _fails(_data(roic=0.07, growth=0.15, franchise_score="8/10"))


def test_debt_and_financials():
    assert "debt" in _fails(_data(nd_ebitda=4.0, franchise_score="8/10"))
    assert "debt" not in _fails(_data(nd_ebitda=2.5, franchise_score="8/10"))
    bank = _data(nd_ebitda=8.0, roic=0.05, franchise_score="8/10", industry="Banks - Regional")
    assert not {"debt", "returns"} & set(_fails(bank))
    assert ms.is_financial({}, "CME") and ms.is_financial({}, "DE") and ms.is_financial({"industry": "Insurance - Life"})
    assert not ms.is_financial({"industry": "Financial Data & Stock Exchanges"}, "MSCI")
    assert not ms.is_financial({"industry": "Insurance Brokers"})


def test_debt_uses_last_year_with_ebitda():
    data = _data(nd_ebitda=5.0, franchise_score="8/10")
    data["full_audit_structure"]["income_statement"]["EBITDA"][-2] = None    # último ejercicio sin EBITDA
    assert "debt" in _fails(data)


def test_growth_robust_to_gaps_jumps_and_collapse():
    # acciones del primer año vacías: se empieza en el siguiente
    data = _data(growth=0.02, franchise_score="8/10")
    data["full_audit_structure"]["income_statement"]["Diluted Weighted Average Shares Outstanding"][0] = None
    data["full_audit_structure"]["income_statement"]["Diluted EPS"][0] = None
    assert "growth" in _fails(data)
    # split sin ajustar en el segundo año: solo cuentan los posteriores
    data = _data(growth=0.02, franchise_score="8/10")
    inc = data["full_audit_structure"]["income_statement"]
    inc["Diluted Weighted Average Shares Outstanding"][0] /= 3
    inc["Diluted EPS"][0] *= 3
    assert "growth" in _fails(data)
    # beneficio y FCF que pasan a negativo: incumple, no «sin datos»
    data = _data(franchise_score="8/10")
    struct = data["full_audit_structure"]
    for row in (struct["income_statement"]["Diluted EPS"], struct["cash_flow"]["Free Cash Flow"]):
        row[-4:] = [-abs(v) for v in row[-4:]]
    r = ms.check(data)
    assert "growth" in [f["key"] for f in r["fails"]] and "negativo" in r["fails"][0]["detail"]


def test_verdict_rejection_fails_others_only_review():
    r = ms.check(_data(franchise_score="8/10", verdict_rejection="Fraude", rules_pilar2_rejection="Sin pista"))
    assert [f["key"] for f in r["fails"]] == ["verdict"] and r["review"] == ["Pilar 2: Sin pista"]


def test_notices_one_per_held_company(monkeypatch):
    from types import SimpleNamespace
    from app.application.services import notification_service

    class Query:
        def filter(self, *_):
            return self

        def all(self):
            return [SimpleNamespace(ticker="BAD", data=_data(growth=0.02, nd_ebitda=5.0, franchise_score="8/10")),
                    SimpleNamespace(ticker="GOOD", data=_data(franchise_score="8/10"))]

    monkeypatch.setattr(notification_service, "held_tickers", lambda db: {"BAD", "GOOD"})
    out = ms.notices(SimpleNamespace(query=lambda *_: Query()))
    assert len(out) == 1 and out[0]["key"] == "minimos|att|min_fail|BAD|growth+debt"
    assert out[0]["text"] == "No cumple los mínimos: crecimiento, deuda"


def test_young_company_is_missing_not_failing():
    struct = _struct(growth=0.02)
    struct = {**struct, "years": struct["years"][-4:],
              **{s: {k: v[-4:] for k, v in struct[s].items()} for s in ("income_statement", "balance_sheet", "cash_flow")}}
    r = ms.check({"full_audit_structure": struct, "franchise_score": "8/10"})
    assert "crecimiento" in r["missing"] and "growth" not in [f["key"] for f in r["fails"]]


def test_no_data_is_missing_not_failing():
    r = ms.check({})
    assert r["fails"] == [] and set(r["missing"]) == {"crecimiento", "foso", "rentabilidad", "deuda"}


def test_growth_fail_explains_special_situation_but_still_fails():
    data = {**_data(growth=0.03, franchise_score="8/10"),
            "rules_pilar2_situation": {"tipo": "perimetro", "revisar": "2027-03", "texto": "Vendió X (35 %)"}}
    fail = next(f for f in ms.check(data)["fails"] if f["key"] == "growth")
    assert "situación especial: cambio de perímetro" in fail["detail"]
    assert "situación especial" not in next(f for f in ms.check(_data(growth=0.03))["fails"] if f["key"] == "growth")["detail"]


def test_low_devils_advocate_is_review_only():
    low = {**_data(franchise_score="8/10"), "thesis_destroyer": "informe", "thesis_destroyer_score": "5.0/10"}
    r = ms.check(low)
    assert r["fails"] == [] and r["review"] == ["Abogado del diablo: 5,0/10, alta vulnerabilidad"]
    ok = {**_data(franchise_score="8/10"), "thesis_destroyer": "informe", "thesis_destroyer_score": "6.0/10"}
    assert ms.check(ok)["review"] == []


def test_low_devils_advocate_notice_for_held(monkeypatch):
    from types import SimpleNamespace
    from app.application.services import notification_service

    low = {**_data(franchise_score="8/10"), "thesis_destroyer": "informe", "thesis_destroyer_score": "4.5/10"}

    class Query:
        def filter(self, *_):
            return self

        def all(self):
            return [SimpleNamespace(ticker="WEAK", data=low)]

    monkeypatch.setattr(notification_service, "held_tickers", lambda db: {"WEAK"})
    out = ms.notices(SimpleNamespace(query=lambda *_: Query()))
    assert [(o["key"], o["kind"]) for o in out] == [("minimos|att|destroyer_low|WEAK", "destroyer_low")]
    assert out[0]["text"] == "Abogado del diablo 4,5/10: alta vulnerabilidad"
