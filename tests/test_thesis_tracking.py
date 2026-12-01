import datetime

import pandas as pd
import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.infrastructure.db.database import Base
from app.infrastructure.repositories.sqlalchemy_thesis_repository import SqlAlchemyThesisRepository
from app.application.services.thesis_service import (
    classify, compute_auto_metrics, evaluate_thesis, implied_cagr, load_thesis_yaml,
)

HIGHER = {"kind": "numeric", "direction": "higher", "green_threshold": 25, "red_threshold": 10}
LOWER = {"kind": "numeric", "direction": "lower", "green_threshold": 30, "red_threshold": 40}


@pytest.mark.parametrize("value,expected", [(30, "green"), (25, "green"), (15, "amber"), (10, "amber"), (9.9, "red")])
def test_classify_higher_is_better(value, expected):
    assert classify(HIGHER, value) == expected


@pytest.mark.parametrize("value,expected", [(27.8, "green"), (35, "amber"), (40, "amber"), (41, "red")])
def test_classify_lower_is_better(value, expected):
    assert classify(LOWER, value) == expected


def test_classify_without_red_threshold_never_auto_red():
    kpi = {"kind": "numeric", "direction": "higher", "green_threshold": 90, "red_threshold": None}
    assert classify(kpi, 94) == "green"
    assert classify(kpi, 50) == "amber"


def test_classify_qualitative_is_manual():
    assert classify({"kind": "qualitative", "green_threshold": None}, 10) is None


def _obs(*statuses):
    return [{"period": f"P{i}", "date": f"2026-0{i + 1}-01", "value": None, "status": s} for i, s in enumerate(statuses)]


def _thesis(pillars):
    return {"pillars": [{"id": i, "name": f"p{i}", "weight": w, "kpis": kpis} for i, (w, kpis) in enumerate(pillars)]}


def test_health_score_weights_pillars_and_skips_missing_data():
    thesis = _thesis([
        (3, [{"id": 1, "name": "a", "observations": _obs("green")},
             {"id": 2, "name": "b", "observations": []}]),                  # 100, un KPI sin dato
        (1, [{"id": 3, "name": "c", "observations": _obs("red")}]),        # 0
        (0, [{"id": 4, "name": "ia", "observations": _obs("red")}]),       # peso 0: no puntúa
    ])
    ev = evaluate_thesis(thesis)
    assert ev["health_score"] == 75
    assert ev["coverage"] == 75
    assert ev["counts"] == {"green": 1, "amber": 0, "red": 2, "none": 1}


def test_kill_switch_needs_two_consecutive_reds():
    one_red = _thesis([(1, [{"id": 1, "name": "gm", "is_kill_switch": True, "observations": _obs("green", "red")}])])
    two_red = _thesis([(1, [{"id": 1, "name": "gm", "is_kill_switch": True, "observations": _obs("red", "red")}])])
    recovered = _thesis([(1, [{"id": 1, "name": "gm", "is_kill_switch": True, "observations": _obs("red", "green")}])])

    assert evaluate_thesis(one_red)["kill_switches"][0]["state"] == "watch"
    assert not evaluate_thesis(one_red)["review_recommended"]
    assert evaluate_thesis(two_red)["review_recommended"]
    assert evaluate_thesis(recovered)["kill_switches"][0]["state"] == "ok"


def test_trend_compares_last_two_periods():
    ev = evaluate_thesis(_thesis([(1, [{"id": 1, "name": "x", "observations": _obs("green", "amber")}])]))
    assert ev["pillars"][0]["kpis"][0]["eval"]["trend"] == "down"


def test_implied_cagr():
    cagr = implied_cagr(100, 200, 2036, today=datetime.datetime(2026, 1, 1))
    assert cagr == pytest.approx(2 ** 0.1 - 1, rel=1e-3)
    assert implied_cagr(None, 200, 2036) is None


def test_compute_auto_metrics_matches_nvda_q2_fy27():
    cols = pd.to_datetime(["2026-07-31", "2026-04-30", "2026-01-31", "2025-10-31", "2025-07-31"])
    income = pd.DataFrame({c: v for c, v in zip(cols, [
        [96221e6, 72142e6, 63734e6, 24285e6], [81615e6, 61157e6, 53536e6, 24391e6], [68127e6, 51093e6, 44299e6, 24432e6],
        [57006e6, 41849e6, 36010e6, 24483e6], [46743e6, 33853e6, 28440e6, 24532e6]])},
        index=["Total Revenue", "Gross Profit", "Operating Income", "Diluted Average Shares"])
    cashflow = pd.DataFrame({c: v for c, v in zip(cols, [
        [21400e6, -2677e6, 24077e6], [48587e6, -1757e6, 50344e6], [34904e6, -1284e6, 36188e6],
        [22115e6, -1636e6, 23751e6], [13470e6, -1895e6, 15365e6]])},
        index=["Free Cash Flow", "Capital Expenditure", "Operating Cash Flow"])
    out = compute_auto_metrics(income, cashflow)
    m = out["metrics"]
    assert out["period_end"] == "2026-07-31"
    assert m["revenue_yoy"] == pytest.approx(105.85, abs=0.01)
    assert m["gross_margin"] == pytest.approx(74.98, abs=0.01)
    assert m["operating_margin"] == pytest.approx(66.24, abs=0.01)
    assert m["diluted_shares_yoy"] == pytest.approx(-1.01, abs=0.01)


@pytest.fixture
def repo():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    yield SqlAlchemyThesisRepository(db)
    db.close()


@pytest.mark.parametrize("path", ["config/theses/nvda.yaml", "config/theses/dsgx.yaml"])
def test_yaml_theses_import_and_reimport_is_idempotent(repo, path):
    spec = load_thesis_yaml(path)
    first = repo.import_spec(spec)
    kpi = first["pillars"][0]["kpis"][0]
    repo.upsert_observation(kpi["id"], "Q3 FY27", "2026-10-31", None, "amber", "registrado desde la web", "manual")

    second = repo.import_spec(load_thesis_yaml(path))
    kpis_first = sum(len(p["kpis"]) for p in first["pillars"])
    kpis_second = sum(len(p["kpis"]) for p in second["pillars"])
    assert kpis_first == kpis_second
    assert len(second["events"]) == len(first["events"])
    kpi_after = second["pillars"][0]["kpis"][0]
    assert kpi_after["id"] == kpi["id"]
    assert [o["period"] for o in kpi_after["observations"]][-1] == "Q3 FY27"


def test_upsert_observation_overwrites_same_period(repo):
    thesis = repo.import_spec(load_thesis_yaml("config/theses/dsgx.yaml"))
    kpi = next(k for p in thesis["pillars"] for k in p["kpis"] if k["key"] == "adj_ebitda_margin")
    repo.upsert_observation(kpi["id"], "Q2 FY27", "2026-07-31", 42.0, "red", None, "manual")
    obs = repo.get_kpi(kpi["id"])["observations"]
    assert [(o["period"], o["value"]) for o in obs] == [("FY26", 45.0), ("Q2 FY27", 42.0)]


