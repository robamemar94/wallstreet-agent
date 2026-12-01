"""Plan de salida: precio justo, escalones, confirmación, pausas por el beneficio, núcleo e impuestos."""
from datetime import date, timedelta

from app.application.services import exit_plan_service as ep

TODAY = date(2026, 10, 31)


def _live(growth=0.10, exit_multiple=25.0, metric0=10.0):
    # métrica del año N = metric0 · (1+g)^5; sin dividendos
    return {"inputs": {"growth": growth, "exit_multiple": exit_multiple, "dps": 0.0, "div_growth": 0.0},
            "years": 5, "metric_n": metric0 * (1 + growth) ** 5, "metric_year0": metric0, "metric": "eps"}


def _weekly(price, weeks=20):
    return [(TODAY - timedelta(weeks=weeks - 1 - i), price) for i in range(weeks)]


def test_fair_price_gives_the_required_return():
    live = _live()
    fair = ep.fair_price(live)
    # 25 × 10 × 1,1^5 / 1,1^5 = 250: con un 10 % de crecimiento y un 10 % exigido, el justo es el múltiplo de salida
    assert abs(fair - 250.0) < 1e-6


def test_below_and_above_fair():
    cfg = ep.settings_for(None)
    assert ep.plan(200, _live(), cfg, weekly=_weekly(200), today=TODAY)["status"] == "below_fair"
    assert ep.plan(300, _live(), cfg, weekly=_weekly(300), today=TODAY)["status"] == "above_fair"


POS = {"shares": 15, "value_eur": 6000.0, "cost_eur": 3000.0}


def test_trim_needs_three_months_above():
    cfg = ep.settings_for(None)
    fair = 250.0
    # justo por encima de 1,5× solo las últimas 4 semanas: en confirmación
    weekly = _weekly(300, 16)[:-4] + [(d, 1.6 * fair) for d, _ in _weekly(0, 4)]
    p = ep.plan(1.6 * fair, _live(), cfg, weekly=weekly, position=POS, today=TODAY)
    assert p["status"] == "confirming" and p["steps"][0]["days_left"] > 0
    # 14 semanas seguidas por encima: toca recortar
    p = ep.plan(1.6 * fair, _live(), cfg, weekly=_weekly(1.6 * fair, 16), position=POS, today=TODAY)
    assert p["status"] == "trim1"
    # a 2,1× con nada vendido: primero el primer tercio
    p = ep.plan(2.1 * fair, _live(), cfg, weekly=_weekly(2.1 * fair, 16), position=POS, today=TODAY)
    assert p["status"] == "trim1"
    sold = {"shares": 10, "value_eur": 4000.0, "cost_eur": 2000.0}
    p = ep.plan(2.1 * fair, _live(), cfg, weekly=_weekly(2.1 * fair, 16), position=sold, state=p["state"], today=TODAY)
    assert p["status"] == "trim2"


def test_one_week_below_restarts_the_count():
    weekly = _weekly(400, 16)
    weekly[-3] = (weekly[-3][0], 100)
    c = ep.confirmation(weekly, 375, TODAY)
    assert c["above"] and not c["confirmed"] and c["since"] == weekly[-2][0]


def test_earnings_guards():
    # beneficio hundido: el PER es alto porque cae el beneficio
    assert ep.earnings_guard({"2023": 10, "2024": 12, "2025": 8}, 0.10)["type"] == "depressed"
    # acelera muy por encima del supuesto (10 %): +40 %
    assert ep.earnings_guard({"2024": 10, "2025": 14}, 0.10)["type"] == "accelerating"
    # normal
    assert ep.earnings_guard({"2024": 10, "2025": 11.5}, 0.10) is None


def test_guard_pauses_a_due_trim():
    cfg = ep.settings_for(None)
    p = ep.plan(400, _live(), cfg, weekly=_weekly(400, 16), annual={"2024": 12, "2025": 8}, position=POS, today=TODAY)
    assert p["status"] == "paused" and p["guard"]["type"] == "depressed"
    # lejos del corte la pausa no se enseña
    p = ep.plan(200, _live(), cfg, weekly=_weekly(200), annual={"2024": 12, "2025": 8}, today=TODAY)
    assert p["guard"] is None


