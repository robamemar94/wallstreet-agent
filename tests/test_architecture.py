"""Arquitectura → Plano: plazas por bloque, motores, próximo dinero, señales y cambios con su impuesto."""
import datetime

import pytest
from fastapi.testclient import TestClient

from app.application.services import architecture_service as arch

MOTORS = [{"key": "soft", "name": "Software", "industries": ["Software - Infrastructure"], "tickers": []},
          {"key": "ads", "name": "Publicidad", "industries": ["Internet Content & Information"], "tickers": ["META"]},
          {"key": "plagas", "name": "Servicios", "industries": [], "tickers": ["ROL"]},
          {"key": "salud", "name": "Salud", "industries": ["Diagnostics & Research"], "tickers": []}]
ROLES = [{"key": "CORE", "name": "Core", "min": 30, "max": 40, "slots": 2},
         {"key": "QUALITY", "name": "Quality", "min": 20, "max": 30, "slots": 2}]
CFG = {"roles": ROLES, "motors": MOTORS, "max_positions": 4, "max_swaps_per_year": 2}


def comp(t, role, held=True, zone=None, cagr=None):
    return {"ticker": t, "name": t, "role": role, "held": held, "val": {"zone": zone, "cagr": cagr} if zone else None}


def test_config_files_are_consistent():
    cfg = arch.load_config()
    assert [r["slots"] for r in cfg["roles"]] == [5, 4, 4, 2] and cfg["max_positions"] == 15
    assert sum(r["slots"] for r in cfg["roles"]) <= cfg["max_positions"]
    keys = [m["key"] for m in cfg["motors"]]
    assert len(keys) == len(set(keys))
    tickers = [t for m in cfg["motors"] for t in m.get("tickers") or []]
    assert len(tickers) == len(set(tickers)), "un ticker en dos motores"
    assert arch.load_config({"slots": {"CORE": 6}, "max_swaps_per_year": 0})["roles"][0]["slots"] == 6
    assert arch.load_config({"max_swaps_per_year": 0})["max_swaps_per_year"] == 0


def test_motor_priority_screen_then_yaml_then_industry():
    assert arch.resolve_motor("META", {"industry": "Software - Infrastructure"}, MOTORS) == "ads"
    assert arch.resolve_motor("MSFT", {"industry": "Software - Infrastructure"}, MOTORS) == "soft"
    assert arch.resolve_motor("META", {"motor": "salud"}, MOTORS) == "salud"
    assert arch.resolve_motor("X", {"motor": "inventado", "industry": "Otra"}, MOTORS) is None


def test_plan_slots_free_dup_band_and_next_money():
    companies = [comp("MSFT", "CORE"), comp("GOOG", "CORE"), comp("OMAB", "QUALITY"),
                 comp("ROL", "QUALITY", held=False, zone="barata", cagr=13.0), comp("IDXX", "QUALITY", held=False, zone="cara", cagr=3.0)]
    data = {"MSFT": {"industry": "Software - Infrastructure", "currency": "USD"},
            "GOOG": {"industry": "Software - Infrastructure", "currency": "USD"},
            "OMAB": {"currency": "USD"}, "ROL": {"verdict_score": "8.4/10"}, "IDXX": {"industry": "Diagnostics & Research"}}
    exposure = {"total_eur": 100.0, "positions": {"MSFT": {"weight": 50.0, "value_eur": 50.0, "cost_eur": 30.0},
                                                  "GOOG": {"weight": 40.0, "value_eur": 40.0, "cost_eur": 40.0},
                                                  "OMAB": {"weight": 10.0, "value_eur": 10.0, "cost_eur": 9.0}}}
    plan = arch.build(CFG, companies, exposure, data, sales={"ROL": "2026-10-22"})
    core, quality = plan["blocks"]
    assert (core["occupied"], core["free"], core["band"], core["dup_motors"]) == (2, 0, "alto", ["soft"])
    assert all(p["dup_motor"] for p in core["positions"])
    assert (quality["occupied"], quality["free"], quality["band"]) == (1, 1, "bajo")
    assert [c["ticker"] for c in quality["candidates"]] == ["ROL", "IDXX"]
    rol = quality["candidates"][0]
    assert rol["sold_on"] == "2026-10-22" and "vendida el 22/10/2026" in rol["score"]["why"]
    assert plan["next_money"]["block"] == "QUALITY" and plan["next_money"]["candidate"]["ticker"] == "ROL"
    assert plan["occupied"] == 3 and not plan["full"] and plan["no_motor"] == ["OMAB"]
    assert plan["usd_pct"] == 100.0