def test_reimport_moves_kpi_to_new_pillar_and_keeps_observations(repo):
    spec = {"ticker": "TST", "title": "t", "pillars": [
        {"key": "old", "name": "Old", "kpis": [
            {"key": "gm", "name": "GM", "green_threshold": 70, "red_threshold": 65,
             "observations": [{"period": "Q1", "date": "2026-01-31", "value": 72}]},
            {"key": "dropped", "name": "Dropped", "kind": "qualitative"}]}]}
    repo.import_spec(spec)
    spec["pillars"] = [{"key": "new", "name": "New", "kpis": [spec["pillars"][0]["kpis"][0]]}]
    thesis = repo.import_spec(spec)
    assert [p["key"] for p in thesis["pillars"]] == ["new"]
    assert [k["key"] for k in thesis["pillars"][0]["kpis"]] == ["gm"]
    assert thesis["pillars"][0]["kpis"][0]["observations"][0]["value"] == 72


def test_thesis_document_renders_sections():
    from app.application.services.thesis_service import render_document
    spec = load_thesis_yaml("config/theses/dsgx.yaml")
    doc = render_document(spec["document_md"])
    assert len(doc["sections"]) == 17
    assert doc["sections"][8]["name"] == "8. Preguntas maestras de revisión"
    assert '<table>' in doc["html"]
    assert render_document(None) == {"html": None, "sections": []}


def test_thesis_document_sections_keep_their_subsections():
    from app.application.services.thesis_service import render_document
    # «#» para los apartados: el título y su subtítulo no cuentan; los «##» son subapartados
    md = "# META — Tesis\n## Framework v3.2\n# 0. Resumen\ntexto\n# 1. Negocio\n## 1.1 La empresa\n## 1.2 Economía\n# Anexo\n"
    doc = render_document(md)
    assert [s["name"] for s in doc["sections"]] == ["0. Resumen", "1. Negocio", "Anexo"]
    assert [s["name"] for s in doc["sections"][1]["subs"]] == ["1.1 La empresa", "1.2 Economía"]
    assert doc["sections"][1]["subs"][0]["id"] == "11-la-empresa"
    # un solo «#» (el título): los «##» son los apartados y los «###» sus subapartados
    doc = render_document("# Tesis\n## 1. Negocio\n### Ingresos\n### Costes\n## 2. Moat\n")
    assert [(s["name"], [c["name"] for c in s["subs"]]) for s in doc["sections"]] == [("1. Negocio", ["Ingresos", "Costes"]), ("2. Moat", [])]


# --- IA: parseo de respuestas y radar semanal ---

from app.application.services import thesis_ai_service as ai


