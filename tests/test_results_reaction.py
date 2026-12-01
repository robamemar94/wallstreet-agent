"""Icono «presentó resultados» de la Actividad del día: sale el día en que reacciona el precio (03/11/2026)."""
from datetime import date

import pytest

from app.application.services import results_reaction_service as rr

MON, TUE, WED, FRI = date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4), date(2026, 10, 30)


@pytest.fixture
def cache(monkeypatch):
    store, own = {}, {}
    monkeypatch.setattr(rr.market_cache, "peek", lambda kind, t: store.get(t))
    monkeypatch.setattr(rr, "_own_calendar", lambda: own)
    return store, own


def _last(day, kind, surprise=None):
    return {"last": {"date": day.isoformat(), "time": {"kind": kind, "madrid": "22:05"} if kind else None, "surprise_pct": surprise}}


@pytest.mark.parametrize("day, kind, row, shows", [
    (TUE, "pre", TUE, True),         # antes de la apertura: el mismo día
    (TUE, "time", TUE, True),        # en sesión: el mismo día
    (MON, "after", TUE, True),       # tras el cierre: al día siguiente
    (MON, "after", MON, False),      # ... y no el día en que presentó
    (FRI, "after", MON, True),       # un viernes tras el cierre, el lunes
    (FRI, "after", date(2026, 10, 30), False),
])
def test_us_reaction_day(cache, day, kind, row, shows):
    cache[0]["ANET"] = _last(day, kind)
    assert bool(rr.icon("ANET", row, today=max(row, day))) is shows


def test_europe_without_time_shows_on_the_results_day(cache):
    cache[0]["ASML.AS"] = _last(TUE, None)
    assert rr.icon("ASML.AS", TUE, today=TUE)
    assert rr.icon("ASML.AS", WED, today=WED) is None


def test_own_calendar_counts_as_the_results_day(cache):
    cache[1]["RMS.PA"] = {"date": TUE.isoformat(), "event": "Ventas del trimestre"}
    assert rr.icon("RMS.PA", TUE, today=TUE)


def test_not_published_yet_with_a_stale_next_still_uses_its_time(cache):
    """La caché sin renovar tras publicar: `next` sigue siendo la fecha y la hora previstas."""
    cache[0]["BKNG"] = {"next": MON.isoformat(), "next_time": {"kind": "after", "madrid": "22:00"}}
    assert rr.icon("BKNG", TUE, today=TUE) and rr.icon("BKNG", MON, today=MON) is None


def test_future_results_and_old_cache_show_nothing(cache):
    cache[0]["MELI"] = {"next": WED.isoformat(), "next_time": {"kind": "pre", "madrid": "13:00"}}
    assert rr.icon("MELI", TUE, today=TUE) is None                 # aún no ha presentado
    cache[0]["NVDA"] = {"last": {"date": MON.isoformat(), "surprise_pct": 3.0}}   # caché de antes de guardar la hora
    assert rr.icon("NVDA", MON, today=MON) is None and rr.icon("NVDA", TUE, today=TUE) is None


def test_tip_says_when_and_the_surprise(cache):
    cache[0]["ANET"] = _last(MON, "after", 7.66)
    assert rr.icon("ANET", TUE, today=TUE)["tip"] == "Resultados ayer tras el cierre · BPA +7,7 % frente a lo esperado"
    cache[0]["UBER"] = _last(FRI, "after")
    assert rr.icon("UBER", MON, today=MON)["tip"] == "Resultados el viernes tras el cierre"
    cache[0]["ROL"] = _last(TUE, "pre")
    assert rr.icon("ROL", TUE, today=TUE)["tip"] == "Resultados hoy antes de la apertura"


def test_reaction_day_skips_the_weekend():
    assert rr.reaction_day(FRI, "after") == MON
    assert rr.reaction_day(TUE, "after") == WED
    assert rr.reaction_day(FRI, "pre") == FRI and rr.reaction_day(FRI, None) == FRI