def test_residual_does_not_take_a_slot_and_signals():
    roles = [{"key": "OPTIONALITY", "name": "Opt", "min": 5, "max": 10, "slots": 2},
             {"key": "GROWTH", "name": "Growth", "min": 25, "max": 35, "slots": 2}]
    cfg = {**CFG, "roles": roles}
    companies = [comp("EVO", "OPTIONALITY"), comp("SBET", "OPTIONALITY"), comp("UBER", "GROWTH")]
    exposure = {"total_eur": 100.0, "positions": {"EVO": {"weight": 9.6}, "SBET": {"weight": 0.3}, "UBER": {"weight": 30.0}}}
    data = {"UBER": {"expected_growth": 0.07}}
    plan = arch.build(cfg, companies, exposure, data, theses={"EVO": "DEBILITADA"})
    opt, growth = plan["blocks"]
    assert (opt["occupied"], opt["free"]) == (1, 1)
    kinds = {p["ticker"]: [s["kind"] for s in p["signals"]] for p in opt["positions"]}
    assert kinds == {"EVO": ["move", "review"], "SBET": ["residual"]}
    assert [s["kind"] for s in growth["positions"][0]["signals"]] == ["move"]   # crecimiento < 10 %: ¿pasa a CORE?


def test_full_portfolio_proposes_swaps_not_buys():
    cfg = {**CFG, "roles": [{"key": "CORE", "name": "Core", "min": 30, "max": 40, "slots": 2}], "max_positions": 2}
    companies = [comp("MSFT", "CORE", zone="justo"), comp("GOOG", "CORE", zone="cara"),
                 comp("IDXX", "CORE", held=False, zone="ganga", cagr=15.0)]
    data = {"MSFT": {"industry": "Software - Infrastructure"}, "GOOG": {"industry": "Software - Infrastructure"},
            "IDXX": {"industry": "Diagnostics & Research", "verdict_score": "9/10"}}
    exposure = {"total_eur": 100.0, "positions": {"MSFT": {"weight": 60.0, "value_eur": 60_000.0, "cost_eur": 40_000.0},
                                                  "GOOG": {"weight": 40.0, "value_eur": 40_000.0, "cost_eur": 30_000.0}}}
    plan = arch.build(cfg, companies, exposure, data)
    assert plan["full"] and plan["next_money"]["candidate"] is None and plan["next_money"]["add_existing"]
    swap = plan["swaps"][0]
    assert (swap["out"]["ticker"], swap["in"]["ticker"]) == ("GOOG", "IDXX")
    assert swap["cost"]["tax_eur"] == round(6000 * 0.19 + 4000 * 0.21)


def test_full_portfolio_keeps_holding_against_similar_candidate():
    """No cortar ganadoras: con motor propio en el bloque, una candidata parecida (otro motor, misma zona) no la desbanca."""
    cfg = {**CFG, "roles": [{"key": "CORE", "name": "Core", "min": 30, "max": 40, "slots": 2}], "max_positions": 2}
    companies = [comp("MSFT", "CORE", zone="justo"), comp("META", "CORE", zone="justo"),
                 comp("IDXX", "CORE", held=False, zone="justo", cagr=10.0)]
    data = {"MSFT": {"industry": "Software - Infrastructure"}, "IDXX": {"industry": "Diagnostics & Research"}}
    exposure = {"total_eur": 100.0, "positions": {"MSFT": {"weight": 50.0, "value_eur": 50.0, "cost_eur": 40.0},
                                                  "META": {"weight": 50.0, "value_eur": 50.0, "cost_eur": 40.0}}}
    plan = arch.build(cfg, companies, exposure, data)
    assert plan["full"] and plan["swaps"] == []
    msft = plan["blocks"][0]["positions"][0]
    assert msft["score"]["points"] == plan["blocks"][0]["candidates"][0]["score"]["points"]


def test_swaps_only_in_blocks_with_repeated_motor_when_not_full():
    companies = [comp("MSFT", "CORE", zone="cara"), comp("ORCL", "CORE", zone="cara"),
                 comp("IDXX", "CORE", held=False, zone="ganga"),
                 comp("OMAB", "QUALITY", zone="cara"), comp("ROL", "QUALITY", held=False, zone="ganga")]
    data = {t: {"industry": "Software - Infrastructure"} for t in ("MSFT", "ORCL")}
    data.update(IDXX={"industry": "Diagnostics & Research"}, ROL={}, OMAB={})
    exposure = {"total_eur": 100.0, "positions": {"MSFT": {"weight": 40.0}, "ORCL": {"weight": 40.0}, "OMAB": {"weight": 20.0}}}
    plan = arch.build({**CFG, "max_positions": 15}, companies, exposure, data)
    assert [s["block"] for s in plan["swaps"]] == ["CORE"]