def test_business_exit_wins():
    p = ep.plan(200, _live(), ep.settings_for(None), weekly=_weekly(200), business="Tesis ROTA", today=TODAY)
    assert p["status"] == "sell_all"
    assert ep.business_exit({"verdict": "ROTA"}, None) == "Tesis ROTA"
    assert "Azure" in ep.business_exit({"verdict": "INTACTA"}, {"kill_triggered": [{"name": "Azure"}]})


def test_two_steps_trim_then_exit():
    assert ep.tranche_shares(1) == (0, 1)          # con 1 acción, solo la salida
    assert ep.tranche_shares(2) == (1, 1)
    assert ep.tranche_shares(16) == (5, 11)        # recortar ⅓ y, después, salir con el resto
    pos = {"shares": 2, "value_eur": 500.0, "cost_eur": 300.0}
    p = ep.plan(600, _live(), ep.settings_for(None), weekly=_weekly(600, 16), position=pos, today=TODAY)
    assert p["status"] == "trim1"                  # 2,4×: primero el recorte, aunque ya esté en el segundo corte
    sold = {"shares": 1, "value_eur": 250.0, "cost_eur": 150.0}
    p = ep.plan(600, _live(), ep.settings_for(None), weekly=_weekly(600, 16), position=sold, state=p["state"], today=TODAY)
    assert p["status"] == "trim2" and p["text"].startswith("Salir")

def test_thesis_can_override_cuts_or_turn_valuation_off():
    cfg = ep.settings_for({"exit_plan": {"trim1": 1.4}}, {"trim2": 2.5})
    assert cfg["trim1"] == 1.4 and cfg["trim2"] == 2.5
    off = ep.settings_for(None, {"valuation": False})
    p = ep.plan(600, _live(), off, weekly=_weekly(600, 16), today=TODAY)
    assert p["status"] == "above_fair"


def test_savings_tax_brackets():
    assert ep.savings_tax(0) == 0
    assert abs(ep.savings_tax(6000) - 1140) < 1e-6
    assert abs(ep.savings_tax(10000) - (1140 + 4000 * 0.21)) < 1e-6


def test_exit_multiple_references():
    # ROIC alto y crecimiento del 10 %: gL 5 % → (1 − 0,05/0,4) / 0,04
    assert abs(ep.justified_multiple(0.40, 0.10) - 21.875) < 1e-6
    assert ep.justified_multiple(None, 0.10) is None
    hist = ep.historical_multiple({"2019": 1, "2020": 1, "2021": 1, "2022": 1, "2023": 1},
                                  {"2019": 20, "2020": 60, "2021": 70, "2022": 22, "2023": 24})
    assert hist == 22                                # sin 2020 ni 2021
    chk = ep.exit_check(30, 20, 40)
    assert chk["prudent"] == 20 and chk["high"] and chk["bubble"]


def test_trims_already_done_are_not_asked_again():
    cfg = ep.settings_for(None)
    weekly = _weekly(400, 16)                       # 1,6×, confirmado
    pos = {"shares": 15, "value_eur": 6000.0, "cost_eur": 3000.0}
    p = ep.plan(400, _live(), cfg, weekly=weekly, position=pos, today=TODAY)
    assert p["status"] == "trim1" and p["steps"][0]["shares"] == 5 and p["state"]["base_shares"] == 15
    # vendidas las 5: el primer recorte está hecho y no se vuelve a pedir sobre las 10 que quedan
    pos = {"shares": 10, "value_eur": 4000.0, "cost_eur": 2000.0}
    p = ep.plan(400, _live(), cfg, weekly=weekly, position=pos, state=p["state"], today=TODAY)
    assert p["steps"][0]["done"] and p["status"] == "trimmed"
    # de vuelta a ≤ 1,0×: el ciclo se cierra
    assert ep.plan(240, _live(), cfg, weekly=_weekly(240), position=pos, state=p["state"], today=TODAY)["state"] is None


def test_single_share_only_exits():
    pos = {"shares": 1, "value_eur": 400.0, "cost_eur": 200.0}
    p = ep.plan(400, _live(), ep.settings_for(None), weekly=_weekly(400, 16), position=pos, today=TODAY)
    assert p["status"] != "trim1" and "0 días" not in p["text"]     # 1,6×: no hay tercio que recortar