def test_extract_json_tolerates_markdown_fences():
    assert ai.extract_json('Aquí tienes:\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        ai.extract_json("sin json")


def test_parse_kpis_drops_unknown_kpis_and_bad_values():
    from app.application.services.thesis_review_service import parse_kpis
    data = {"kpis": [
        {"kpi_id": 1, "value": "12.5", "status": "green", "evidence": "revenue +12.5%", "confidence": "high"},
        {"kpi_id": 2, "value": "n/d", "status": "purple"},
        {"kpi_id": 99, "value": 3},
        {"kpi_id": "x"}]}
    items = parse_kpis(data, {1, 2})
    assert [(i["kpi_id"], i["value"], i["status"]) for i in items] == [(1, 12.5, "green"), (2, None, None)]
    assert items[0]["confidence"] == "high"


def test_normalize_judgement_filters_bad_fields():
    from app.application.services.thesis_review_service import normalize_judgement
    j = normalize_judgement({"verdict": "GENIAL", "hypotheses": [{"id": "H1", "status": "refuerza"}, {"id": "H2", "status": "meh"}],
                             "proposals": [{"type": "nuevo_kpi", "title": "Networking separado"}, {"type": "x"}],
                             "results_summary": "no es lista"})
    assert j["verdict"] is None and [h["id"] for h in j["hypotheses"]] == ["H1"]
    assert [p["title"] for p in j["proposals"]] == ["Networking separado"] and j["results_summary"] == []


def test_checks_pass_to_next_review_and_are_normalized():
    from app.application.services.thesis_review_service import build_expectations, build_judge_prompt, normalize_judgement
    j = normalize_judgement({"next_checks": [{"check": " Margen Q4 ≥ 66,5% ", "target": "guía FY 66%", "priority": "urgente"},
                                             {"target": "sin qué comprobar"}] + [{"check": f"c{i}"} for i in range(6)],
                             "checks_result": [{"check": "Asia ≥ 0%", "result": "cumplido"}, {"check": "Europa", "result": "quizá"}]})
    assert j["next_checks"][0] == {"check": "Margen Q4 ≥ 66,5%", "target": "guía FY 66%", "why": "", "priority": "media"}
    assert len(j["next_checks"]) == 5 and [c["check"] for c in j["checks_result"]] == ["Asia ≥ 0%"]
    prev = [{"period": "Q3 2026", "next_checks": j["next_checks"][:1]}]
    assert "Comprobación pendiente (prioridad media): Margen Q4 ≥ 66,5% — se da por buena si guía FY 66%" in \
        build_expectations({"pillars": []}, prev, None)
    prompt = build_judge_prompt({"ticker": "EVO.ST", "title": "t"}, {"pillars": []}, [], {}, None, "", prev[0]["next_checks"])
    assert "- Margen Q4 ≥ 66,5% (se da por buena si: guía FY 66%)" in prompt
    assert "deja checks_result vacío" in build_judge_prompt({"ticker": "EVO.ST", "title": "t"}, {"pillars": []}, [], {}, None)


def test_credibility_score_across_reviews():
    from app.application.services.thesis_review_service import credibility_score
    reports = [{"call": {"promises_check": [{"result": "cumplida"}, {"result": "parcial"}, {"result": "pendiente"}]}},
               {"call": {"promises_check": [{"result": "incumplida"}]}}, {}]
    assert credibility_score(reports) == {"score": 50, "evaluated": 3}
    assert credibility_score([{}]) is None


def test_classify_and_pick_documents():
    from app.application.services.earnings_docs import classify_document, pick_documents
    transcript = "NVIDIA call participants Operator. " + "word " * 3500 + " Question-and-Answer analyst"
    release = "NVIDIA Announces Financial Results for Second Quarter Fiscal 2027. Revenue net income quarter " + "x " * 500
    assert classify_document(transcript, ["NVIDIA"]) == "transcript"
    assert classify_document(release, ["NVIDIA"]) == "press_release"
    assert classify_document(release, ["Descartes"]) is None
    docs = pick_documents([{"url": "https://blog/x", "text": release}, {"url": "https://www.globenewswire.com/n", "text": release},
                           {"url": "https://www.fool.com/t", "text": transcript}], ["NVIDIA"])
    assert docs["transcript"]["url"] == "https://www.fool.com/t"
    assert "globenewswire" in docs["press_release"]["url"]


def test_notices_new_results_and_ready_review(repo, monkeypatch):
    from app.application.services import thesis_review_service as rs
    thesis = repo.import_spec(load_thesis_yaml("config/theses/dsgx.yaml"))   # reference_date 2026-09-24
    monkeypatch.setattr(rs, "fetch_last_earnings", lambda t: {"date": "2026-12-02"})
    assert [n["type"] for n in rs.compute_notices(repo)] == ["new_results"]
    rid = repo.create_review(thesis["id"])
    assert rs.compute_notices(repo) == []                          # en curso: sin avisos
    repo.finish_review(rid, "ready", report={"period": "Q3 FY27", "report_date": "2026-12-02"})
    notices = rs.compute_notices(repo)
    assert [n["type"] for n in notices] == ["review_ready"]        # ya cubierta por la revisión
    repo.set_review_status(rid, "applied")
    assert rs.compute_notices(repo) == []


def test_parse_news_keeps_only_very_relevant_and_orders():
    data = {"items": [
        {"title": "ruido", "materiality": 2, "step": 1},
        {"title": "rutina", "materiality": 3, "step": 1},
        {"title": "b", "materiality": 4, "step": 1, "date": "2026-09-20"},
        {"title": "a", "materiality": 5, "step": 9, "date": "2026-09-18", "impact": "raro"},
        {"title": "c", "materiality": 4, "step": 2, "date": "2026-09-25"}]}
    out = ai.parse_news(data, n_steps=3)
    assert [i["title"] for i in out["items"]] == ["a", "c", "b"]
    assert out["items"][0]["step"] is None and out["items"][0]["impact"] == "neutral"


def test_news_due_every_saturday_for_all_theses():
    saturday = datetime.datetime(2026, 10, 10, 9, 0)
    assert ai.news_due(None, saturday)
    assert ai.news_due({"created_at": "2026-10-08T11:00:00"}, saturday)          # forzado el jueves: también toca el sábado
    assert not ai.news_due({"created_at": "2026-10-10T08:30:00"}, saturday)      # ya hecho este sábado
    early = datetime.datetime(2026, 10, 10, 7, 0)                                # antes de las 8:00 aún no toca
    assert not ai.news_due({"created_at": "2026-10-03T08:30:00"}, early)
    assert not ai.news_due({"created_at": "2026-10-05T07:30:00"}, datetime.datetime(2026, 10, 9, 18, 0))   # el último de los lunes
    assert ai.next_radar({"created_at": "2026-10-08T10:00:00"}) == datetime.datetime(2026, 10, 10, 8, 0)
    assert ai.next_radar({"created_at": "2026-10-13T07:30:00"}) == datetime.datetime(2026, 10, 17, 8, 0)
    assert ai.business_week(datetime.datetime(2026, 10, 10, 8, 0)) == (datetime.date(2026, 10, 5), datetime.date(2026, 10, 9))


def test_reimport_keeps_ai_data(repo):
    thesis = repo.import_spec(load_thesis_yaml("config/theses/dsgx.yaml"))
    repo.set_extra(thesis["id"], "news_digest", {"items": [], "created_at": "2026-09-28T09:00:00"})
    again = repo.import_spec(load_thesis_yaml("config/theses/dsgx.yaml"))
    assert again["extra"]["news_digest"]["created_at"] == "2026-09-28T09:00:00"
    assert again["extra"]["document_md"]


def test_news_window_covers_gap_since_last_radar():
    now = datetime.datetime(2026, 10, 10, 9, 0)
    assert ai.news_window_days(None, now) == 7
    assert ai.news_window_days({"created_at": "2026-10-05T09:00:00"}, now) == 7      # forzado antes de 7 días
    assert ai.news_window_days({"created_at": "2026-09-28T09:00:00"}, now) == 13     # 12 días de hueco + 1
    assert ai.news_window_days({"created_at": "2026-06-01T09:00:00"}, now) == 31     # tope


def test_news_dedupe_across_radars_and_unread_count(repo):
    thesis = repo.import_spec(load_thesis_yaml("config/theses/dsgx.yaml"))
    steps = [p["name"] for p in thesis["pillars"]]
    item = {"title": "Descartes compra X", "url": "https://x/1", "date": "2026-10-01", "step": 1, "impact": "positive", "materiality": 5}
    assert repo.add_news(thesis["id"], [item], steps) == 1
    assert repo.add_news(thesis["id"], [dict(item, url="https://otra/2", title="  descartes COMPRA x ")], steps) == 0
    assert repo.unread_news_count() == {"unread": 1, "critical": 1}
    news = repo.list_news(thesis_id=thesis["id"])
    assert news[0]["step_name"] == steps[0]
    repo.mark_news_seen([news[0]["id"]])
    assert repo.unread_news_count()["unread"] == 0


def test_sbc_to_fcf_and_fcf_per_share_cagr_3y():
    q = pd.to_datetime(["2026-07-31", "2026-04-30", "2026-01-31", "2025-10-31", "2025-07-31"])
    income = pd.DataFrame({c: [100.0, 60.0, 40.0, 10.0] for c in q}, index=["Total Revenue", "Gross Profit", "Operating Income", "Diluted Average Shares"])
    cashflow = pd.DataFrame({c: [20.0, -2.0, 25.0, 2.0] for c in q}, index=["Free Cash Flow", "Capital Expenditure", "Operating Cash Flow", "Stock Based Compensation"])
    y = pd.to_datetime(["2026-01-31", "2025-01-31", "2024-01-31", "2023-01-31"])
    a_income = pd.DataFrame({c: [s] for c, s in zip(y, [87.6, 87.3, 86.8, 86.5])}, index=["Diluted Average Shares"])
    a_cash = pd.DataFrame({c: [f] for c, f in zip(y, [261.0, 213.0, 202.0, 186.0])}, index=["Free Cash Flow"])
    m = compute_auto_metrics(income, cashflow, a_income, a_cash)["metrics"]
    assert m["sbc_to_fcf"] == 10.0
    assert m["fcf_per_share_cagr_3y"] == pytest.approx(11.48, abs=0.01)   # (261/87,6)/(186/86,5) a 3 años
    assert compute_auto_metrics(income, cashflow)["metrics"]["fcf_per_share_cagr_3y"] is None


def test_aggregate_capex_yoy_requires_all_hyperscalers():
    from app.application.services.thesis_service import aggregate_capex_yoy
    idx = pd.to_datetime(["2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30", "2025-06-30"])
    s = lambda cur, prev: pd.Series([-cur, -1, -1, -1, -prev], index=idx)
    out = aggregate_capex_yoy({"MSFT": s(35.8e9, 17.08e9), "META": s(30.12e9, 16.54e9)})
    assert out["value"] == pytest.approx(100 * (65.92 / 33.62 - 1), abs=0.01)
    assert "MSFT 2026-06-30 35.8B" in out["detail"]
    assert aggregate_capex_yoy({"MSFT": s(35.8e9, 17.08e9), "AMZN": pd.Series([-1.0], index=idx[:1])}) is None


def test_stale_running_reviews_fail_on_startup(repo):
    thesis = repo.import_spec(load_thesis_yaml("config/theses/dsgx.yaml"))
    rid = repo.create_review(thesis["id"])
    assert repo.fail_stale_reviews() == 1
    assert repo.get_review(rid)["status"] == "error"
    assert repo.fail_stale_reviews() == 0


def test_expectations_include_consensus_guidance_promises_and_last_values():
    from app.application.services.thesis_review_service import build_expectations
    ev = evaluate_thesis(_thesis([(1, [{"id": 1, "name": "Gross margin", "unit": "%", "observations": _obs("green")}])]))
    ev["pillars"][0]["kpis"][0]["observations"][0]["value"] = 75.0
    ev = evaluate_thesis({"pillars": [{**ev["pillars"][0], "kpis": [dict(ev["pillars"][0]["kpis"][0])]}]})
    prev = [{"period": "Q2 FY27", "call": {"guidance": [{"metric": "Revenue", "period": "Q3 FY27", "value": "$108B ±2%"}],
                                             "promises": [{"promise": "Rubin 20% del DC", "deadline": "Q3 FY27"}]}}]
    txt = build_expectations(ev, prev, {"eps_estimate": 2.47, "eps_reported": 2.6})
    assert "Consenso de BPA para el trimestre: 2.47" in txt
    assert "Revenue (Q3 FY27): $108B ±2%" in txt and "Rubin 20% del DC" in txt
    assert "Gross margin: 75.0%" in txt
    assert "primera revisión" in build_expectations({"pillars": []}, [], None)


def test_live_valuation_scenarios_and_reverse_dcf():
    from app.application.services.thesis_service import live_valuation
    val = {"scenarios": [{"name": "Base", "fcf_ps_cagr": 10, "multiple": "20x"}]}
    v = live_valuation(val, fcf_ps=5.0, price=100.0, today=datetime.datetime(2026, 1, 1))
    sc = v["scenarios"][0]
    assert v["years"] == 10 and v["target_year"] == 2036
    assert sc["price_target"] == pytest.approx(5 * 1.1 ** 10 * 20, rel=1e-4)            # ≈259,37
    assert sc["cagr"] == pytest.approx(100 * ((sc["price_target"] / 100) ** 0.1 - 1), abs=0.01)
    assert sc["entry_prices"][10] == pytest.approx(sc["price_target"] / 1.1 ** 10, rel=1e-4)
    # DCF inverso: crecimiento que iguala precio*(1+r)^n = fcf*(1+g)^n*m
    g = v["implied_growth"][10] / 100
    assert 5 * (1 + g) ** 10 * 20 == pytest.approx(100 * 1.1 ** 10, rel=1e-3)
    assert live_valuation(val, None, 100) is None



# --- Cambios en la tesis desde la app ---

def test_add_kpi_and_change_threshold_in_yaml(tmp_path):
    from app.application.services.thesis_changes_service import add_kpi_to_yaml, change_threshold_in_yaml
    text = open("config/theses/nvda.yaml", encoding="utf-8").read()
    new_text = add_kpi_to_yaml(text, {"step_name": "Vendor financing", "step_question": "¿Crece la exposición?",
                                      "kpi": {"name": "Garantías / revenue", "unit": "%", "direction": "lower",
                                              "green_threshold": 5, "red_threshold": 15, "green_text": "<5%"}}, {"dc_yoy"})
    new_text = change_threshold_in_yaml(new_text, "gross_margin", {"green_threshold": 70, "green_text": "≥70%, «nuevo»"})
    path = tmp_path / "t.yaml"
    path.write_text(new_text, encoding="utf-8")
    spec = load_thesis_yaml(str(path).replace("t.yaml", "t.yaml"))
    kpis = {k["key"]: k for p in spec["pillars"] for k in p["kpis"]}
    assert kpis["garantias_revenue"]["direction"] == "lower" and kpis["garantias_revenue"]["red_threshold"] == 15
    assert spec["pillars"][-1]["name"] == "Vendor financing"
    assert kpis["gross_margin"]["green_threshold"] == 70 and kpis["gross_margin"]["green_text"] == "≥70%, «nuevo»"
    assert kpis["gross_margin"]["red_threshold"] == 65                      # lo no tocado se conserva
    with pytest.raises(ValueError):
        change_threshold_in_yaml(text, "no_existe", {"green_threshold": 1})


def test_compute_exposure_and_risk_notice():
    from app.application.services.thesis_service import compute_exposure, exposure_risk
    exp = compute_exposure([{"ticker": "NVDA", "shares": 30, "currency": "USD", "cost_eur": 5000},
                            {"ticker": "BARC.L", "shares": 1000, "currency": "GBp", "cost_eur": 2000},
                            {"ticker": "XX", "shares": 5, "currency": "JPY"}],
                           {"NVDA": 225.0, "BARC.L": 300.0, "XX": 10.0}, {"USD": 0.9, "GBP": 1.2})
    nv, barc = exp["positions"]["NVDA"], exp["positions"]["BARC.L"]
    assert nv["value_eur"] == pytest.approx(30 * 225 * 0.9) and barc["value_eur"] == pytest.approx(10 * 300 * 1.2)
    assert "XX" not in exp["positions"]                                   # sin FX: no se inventa
    assert nv["weight"] + barc["weight"] == pytest.approx(100)
    ok = {"verdict": "INTACTA"}
    assert exposure_risk(ok, {"kill_triggered": [], "health_status": "green"}, 60) is None
    assert exposure_risk({"verdict": "DEBILITADA"}, {"kill_triggered": []}, 3) is None      # posición pequeña
    assert "tesis DEBILITADA" in exposure_risk({"verdict": "DEBILITADA"}, {"kill_triggered": []}, 12)


def test_decision_outcome_and_review_schedule():
    from app.application.services.thesis_service import decision_outcome
    buy = {"date": "2026-01-01", "action": "comprar", "price": 100.0}
    o = decision_outcome(buy, 120.0, today=datetime.date(2026, 7, 5))
    assert o["days"] == 185 and o["price_change"] == 20.0 and o["good"] is True and o["review_due"] == 180
    sell = {"date": "2026-01-01", "action": "vender", "price": 100.0}
    assert decision_outcome(sell, 120.0, today=datetime.date(2026, 2, 1))["good"] is False   # vendió y siguió subiendo
    reviewed = {**buy, "reviewed_at": "2026-07-06T10:00:00"}
    assert decision_outcome(reviewed, None, today=datetime.date(2026, 9, 1))["review_due"] is None
    assert decision_outcome(reviewed, None, today=datetime.date(2027, 1, 2))["review_due"] == 365


def test_unlogged_transactions_since_thesis(repo):
    from app.application.services.thesis_service import unlogged_transactions
    txs = [{"date": "2026-10-02", "type": "BUY", "shares": 3, "price": 190, "ref": "2026-10-02|BUY|3|190"},
           {"date": "2026-10-05", "type": "DIVIDEND", "shares": 0, "price": 1, "ref": "d"},
           {"date": "2026-07-01", "type": "BUY", "shares": 1, "price": 180, "ref": "old"}]
    assert [t["ref"] for t in unlogged_transactions(txs, [], "2026-09-28")] == ["2026-10-02|BUY|3|190"]
    assert unlogged_transactions(txs, [{"transaction_ref": "2026-10-02|BUY|3|190"}], "2026-09-28") == []


def test_validate_spec_and_strip_fences():
    from app.application.services.thesis_service import validate_spec
    from app.application.services.thesis_pdf import _strip_fences
    assert _strip_fences("Aquí va:\n```yaml\nticker: X\n```\nfin") == "ticker: X\n"
    ok = {"ticker": "X", "title": "t", "pillars": [{"key": "a", "name": "A", "kpis": [{"key": "k", "name": "K", "green_threshold": 1}]}]}
    assert validate_spec(ok)["ticker"] == "X"
    with pytest.raises(ValueError):
        validate_spec({**ok, "pillars": [{"key": "a", "name": "A", "kpis": [{"key": "k", "name": "K"}]}]})
    with pytest.raises(ValueError):
        validate_spec("no es un dict")


def test_yoy_uses_year_ago_date_even_with_missing_quarter():
    from app.application.services.thesis_service import year_ago_index, consecutive_quarters, ttm_fcf_per_share
    # yfinance a veces se salta un trimestre (Evolution: falta 2025-09-30)
    cols = pd.to_datetime(["2026-06-30", "2026-03-31", "2025-12-31", "2025-06-30", "2025-03-31"])
    assert year_ago_index(list(cols)) == 3                      # 2025-06-30, no la quinta columna
    assert not consecutive_quarters(list(cols))
    income = pd.DataFrame({c: [100.0 + i, 10.0] for i, c in enumerate(cols)}, index=["Total Revenue", "Diluted Average Shares"])
    cashflow = pd.DataFrame({c: [20.0] for c in cols}, index=["Free Cash Flow"])
    m = compute_auto_metrics(income, cashflow)["metrics"]
    assert m["revenue_yoy"] == pytest.approx(100 * (100 / 103 - 1), abs=0.01)
    y = pd.to_datetime(["2025-12-31"])
    annual_cf = pd.DataFrame({y[0]: [90.0]}, index=["Free Cash Flow"])
    assert ttm_fcf_per_share(cashflow, income, annual_cf, None) == pytest.approx(9.0)   # con hueco: último ejercicio


def test_pandoc_tables_to_gfm_and_heading_levels():
    from app.application.services.thesis_md import normalize_pandoc_markdown
    md = """# ACME (ACM)

# 0. RESUMEN

  ------------------------------------------------
  Elemento          Estado        Interpretación
  --------------- ------------ -------------------
  Recurrencia        VERDE      Pilar central de la
                                tesis

  Escala             VERDE      Ventaja estructural
  ------------------------------------------------

# 1. NEGOCIO

## 1.1 Mercado

  KPI                     Actual Objetivo/alerta
  ------------ ----------------- ---------------
  Organic growth        +5,7% Q2 \\>\\~7% deseable

# 2. RIESGOS
"""
    out = normalize_pandoc_markdown(md)
    assert "| Recurrencia | VERDE | Pilar central de la tesis |" in out
    assert "| Organic growth | +5,7% Q2 | >~7% deseable |" in out
    assert "# ACME (ACM)" in out and "## 0. RESUMEN" in out and "### 1.1 Mercado" in out


def test_news_radar_uses_free_key_and_falls_back_to_paid(monkeypatch):
    calls = []
    def fake_run(client, model, thesis, ev, days):
        calls.append(model)
        if model == ai.FREE_NEWS_MODEL and fake_run.fail_free:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return {"items": [], "summary": "", "usage": None, "grounded": True, "model": model}
    monkeypatch.setattr(ai, "_run_news", fake_run)
    monkeypatch.setattr(ai, "_client", lambda key=None: key)
    monkeypatch.setattr(ai, "FREE_NEWS_MODEL", "modelo-gratuito")   # distinto del de pago aunque no se cargue .env
    thesis = {"ticker": "X", "extra": {}}
    monkeypatch.delenv("GEMINI_FREE_API_KEY", raising=False)
    fake_run.fail_free = False
    assert ai.run_news_digest(thesis, {"pillars": []})["free_tier"] is False and calls == [ai.GEMINI_MODEL]
    monkeypatch.setenv("GEMINI_FREE_API_KEY", "gratis")
    calls.clear()                              # con clave gratuita pero sin búsqueda gratuita activada: de pago
    monkeypatch.delenv("THESIS_NEWS_FREE_SEARCH", raising=False)
    assert ai.run_news_digest(thesis, {"pillars": []})["free_tier"] is False and calls == [ai.GEMINI_MODEL]
    monkeypatch.setenv("THESIS_NEWS_FREE_SEARCH", "true")
    calls.clear()
    assert ai.run_news_digest(thesis, {"pillars": []})["free_tier"] is True and calls == [ai.FREE_NEWS_MODEL]
    fake_run.fail_free = True
    calls.clear()
    d = ai.run_news_digest(thesis, {"pillars": []})
    assert d["free_tier"] is False and calls == [ai.FREE_NEWS_MODEL, ai.GEMINI_MODEL]


def test_master_questions_add_and_remove_in_yaml(tmp_path):
    from app.application.services.thesis_changes_service import add_master_question_to_yaml, remove_master_question_from_yaml
    import yaml
    evo = open("config/theses/evo.yaml", encoding="utf-8").read()
    before = len(yaml.safe_load(evo)["master_questions"])   # la tesis real gana preguntas con las revisiones
    added = add_master_question_to_yaml(evo, "¿Cuánto revenue pierde Evolution por la prohibición en Brasil?")
    qs = yaml.safe_load(added)["master_questions"]
    assert qs[-1] == "¿Cuánto revenue pierde Evolution por la prohibición en Brasil?" and len(qs) == before + 1
    with pytest.raises(ValueError):
        add_master_question_to_yaml(added, "¿Cuánto revenue pierde Evolution por la prohibición en Brasil?")
    removed = remove_master_question_from_yaml(added, qs[0])
    assert yaml.safe_load(removed)["master_questions"] == qs[1:]
    # una tesis sin preguntas: se crea el bloque y el YAML sigue siendo válido
    import re
    dsgx = re.sub(r"^master_questions:\n(?:  - .*\n)+", "", open("config/theses/dsgx.yaml", encoding="utf-8").read(), flags=re.M)
    assert "master_questions" not in yaml.safe_load(dsgx)
    new = add_master_question_to_yaml(dsgx, "¿Crece la GLN en conexiones?")
    spec = yaml.safe_load(new)
    assert spec["master_questions"] == ["¿Crece la GLN en conexiones?"] and len(spec["pillars"]) == 7
    assert "master_questions" not in yaml.safe_load(remove_master_question_from_yaml(new, "¿Crece la GLN en conexiones?"))


def test_radar_not_started_when_nothing_is_due(monkeypatch):
    from app.application.services import thesis_news_runner as runner
    started = []
    monkeypatch.setattr(runner, "auto_enabled", lambda: True)
    monkeypatch.setattr(runner.threading, "Thread", lambda **kw: started.append(kw) or type("T", (), {"start": lambda self: None})())
    monkeypatch.setattr(runner, "any_due", lambda: False)
    assert runner.trigger_due_news() is False and not started and not runner.is_running()
    monkeypatch.setattr(runner, "any_due", lambda: True)
    assert runner.trigger_due_news() is True and len(started) == 1
    runner._running = False


def test_radar_skips_results_week(monkeypatch):
    from app.application.services import thesis_review_service as rs
    monkeypatch.setattr(rs, "_earnings_info", lambda t: {"last": {"date": "2026-10-23"}, "next": "2027-01-29"})
    d = datetime.date
    assert rs.in_results_week("EVO.ST", d(2026, 10, 22))        # el día antes
    assert rs.in_results_week("EVO.ST", d(2026, 10, 27))        # 4 días después
    assert not rs.in_results_week("EVO.ST", d(2026, 10, 28))
    assert rs.in_results_week("EVO.ST", d(2027, 1, 28)) and not rs.in_results_week("EVO.ST", d(2027, 1, 20))


# --- Centro de mando y monitor de precios ---

def test_rolling_periods_and_ytd():
    from app.application.services.price_monitor_service import period_starts
    idx = pd.bdate_range("2025-09-01", "2026-09-30")          # miércoles 30/09/2026
    st = period_starts(idx)
    assert st["1d"].date().isoformat() == "2026-09-29"
    assert st["1w"].date().isoformat() == "2026-09-23"        # miércoles de hace 7 días
    assert st["1m"].date().isoformat() == "2026-08-28"        # 30/08 cae en domingo: el viernes anterior
    assert st["ytd"].date().isoformat() == "2025-12-31"
    assert st["1y"].date().isoformat() == "2025-09-30"
    monday = period_starts(pd.bdate_range("2026-08-01", "2026-09-28"))
    assert monday["1w"].date().isoformat() == "2026-09-21"     # el lunes la semana es la semana entera, no el día


def test_portfolio_changes_respect_purchase_dates_and_splits():
    from app.application.services.price_monitor_service import portfolio_changes
    idx = pd.bdate_range("2025-12-01", "2026-09-30")
    df = pd.DataFrame({"AAA": 100.0, "BBB": 50.0, "USDEUR=X": 0.9}, index=idx)
    df.loc["2026-09-29":, "AAA"] = 110.0                                   # AAA sube un 10% el martes
    txs = [{"ticker": "AAA", "date": "2025-06-01", "type": "BUY", "shares": 1, "price": 1000, "currency": "USD"},
           {"ticker": "BBB", "date": "2026-09-29", "type": "BUY", "shares": 20, "price": 50, "currency": "EUR"}]  # compra esta semana
    splits = {"AAA": [("2026-04-02", 10.0)]}                                # 1 acción → 10 tras el split
    out = portfolio_changes(df, txs, splits)
    w = out["periods"]["1w"]
    assert w["abs_eur"] == pytest.approx(10 * 10 * 0.9)                    # solo la subida de AAA; comprar BBB no es ganancia
    assert out["positions"]["BBB"]["contribution"]["1w"] == pytest.approx(0.0)
    # en euros por posición: AAA gana lo mismo que la cartera; BBB, comprada en el periodo, 0 €
    assert out["positions"]["AAA"]["pnl_eur"]["1w"] == pytest.approx(90.0)
    assert out["positions"]["BBB"]["pnl_eur"]["1w"] == pytest.approx(0.0)
    y = out["periods"]["ytd"]                                              # en el año: igual, BBB se compró en septiembre
    assert y["abs_eur"] == pytest.approx(90.0)
    assert sum(p["weight"] for p in out["positions"].values()) == pytest.approx(100)


def test_missing_price_is_reported_instead_of_inflating_weights():
    # si Yahoo no devuelve el tipo de cambio (o el precio) de una posición, no se da el 100 % a la otra sin avisar
    from app.application.services.price_monitor_service import portfolio_changes, price_signals
    idx = pd.bdate_range("2026-01-01", "2026-09-30")
    df = pd.DataFrame({"AAA": 100.0, "RMS.PA": 2000.0}, index=idx)          # falta USDEUR=X
    txs = [{"ticker": "AAA", "date": "2026-02-01", "type": "BUY", "shares": 50, "price": 100, "currency": "USD"},
           {"ticker": "RMS.PA", "date": "2026-02-01", "type": "BUY", "shares": 1, "price": 2000, "currency": "EUR"}]
    out = portfolio_changes(df, txs, {})
    assert out["missing"] == ["AAA"]
    assert out["positions"]["RMS.PA"]["weight"] == pytest.approx(100)       # el peso sale inflado…
    st = {"change": {}, "price": 2000.0}
    assert not any(s["kind"] == "concentración" for s in price_signals("RMS.PA", st, weight=None))   # …y por eso no se pasa


def test_next_results_fallback_only_when_missing_or_far():
    from app.application.services.results_calendar import needs_fallback
    today = datetime.date(2026, 9, 28)
    assert needs_fallback(None, today) and needs_fallback("2027-02-11", today)
    assert not needs_fallback("2026-10-23", today)


def test_price_signals_abnormal_own_move_and_thesis_links():
    from app.application.services.price_monitor_service import price_stats, price_signals
    idx = pd.bdate_range("2025-03-01", "2026-09-30")
    rng = np.random.default_rng(0)
    bench = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.008, len(idx))), index=idx)
    stock = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, len(idx))), index=idx)
    stock.iloc[-5:] = stock.iloc[-6] * np.array([0.96, 0.93, 0.90, 0.88, 0.86])  # -14% en 5 sesiones, mercado normal
    st = price_stats(stock, bench)
    sig0 = [x for x in price_signals("X", st) if x["kind"] != "nivel"]
    assert [x["kind"] for x in sig0] == ["anormal"] and "propio: el mercado" in sig0[0]["text"]   # una sola línea por empresa
    assert sig0[0]["date"] == "2026-09-30" and sig0[0]["since"] == "2026-09-23"
    live = {"scenarios": [{"name": "Base", "cagr": 4.0, "entry_prices": {10: st["price"] * 1.5, 15: st["price"] * 1.2}}]}
    sig = price_signals("X", st, {"verdict": "INTACTA"}, live, weight=18)
    texts = " ".join(s["text"] for s in sig)
    assert "entrada (" in texts and "al 15%)" in texts and "CAGR implícito" in texts and "18,0%" in texts and "10%" not in texts
    assert not {"mínimo relativo", "media de 200"} & {w for w in ("mínimo relativo", "media de 200") if w in texts}
    assert not [s for s in price_signals("X", st, {"verdict": "DEBILITADA"}, live) if s["kind"] == "oportunidad"]