def test_next_money_without_valid_candidate():
    companies = [comp("MSFT", "CORE"), comp("WST", "QUALITY", held=False, zone="cara")]
    exposure = {"total_eur": 100.0, "positions": {"MSFT": {"weight": 100.0}}}
    data = {"MSFT": {"industry": "Software - Infrastructure"}, "WST": {"industry": "Software - Infrastructure", "verdict_score": "6/10"}}
    nm = arch.build(CFG, companies, exposure, data)["next_money"]
    assert nm["block"] == "QUALITY" and nm["candidate"] is None and nm["add_existing"] is False   # vacío: nada que ampliar


def test_texts_use_spanish_decimals():
    s = arch.score({"motor": None, "zone": "justo", "verdict": 8.4}, [], [], False, max_corr=0.55)
    assert "veredicto 8,4" in s["why"] and "correlación 0,55" in s["why"]
    sig = arch.signals({"weight": 9.6, "growth": None}, "OPTIONALITY", 5.0)
    assert sig[0]["text"].startswith("Pesa 9,6 %")


def test_cached_history_never_downloads(monkeypatch):
    import time
    import pandas as pd
    from app.application.services import price_monitor_service as pm
    raw = pd.DataFrame({"A": [1.0, 2.0], "B": [3.0, None]})
    monkeypatch.setattr(pm, "_cache", {"A,B": (time.time(), raw.ffill(), raw)})
    monkeypatch.setattr(pm, "download_history", lambda *a, **k: (_ for _ in ()).throw(AssertionError("descarga")))
    assert list(pm.cached_history(["B", "C", "A"]).columns) == ["B", "A"]
    assert pm.cached_history(["Z"]).empty


def test_swap_cost():
    c = arch.swap_cost(10_000, 5_000)
    assert c["tax_eur"] == 950 and c["edge_pp"] == pytest.approx(((10_000 / 9_050) ** 0.1 - 1) * 100, abs=0.05)
    assert arch.swap_cost(5_000, 8_000) == {"gain_eur": -3000, "tax_eur": 0, "edge_pp": 0.0, "loss": True}


def test_swaps_this_year_counts_only_this_year():
    sales = {"A": "2026-03-01", "B": "2025-12-30", "C": "2026-10-22"}
    assert arch.swaps_this_year(sales, today=datetime.date(2026, 11, 5)) == 2


def test_compact_for_prompt():
    companies = [comp("MSFT", "CORE"), comp("ROL", "QUALITY", held=False, zone="barata")]
    exposure = {"total_eur": 100.0, "positions": {"MSFT": {"weight": 100.0}}}
    c = arch.compact(arch.build(CFG, companies, exposure, {"MSFT": {"industry": "Software - Infrastructure"}}, sales={"ROL": "2026-10-22"}))
    assert c["max_positions"] == 4 and c["blocks"][0]["positions"][0]["motor"] == "Software"
    assert c["sold_last_12_months"] == {"ROL": "2026-10-22"} and c["candidate_motors"] == {"ROL": "Servicios"}


def test_endpoints_validate():
    from main import app
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.db.models import DBSetting
    client = TestClient(app)
    assert client.post("/ideal-portfolio/motor/MSFT", json={"motor": "inventado"}).status_code == 400
    assert client.post("/ideal-portfolio/motor/NOEXISTE.ZZ", json={"motor": "software"}).status_code == 404
    full = {"CORE": 5, "GROWTH": 4, "QUALITY": 4, "OPTIONALITY": 2}
    bad = [{"slots": {"CORE": 10, "GROWTH": 10}, "max_positions": 15, "max_swaps_per_year": 2},       # faltan roles
           {"slots": {**full, "CORE": 10}, "max_positions": 15, "max_swaps_per_year": 2},              # suman 20
           {"slots": {**full, "CORE": 2.7}, "max_positions": 15, "max_swaps_per_year": 2},             # no entero
           {"slots": {**full, "CORE": "x"}, "max_positions": 15, "max_swaps_per_year": 2},
           {"slots": full, "max_positions": 0, "max_swaps_per_year": 2},
           {"slots": full, "max_positions": 15}]
    for body in bad:
        assert client.post("/ideal-portfolio/plazas", json=body).status_code == 400, body
    r = client.post("/ideal-portfolio/plazas", json={"slots": {"CORE": 6, "GROWTH": 4, "QUALITY": 3, "OPTIONALITY": 2},
                                                     "max_positions": 15, "max_swaps_per_year": 1})
    assert r.status_code == 200
    db = SessionLocal()
    try:
        assert db.get(DBSetting, arch.SETTINGS_KEY).value["slots"]["CORE"] == 6
        db.delete(db.get(DBSetting, arch.SETTINGS_KEY))
        db.commit()
    finally:
        db.close()