def test_not_held_is_just_expensive():
    p = ep.plan(400, _live(), ep.settings_for(None), weekly=_weekly(400, 16), today=TODAY)
    assert p["status"] == "expensive"


def test_business_exit_without_valuation():
    p = ep.plan(400, None, {}, business="Tesis ROTA")
    assert p["status"] == "sell_all" and p["ratio"] is None
    assert ep.plan(400, None, {}) is None


def test_guard_texts_follow_the_metric():
    g = ep.earnings_guard({"2024": 12, "2025": 8}, 0.10, "FCF/acción", "P/FCF")
    assert g["text"].startswith("FCF/acción hundido") and "P/FCF" in g["text"]
    # el máximo, de los 5 ejercicios anteriores: un pico muy viejo ya no pausa
    assert ep.earnings_guard({"2015": 30, "2020": 9, "2021": 9, "2022": 9, "2023": 9, "2024": 9, "2025": 9.5}, 0.05) is None


def test_declining_a_step_silences_only_that_step_and_cycle():
    state = {"cycle_start": "2026-07-01", "base_shares": 15}
    declined = {"status": "trim1", "ref": "2026-07-01", "date": "2026-10-30"}
    p = ep.plan(400, _live(), ep.settings_for(None), weekly=_weekly(400, 16), position=POS, state=state,
                declined=declined, today=TODAY)
    assert p["status"] == "declined" and "30/10/2026" in p["text"]
    # el siguiente escalón vuelve a avisar
    p = ep.plan(520, _live(), ep.settings_for(None), weekly=_weekly(520, 16),
                position={"shares": 10, "value_eur": 5000.0, "cost_eur": 2000.0}, state=state, declined=declined, today=TODAY)
    assert p["status"] == "trim2"
    # otro ciclo (otra fecha de inicio): vuelve a avisar
    p = ep.plan(400, _live(), ep.settings_for(None), weekly=_weekly(400, 16), position=POS,
                state={"cycle_start": "2027-03-01", "base_shares": 15}, declined=declined, today=TODAY)
    assert p["status"] == "trim1"


def test_notices_from_saved_summaries_and_decline(monkeypatch):
    from app.application.services import notification_service
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.db.models import DBAsset, DBCompanyNote
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    db = SessionLocal()
    repo = SqlAlchemyAssetRepository(db)
    today = date.today().isoformat()
    for t in ("ZZEX1", "ZZEX2", "ZZEX3", "ZZEX4"):
        db.add(DBAsset(ticker=t, company_name=t))
    db.commit()
    p = ep.plan(400, _live(), ep.settings_for(None), weekly=_weekly(400, 16), position=POS, today=date.today())
    repo.save_asset_data("ZZEX1", ep.SUMMARY_KEY, ep.summary(p))
    repo.save_asset_data("ZZEX2", ep.SUMMARY_KEY, {"date": today, "status": "confirming", "text": "x", "ratio": 1.6,
                                                    "multiple": "PER", "until": "2026-12-20", "ref": "2026-10-01"})
    repo.save_asset_data("ZZEX3", ep.SUMMARY_KEY, {"date": "2020-01-01", "status": "trim1", "text": "Recortar ⅓", "ref": "x"})
    repo.save_asset_data("ZZEX4", ep.SUMMARY_KEY, {"date": today, "status": "below_fair", "text": "x"})
    monkeypatch.setattr(notification_service, "held_tickers", lambda db: {"ZZEX1", "ZZEX2", "ZZEX3", "ZZEX4"})
    try:
        got = {n["ticker"]: n for n in ep.notices(db)}
        assert set(got) == {"ZZEX1", "ZZEX2"}                               # el viejo y el que está bien no avisan
        assert got["ZZEX1"]["kind"] == "exit_trigger" and got["ZZEX1"]["text"].startswith("Plan de salida: recortar ⅓")
        assert got["ZZEX2"]["kind"] == "exit_countdown" and "hasta el 20/12" in got["ZZEX2"]["text"]
        entry = ep.decline(db, repo, "ZZEX1", "  quiero esperar a los resultados ")
        assert entry["status"] == "trim1" and repo.get_asset_data("ZZEX1")[ep.LOG_KEY][-1]["reason"] == "quiero esperar a los resultados"
        note = db.query(DBCompanyNote).filter(DBCompanyNote.ticker == "ZZEX1").one()
        assert "no hago «Recortar ⅓" in note.text and "Porqué: quiero esperar" in note.text
        try:
            ep.decline(db, repo, "ZZEX4", "x")                              # nada pendiente
            raise AssertionError("debía fallar")
        except ValueError:
            pass
    finally:
        db.query(DBCompanyNote).filter(DBCompanyNote.ticker.like("ZZEX%")).delete(synchronize_session=False)
        db.query(DBAsset).filter(DBAsset.ticker.like("ZZEX%")).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_declining_the_first_trim_still_asks_for_the_second():
    state = {"cycle_start": "2026-07-01", "base_shares": 15}
    declined = {"status": "trim1", "ref": "2026-07-01", "date": "2026-10-30"}
    p = ep.plan(525, _live(), ep.settings_for(None), weekly=_weekly(525, 16), position=POS, state=state,
                declined=declined, today=TODAY)                     # 2,1×, sin haber vendido nada
    assert p["status"] == "trim2" and p["step"] == "trim2"