def test_big_absolute_move_shows_even_in_volatile_stock():
    from app.application.services.price_monitor_service import price_signals
    st = {"change": {"1d": -1.6}, "z_day": -0.9, "r5": -7.4, "z_week": -1.9, "z_own_week": -1.8, "bench_week_pct": -0.7,
          "beta": 0.3, "date": "2026-09-28", "r5_from": "2026-09-21"}
    sig = price_signals("EVO.ST", st)
    assert len(sig) == 1 and sig[0]["kind"] == "anormal" and "-7,4% en 5 sesiones" in sig[0]["text"]
    assert not price_signals("X", {**st, "r5": -5.0, "change": {"1d": -1.0}})


def test_verdict_change_is_written_to_yaml():
    from app.application.services.thesis_changes_service import set_top_level_field_in_yaml
    text = "ticker: X\ntitle: T\nverdict: INTACTA\nsummary: >-\n  verdict: no tocar\n"
    out = set_top_level_field_in_yaml(text, "verdict", "VIGILANCIA")
    assert "verdict: VIGILANCIA" in out and "INTACTA" not in out and "  verdict: no tocar" in out
    added = set_top_level_field_in_yaml("ticker: X\ntitle: T\n", "status", "EN_REVISION")
    assert added == "ticker: X\ntitle: T\nstatus: EN_REVISION\n"