def test_cycle_restarts_after_selling_everything_or_buying_more():
    old = {"cycle_start": "2026-01-01", "base_shares": 30}
    assert ep.next_state(old, 1.6, True, None, TODAY) is None          # vendida entera
    assert ep.next_state(old, 1.6, True, 40, TODAY)["base_shares"] == 40   # has comprado más: ciclo nuevo
    assert ep.plan(400, _live(), ep.settings_for(None), weekly=_weekly(400, 16),
                   position={"shares": 10, "value_eur": 4000.0, "cost_eur": 2000.0},
                   state=ep.next_state(old, 1.6, True, None, TODAY), today=TODAY)["status"] == "trim1"


def test_without_weekly_closes_nothing_is_saved():
    class Repo:
        saved = []
        def save_asset_data(self, t, k, v):
            self.saved.append(k)
    p = ep.plan(400, _live(), ep.settings_for(None), weekly=[], position=POS, today=TODAY)
    assert p["stale"]
    repo = Repo()
    ep.persist(repo, "X", {}, p)
    assert repo.saved == []


def test_trial_deadline():
    thesis = {"extra": {"exit": {"deadline": {"date": "2026-06-30", "kpi": "roic", "text": "H5"}}}}
    ev = {"pillars": [{"kpis": [{"key": "roic", "eval": {"status": "amber"}}]}]}
    d = ep.trial(thesis, ev, TODAY)
    assert d["due"] and not d["met"]
    p = ep.plan(200, _live(), ep.settings_for(None), weekly=_weekly(200), position=POS, deadline=d, today=TODAY)
    assert p["status"] == "deadline" and "30/06/2026" in p["text"] and p["ref"] == "2026-06-30"
    ev["pillars"][0]["kpis"][0]["eval"]["status"] = "green"
    assert not ep.trial(thesis, ev, TODAY)["due"]
    assert not ep.trial(thesis, ev, date(2026, 1, 1))["due"]
    assert ep.trial({"extra": {}}, ev, TODAY) is None
    # sin valoración base, el plazo vencido también se ve
    ev["pillars"][0]["kpis"][0]["eval"]["status"] = "red"
    assert ep.plan(None, None, {}, deadline=ep.trial(thesis, ev, TODAY))["status"] == "deadline"


def test_report_lists_declines_with_what_the_stock_did():
    import pandas as pd
    from app.application.services import report_service as rs
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.db.models import DBAsset
    db = SessionLocal()
    db.add(DBAsset(ticker="ZZEXR", company_name="x",
                   data={ep.LOG_KEY: [{"date": "2026-08-10", "status": "trim1", "text": "Recortar ⅓", "reason": "espero",
                                       "ratio": 1.6, "price": 100.0},
                                      {"date": "2026-01-10", "status": "trim1", "text": "viejo", "reason": "x"}]}))
    db.commit()
    try:
        df = pd.DataFrame({"ZZEXR": [100.0, 110.0, 120.0]},
                          index=pd.to_datetime(["2026-08-10", "2026-09-30", "2026-10-15"]))
        got = [e for e in rs.exit_declines(db, df, "2026-07-01", "2026-09-30") if e["ticker"] == "ZZEXR"]
        assert len(got) == 1 and got[0]["reason"] == "espero" and abs(got[0]["after_pct"] - 10.0) < 1e-9
    finally:
        db.query(DBAsset).filter(DBAsset.ticker == "ZZEXR").delete()
        db.commit()
        db.close()


def test_thesis_bands_set_fair_and_cuts():
    cfg = ep.settings_for(None, {"fair_multiple": 20, "trim1_multiple": 24, "trim2_multiple": 28})
    p = ep.plan(230, _live(), cfg, weekly=_weekly(230, 16), position=POS, today=TODAY)
    # justo: el de la tesis (20x), aunque la valoración base dé otro (25x)
    assert abs(p["fair_multiple"] - 20) < 1e-9 and abs(p["steps"][0]["multiple"] - 24) < 1e-9
    assert p["status"] == "above_fair"                              # 23x: por encima del justo (20x), bajo el corte (24x)
    assert ep.plan(250, _live(), cfg, weekly=_weekly(250, 16), position=POS, today=TODAY)["status"] == "trim1"


def test_review_proposal_and_yaml_rewrite():
    import yaml
    from app.application.services.thesis_review_service import _exit_plan, build_judge_prompt
    assert _exit_plan({"change": True, "fair_multiple": 30, "trim1_multiple": 28, "trim2_multiple": 40})["change"] is False
    ok = _exit_plan({"change": True, "fair_multiple": 26, "trim1_multiple": 32, "trim2_multiple": 38, "rationale": "nuevo"})
    assert ok["change"] and ok["trim1_multiple"] == 32 and ok["rationale"] == "nuevo"
    assert _exit_plan(None) == {"change": False, "reason": "", "rationale": ""}
    text = open("config/theses/msft.yaml", encoding="utf-8").read()
    new = ep.set_yaml_exit(text, {"fair_multiple": 26, "trim1_multiple": 32, "trim2_multiple": 38.5}, "Por qué: «x», 1:2")
    a, b = yaml.safe_load(text), yaml.safe_load(new)
    assert b["exit"]["trim2_multiple"] == 38.5 and b["exit"]["rationale"] == "Por qué: «x», 1:2"
    assert {k: v for k, v in a.items() if k != "exit"} == {k: v for k, v in b.items() if k != "exit"}   # lo demás, igual
    bare = text.replace(text[text.index("\n# Plan de salida"):text.index("\npillars:")], "")
    assert yaml.safe_load(ep.set_yaml_exit(bare, {"fair_multiple": 1, "trim1_multiple": 2, "trim2_multiple": 3}))["exit"]["trim1_multiple"] == 2
    thesis = {"ticker": "ZZ", "summary": "", "extra": {"exit": {"fair_multiple": 28, "trim1_multiple": 34, "trim2_multiple": 40,
                                                              "rationale": "bandas de la tesis"}}}
    prompt = build_judge_prompt(thesis, {"pillars": []}, [], {}, None, base_valuation={"growth": 0.14, "exit_multiple": 25})
    assert "recortar ⅓ a 34x" in prompt and "bandas de la tesis" in prompt and "crecimiento 14.0 %" in prompt


def test_estimate_cuts_pause_on_forward_basis():
    g = ep.earnings_guard({"2024": 10, "2025": 11}, 0.10, estimate_chg=-15)
    assert g["type"] == "estimates_cut" and "15 %" in g["short"]
    assert ep.earnings_guard({"2024": 10, "2025": 11}, 0.10, estimate_chg=-5) is None
    # sobre el BPA a 12 meses, en el corte y con previsiones a la baja: en pausa, no recortar
    p = ep.plan(400, _live(), ep.settings_for(None), weekly=_weekly(400, 16), position=POS, band_metric=10.0,
                estimate_chg=-12, today=TODAY)
    assert p["status"] == "paused" and p["guard"]["type"] == "estimates_cut"


def test_near_cut_notice_from_summary():
    last = {"steps": [{"n": 1, "price": 108.0, "done": False}, {"n": 2, "price": 130.0, "done": False}], "last_price": 100.0}
    assert ep._near(last) == {"n": 1, "gap": pytest_approx(8.0), "price": 108.0}
    assert ep._near({**last, "last_price": 90.0}) is None                      # +20 %: lejos
    done = {**last, "steps": [{**last["steps"][0], "done": True}, last["steps"][1]], "last_price": 125.0}
    assert ep._near(done)["n"] == 2                                             # recortado: mira la salida