def test_history_retries_missing_symbol_and_falls_back_to_backup(monkeypatch, tmp_path):
    import yfinance as yf
    from app.application.services import price_monitor_service as pm
    idx = pd.bdate_range("2026-09-01", "2026-09-29")
    monkeypatch.setattr(pm, "BACKUP_FILE", str(tmp_path / "backup.pkl"))
    monkeypatch.setattr(pm, "_cache", {})
    old = pd.Series(150.0, index=pd.bdate_range("2026-09-01", "2026-09-24"))
    pm._save_backup({"BKNG": old})                                          # último histórico bueno de BKNG
    # Yahoo devuelve ROL y una columna vacía para BKNG (así llega cuando falla una parte de la descarga)
    monkeypatch.setattr(yf, "download", lambda syms, **kw: pd.concat({"Close": pd.DataFrame({"ROL": 30.0, "BKNG": float("nan")}, index=idx)}, axis=1))
    monkeypatch.setattr(pm, "_single_history", lambda sym: None)            # el reintento también falla
    df = pm.download_history(["ROL", "BKNG"])
    assert df["BKNG"].iloc[-1] == 150.0 and df["ROL"].iloc[-1] == 30.0      # no se queda sin precio
    raw = pm.download_history(["ROL", "BKNG"], fill=False)
    assert pm.stale_symbols(raw, ["ROL", "BKNG"]) == {"BKNG": "2026-09-24"}