def pytest_approx(v):
    import pytest
    return pytest.approx(v)


# --- Justo y cortes por empresa (ficha ↔ tesis) ---

def test_exit_cfg_company_wins_over_thesis_and_empty_is_auto():
    thesis = {"extra": {"exit": {"fair_multiple": 28, "trim1_multiple": 34, "trim2_multiple": 40, "valuation": False,
                                 "deadline": {"date": "2027-01-01"}}}}
    assert ep.exit_cfg({}, thesis)["trim1_multiple"] == 34                      # sin la de la empresa: la de la tesis
    own = {ep.CFG_KEY: {"fair_multiple": None, "trim1_multiple": 30, "trim2_multiple": None, "rationale": "mío"}}
    got = ep.exit_cfg(own, thesis)
    assert got["trim1_multiple"] == 30 and "fair_multiple" not in got and "trim2_multiple" not in got
    assert got["rationale"] == "mío" and got["valuation"] is False and got["deadline"]["date"] == "2027-01-01"
    cfg = ep.settings_for(None, got)
    assert cfg["trim1_multiple"] == 30 and "fair_multiple" not in cfg and cfg["trim2"] == 2.0   # el resto, automático
    assert ep.exit_cfg(own, None)["trim1_multiple"] == 30                          # empresa sin tesis


def test_validate_cfg_order_and_blanks():
    assert ep.validate_cfg({"fair_multiple": 20, "trim1_multiple": None, "trim2_multiple": 40}) == \
        {"fair_multiple": 20.0, "trim1_multiple": None, "trim2_multiple": 40.0}
    assert ep.validate_cfg({}) == {"fair_multiple": None, "trim1_multiple": None, "trim2_multiple": None}
    for bad in ({"fair_multiple": 30, "trim1_multiple": 25}, {"trim1_multiple": 30, "trim2_multiple": 30},
                {"fair_multiple": -1}):
        try:
            ep.validate_cfg(bad)
        except ValueError:
            continue
        raise AssertionError(f"debía rechazar {bad}")


def test_set_yaml_exit_partial_removes_blank_lines():
    import yaml
    text = "ticker: ZZ\nexit:\n  fair_multiple: 20\n  trim1_multiple: 30\n  trim2_multiple: 40\n\npillars: []\n"
    new = ep.set_yaml_exit(text, {"fair_multiple": None, "trim1_multiple": 32, "trim2_multiple": None})
    got = yaml.safe_load(new)["exit"]
    assert got == {"trim1_multiple": 32}
    assert ep.set_yaml_exit("ticker: ZZ\npillars: []\n", {}) == "ticker: ZZ\npillars: []\n"   # nada que escribir


def test_save_cfg_without_thesis_and_with_thesis_stay_in_sync(tmp_path):
    import yaml
    from app.application.services.thesis_service import load_thesis_yaml
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    from app.infrastructure.repositories.sqlalchemy_thesis_repository import SqlAlchemyThesisRepository
    db = SessionLocal()
    assets = SqlAlchemyAssetRepository(db)
    try:
        # sin tesis: solo la empresa
        cfg = ep.save_cfg(db, "ZZNOTH", {"fair_multiple": 18, "trim2_multiple": 45}, " porque sí ")
        assert cfg["fair_multiple"] == 18 and cfg["trim1_multiple"] is None and cfg["rationale"] == "porque sí"
        assert assets.get_asset_data("ZZNOTH")[ep.CFG_KEY]["trim2_multiple"] == 45
        try:
            ep.save_cfg(db, "ZZNOTH", {"fair_multiple": 50, "trim1_multiple": 40})
            raise AssertionError("orden inválido")
        except ValueError:
            pass
        assert assets.get_asset_data("ZZNOTH")[ep.CFG_KEY]["fair_multiple"] == 18      # lo inválido no guarda nada

        # con tesis: el YAML y la empresa quedan iguales, y queda anotado en el timeline
        src = open("config/theses/msft.yaml", encoding="utf-8").read().replace("ticker: MSFT", "ticker: ZZTHES", 1)
        path = tmp_path / "zzthes.yaml"
        path.write_text(src, encoding="utf-8")
        repo = SqlAlchemyThesisRepository(db)
        th = repo.import_spec(load_thesis_yaml(str(path)))
        ep.save_cfg(db, "ZZTHES", {"fair_multiple": 26, "trim1_multiple": 33, "trim2_multiple": None}, "mi razón", "revisé")
        block = yaml.safe_load(path.read_text(encoding="utf-8"))["exit"]
        assert block["fair_multiple"] == 26 and block["trim1_multiple"] == 33 and "trim2_multiple" not in block
        assert block["rationale"] == "mi razón"
        own = assets.get_asset_data("ZZTHES")[ep.CFG_KEY]
        assert own["fair_multiple"] == 26 and own["trim2_multiple"] is None
        events = repo.get_thesis(th["id"])["events"]
        assert any(e["title"].startswith("Plan de salida ajustado") and "→ 26x · 33x · auto" in (e["body"] or "") for e in events)

        # YAML editado a mano y reimportado: manda sobre la empresa
        path.write_text(path.read_text(encoding="utf-8").replace("fair_multiple: 26", "fair_multiple: 27"), encoding="utf-8")
        repo.import_spec(load_thesis_yaml(str(path)))
        assert assets.get_asset_data("ZZTHES")[ep.CFG_KEY]["fair_multiple"] == 27
    finally:
        db.close()


def test_cfg_review_fixes_no_rewrites_keep_on_import_clear_rationale(tmp_path):
    import yaml
    from app.application.services.thesis_service import load_thesis_yaml
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository
    from app.infrastructure.repositories.sqlalchemy_thesis_repository import SqlAlchemyThesisRepository
    db = SessionLocal()
    assets, repo = SqlAlchemyAssetRepository(db), SqlAlchemyThesisRepository(db)
    try:
        src = open("config/theses/msft.yaml", encoding="utf-8").read().replace("ticker: MSFT", "ticker: ZZREV", 1)
        path = tmp_path / "zzrev.yaml"
        path.write_text(src, encoding="utf-8")
        th = repo.import_spec(load_thesis_yaml(str(path)))
        ep.save_cfg(db, "ZZREV", {"fair_multiple": 26, "trim1_multiple": 33}, "razón vieja")
        n = len(repo.get_thesis(th["id"])["events"])
        ep.save_cfg(db, "ZZREV", {"fair_multiple": 26, "trim1_multiple": 33}, "razón vieja")   # igual: no escribe ni anota
        assert len(repo.get_thesis(th["id"])["events"]) == n
        ep.save_cfg(db, "ZZREV", {"fair_multiple": 26, "trim1_multiple": 33}, "otra razón")    # solo el porqué: sin evento
        assert len(repo.get_thesis(th["id"])["events"]) == n
        # borrar el porqué: se queda borrado en el YAML, en la empresa y en lo que se lee
        ep.save_cfg(db, "ZZREV", {"fair_multiple": 26, "trim1_multiple": 33}, "")
        assert "rationale" not in yaml.safe_load(path.read_text(encoding="utf-8"))["exit"]
        repo.import_spec(load_thesis_yaml(str(path)))
        data = assets.get_asset_data("ZZREV")
        assert not data[ep.CFG_KEY]["rationale"] and not ep.exit_cfg(data, repo.get_thesis(th["id"])).get("rationale")
        # None = dejar el que había
        ep.save_cfg(db, "ZZREV", {"fair_multiple": 26, "trim1_multiple": 33}, "vuelve")
        ep.save_cfg(db, "ZZREV", {"fair_multiple": 27, "trim1_multiple": 33}, None)
        assert assets.get_asset_data("ZZREV")[ep.CFG_KEY]["rationale"] == "vuelve"
        # YAML sin exit: no borra lo fijado; valor no numérico: no rompe la importación
        bare = src[:src.index("\nexit:")] + src[src.index("\npillars:"):]
        path.write_text(bare, encoding="utf-8")
        repo.import_spec(load_thesis_yaml(str(path)))
        assert assets.get_asset_data("ZZREV")[ep.CFG_KEY]["fair_multiple"] == 27
        assert ep.sync_from_thesis(assets, "ZZREV", {"extra": {"exit": {"fair_multiple": "28x", "trim1_multiple": 40}}})
        assert assets.get_asset_data("ZZREV")[ep.CFG_KEY]["trim1_multiple"] == 40
    finally:
        db.close()