def test_from_all_time_high():
    from app.application.services.price_monitor_service import from_all_time_high
    assert from_all_time_high({"high": 200.0, "date": "2021-11-01"}, 150.0) == pytest.approx(-25.0)
    assert from_all_time_high({"high": 100.0, "date": "2021-11-01"}, 120.0) == 0.0   # hoy en máximos
    assert from_all_time_high(None, 120.0) is None and from_all_time_high({"high": 1.0, "date": "x"}, None) is None


def test_spanish_number_format():
    from utils.number_format import es
    assert es(1234.5) == "1.234,50" and es(1234.5, 0) == "1.234" and es(-7.42, 1) == "-7,4"
    assert es(0.5, 1, sign=True) == "+0,5" and es(0, 1, sign=True) == "0,0" and es(None) == "–"


def test_news_by_radar_week_range_and_centro(repo, monkeypatch):
    from app.infrastructure.db.models import DBThesisNews
    from app.interfaces.views import portada_views as tv
    thesis = repo.import_spec(load_thesis_yaml("config/theses/dsgx.yaml"))
    for i, (found, seen) in enumerate([("2026-10-05T10:00:00", False), ("2026-09-28T10:00:00", True),
                                       ("2026-09-21T10:00:00", True), ("2026-08-03T10:00:00", False)]):
        repo.db.add(DBThesisNews(thesis_id=thesis["id"], found_at=found, date=found[:10], title=f"n{i}", materiality=4, seen=seen))
    repo.db.commit()
    assert [n["title"] for n in repo.list_news(since="2026-09-28T07:00:00", limit=None)] == ["n0", "n1"]
    assert repo.count_news(before="2026-09-28T07:00:00") == {"total": 2, "unread": 1}
    # Centro de mando: esta semana y la anterior, separadas; de antes, solo las no leídas
    from app.interfaces.views import thesis_views
    fixed = lambda now=None: datetime.datetime(2026, 10, 3, 8, 0) if now is None else ai.radar_week_start(now)
    for mod in (tv, thesis_views):   # news_weeks (thesis_views) y centro_news (portada) la usan cada uno
        if hasattr(mod, "radar_week_start"):
            monkeypatch.setattr(mod, "radar_week_start", fixed)
    monkeypatch.setattr(tv.news_summary_service, "load", lambda db: {"week": "2026-10-05", "headline": "Titular"})
    out = tv.centro_news(repo, None)
    assert [(w["current"], [n["title"] for n in w["news"]]) for w in out["news_weeks"]] == [(True, ["n0"]), (False, ["n1"])]
    assert [n["title"] for n in out["news_old_unread"]] == ["n3"] and out["news_headline"] == "Titular"


def test_tracked_and_closed_theses_have_no_automatic_news_radar(monkeypatch):
    """Solo las tesis de cartera (con acciones) tienen radar semanal; las de seguimiento y las cerradas, no."""
    from app.application.services import thesis_news_runner as runner, thesis_ai_service, thesis_review_service
    monkeypatch.setattr(thesis_ai_service, "news_due", lambda digest: True)
    monkeypatch.setattr(thesis_review_service, "in_results_week", lambda ticker: False)
    held = {"MSFT"}
    assert runner.radar_due({"ticker": "MSFT", "status": "ACTIVA", "extra": {}}, held)
    monkeypatch.setattr(thesis_review_service, "in_results_week", lambda ticker: True)   # la semana de resultados no lo aplaza
    assert runner.radar_due({"ticker": "MSFT", "status": "ACTIVA", "extra": {}}, held)
    assert not runner.radar_due({"ticker": "NORBT.OL", "status": "ACTIVA", "extra": {}}, held)   # sin acciones
    assert not runner.radar_due({"ticker": "MSFT", "status": "CERRADA", "extra": {}}, held)


def test_tracking_theses_go_in_one_joint_query(monkeypatch):
    """Las de seguimiento (activas, sin radar esta semana) van juntas en una consulta; solo se guarda lo 5/5."""
    from app.application.services import thesis_news_runner as runner, thesis_ai_service
    monkeypatch.setattr(thesis_ai_service, "news_due", lambda digest: digest is None)
    held = {"MSFT"}
    theses = [{"ticker": "MSFT", "status": "ACTIVA", "extra": {}}, {"ticker": "ROL", "status": "ACTIVA", "extra": {}},
              {"ticker": "SAF.PA", "status": "CERRADA", "extra": {}},
              {"ticker": "HLMA.L", "status": "ACTIVA", "extra": {"news_digest": {"created_at": "2026-10-31T09:00:00"}}}]
    assert [t["ticker"] for t in runner.tracking_due(theses, held)] == ["ROL"]

    calls = []
    monkeypatch.setattr(thesis_ai_service, "_client", lambda key=None: None)
    monkeypatch.setattr(thesis_ai_service, "_generate_searched", lambda *a: calls.append("search") or {"text": "x", "queries": ["q"], "sources": []})
    item = {"date": "2026-10-30", "title": "T", "url": "u", "step": 1, "impact": "negative", "summary": "s"}
    monkeypatch.setattr(thesis_ai_service, "_generate", lambda *a: calls.append("classify") or {"text": "", "queries": [], "sources": []})
    monkeypatch.setattr(thesis_ai_service, "parse_json_or_repair", lambda *a: {"companies": [
        {"ticker": "ROL", "summary": "r", "items": [{**item, "materiality": 5}, {**item, "title": "U", "materiality": 4}]},
        {"ticker": "HLMA", "summary": "h", "items": [{**item, "title": "H", "materiality": 5}]}]})   # sin el sufijo .L
    two = [{"ticker": "ROL", "title": "Rollins", "extra": {}}, {"ticker": "HLMA.L", "title": "Halma", "extra": {}}]
    evs = [{"pillars": [{"name": "Paso"}]}] * 2
    res = thesis_ai_service.run_tracking_digest(two, evs)["by_ticker"]
    assert calls == ["search", "classify"]                      # una búsqueda y una clasificación para todas
    assert [i["title"] for i in res["ROL"]["items"]] == ["T"]   # la 4/5 se descarta
    assert [i["title"] for i in res["HLMA.L"]["items"]] == ["H"] and res["ROL"]["joint"]


def test_failed_radar_is_not_retried_hourly_this_week(monkeypatch):
    """Lo que falló en una pasada de esta semana no se relanza solo; la semana siguiente, sí."""
    from app.application.services import thesis_news_runner as runner, thesis_ai_service
    from datetime import timedelta
    start = thesis_ai_service.radar_week_start()
    monkeypatch.setattr(runner, "_last_run", {"finished_at": (start + timedelta(hours=1)).isoformat(), "failed": ["ROL"]})
    assert runner.failed_this_week() == {"ROL"}
    monkeypatch.setattr(runner, "_last_run", {"finished_at": (start - timedelta(hours=1)).isoformat(), "failed": ["ROL"]})
    assert runner.failed_this_week() == set()


def test_portfolio_changes_split_currency_effect():
    # el resultado del periodo se parte en lo que hizo la empresa en su moneda y lo que hizo el cambio
    from app.application.services.price_monitor_service import portfolio_changes
    idx = pd.bdate_range("2026-06-01", "2026-09-30")
    df = pd.DataFrame({"AAA": 100.0, "USDEUR=X": 0.90}, index=idx)
    df.loc["2026-09-01":, "USDEUR=X"] = 0.85                               # el dólar cae en septiembre; la acción no se mueve
    df.loc["2026-09-15":, "AAA"] = 110.0                                   # y luego la acción sube un 10 %
    txs = [{"ticker": "AAA", "date": "2026-06-01", "type": "BUY", "shares": 10, "price": 100, "currency": "USD"},
           {"ticker": "AAA", "date": "2026-09-08", "type": "BUY", "shares": 10, "price": 100, "currency": "USD", "fx": 0.85}]
    m = portfolio_changes(df, txs, {}, rolling_days=(60,))["periods"]["60d"]
    # las 10 primeras pierden el cambio (110 × 10 × −0,05); las compradas ya con el dólar a 0,85, nada
    assert m["fx_eur"] == pytest.approx(110 * 10 * (0.85 - 0.90))
    assert m["abs_eur"] == pytest.approx(20 * 110 * 0.85 - 10 * 100 * 0.90 - 10 * 100 * 0.85)


def test_news_source_from_radar_grounding_or_domain():
    """El medio: el que dio el radar; si falta, el título de la fuente de la búsqueda; en las antiguas, el dominio."""
    from app.application.services import thesis_ai_service as ai
    from app.interfaces.views.thesis_views import news_source
    parsed = ai.parse_news({"items": [
        {"title": "A", "url": "https://x.com/a", "materiality": 5, "source": " Reuters "},
        {"title": "B", "url": "https://r.google/b", "materiality": 4}]}, 3)
    ai._fill_sources(parsed["items"], [{"uri": "https://r.google/b", "title": "seekingalpha.com"}])
    assert {i["title"]: i["source"] for i in parsed["items"]} == {"A": "Reuters", "B": "seekingalpha.com"}
    assert news_source({"source": "Reuters", "url": "https://x.com"}) == "Reuters"
    assert news_source({"url": "https://www.fool.com/earnings/x"}) == "fool.com"
    assert news_source({"url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AU"}) == ""
    assert news_source({"url": None}) == ""


def test_light_transparent_logos_need_a_dark_background(tmp_path):
    """Un logo blanco sobre transparente (Uber) no se ve sobre fondo blanco; uno oscuro o con fondo propio, sí."""
    from PIL import Image
    from app.application.services import logo_service

    def logo(name, fill, box):
        im = Image.new("RGBA", (20, 20), fill)
        im.paste((255, 255, 255, 255) if box == "white" else (10, 10, 10, 255), (4, 4, 16, 16)) if box else None
        path = tmp_path / name
        im.save(path)
        return str(path)
    assert logo_service._is_light(logo("a.png", (0, 0, 0, 0), "white"), 1.0)           # blanco sobre transparente
    assert not logo_service._is_light(logo("b.png", (0, 0, 0, 0), "dark"), 1.0)        # oscuro sobre transparente
    assert not logo_service._is_light(logo("c.png", (255, 255, 255, 255), "white"), 1.0)   # con su propio fondo
