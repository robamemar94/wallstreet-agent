import datetime

from app.application.services import market_events_service as m
from app.interfaces.views.portada_views import agenda_grid


def test_pick_macro_solo_los_elegidos_en_hora_de_madrid():
    rows = [
        {"event": "FOMC Decision Fed Funds Tgt Rate", "region": "US", "time": "2026-10-28 18:00:00+00:00",
         "period": "N/A", "actual": 4.0, "last": 3.88},
        {"event": "ECB Refinancing Rate *", "region": "EU", "time": "2026-10-29 13:15:00+00:00", "period": "Oct",
         "actual": float("nan"), "last": 2.65},
        {"event": "CPI YY, NSA", "region": "US", "time": "2026-11-10 13:30:00+00:00", "period": "Oct"},
        {"event": "CPI YY, NSA", "region": "US", "time": "2026-11-10 13:30:00+00:00", "period": "Oct"},   # repetido
        {"event": "Housing Starts Number", "region": "US", "time": "2026-11-18 13:30:00+00:00"},
        {"event": "CPI YY, NSA", "region": "JP", "time": "2026-11-18 23:30:00+00:00"},
    ]
    out = m.pick_macro(rows)
    assert [(e["label"], e["date"], e["hora"]) for e in out] == [
        ("Fed", "2026-10-28", "19:00"), ("BCE", "2026-10-29", "14:15"), ("IPC", "2026-11-10", "14:30")]
    assert out[0]["period"] is None and out[0]["actual"] == 4.0
    assert out[1]["actual"] is None and out[1]["last"] == 2.65


def test_pick_splits_solo_cartera():
    rows = [{"ticker": "SNDK", "time": "2026-11-20 05:00:00+00:00", "old": 1, "new": 8},
            {"ticker": "BW9.DE", "time": "2026-11-20 05:00:00+00:00", "old": 1, "new": 8},
            {"ticker": "XYZ", "time": "2026-11-20 05:00:00+00:00", "old": 10, "new": 1}]
    assert m.pick_splits(rows, ["sndk", "XYZ"]) == [
        {"date": "2026-11-20", "kind": "split", "ticker": "SNDK", "ratio": "8:1", "reverse": False},
        {"date": "2026-11-20", "kind": "split", "ticker": "XYZ", "ratio": "1:10", "reverse": True}]


def test_week_events_usa_la_cache_y_sin_cartera_no_pide_splits():
    calls = []

    def cache(kind, key, fetch, ttl_hours):
        calls.append((kind, key))
        return [{"kind": "macro"}] if kind == "agenda_macro" else [{"kind": "split"}]

    assert [e["kind"] for e in m.week_events(datetime.date(2026, 11, 6), [], cache=cache)] == ["macro"]
    assert calls == [("agenda_macro", "2026-11-02:2026-11-15")]
    assert len(m.week_events(datetime.date(2026, 11, 6), ["MSFT"], cache=cache)) == 2


def test_agenda_grid_pone_macro_y_splits_tras_los_resultados():
    empty = {"esta": {"upcoming": [], "dividends": [], "done": []}, "proxima": {"upcoming": [], "dividends": []}}
    agenda = {"esta": {"upcoming": [{"ticker": "MSFT", "date": "2026-11-10"}], "dividends": [], "done": []},
              "proxima": {"upcoming": [], "dividends": []}}
    events = [{"date": "2026-11-10", "kind": "macro", "label": "IPC", "hora": "14:30"},
              {"date": "2026-11-14", "kind": "split", "ticker": "SNDK", "ratio": "8:1", "reverse": False}]
    grid = agenda_grid(datetime.date(2026, 11, 9), agenda, empty, events)
    week = grid[0]["days"]
    assert [i["kind"] for i in week[1]["items"]] == ["results", "macro"]
    assert week[1]["items"][1]["ticker"] == "IPC"
    assert week[4]["items"][0]["kind"] == "split" and week[4]["items"][0]["weekend"]


def test_sin_hora_meses_en_espanol_y_ratio_con_coma():
    out = m.pick_macro([{"event": "Non-Farm Payrolls", "region": "US", "time": "2026-12-04 00:00:00+00:00", "period": "Dec"}])
    assert out[0]["date"] == "2026-12-04" and out[0]["hora"] is None and out[0]["period"] == "dic"
    rows = [{"ticker": "AAA", "time": "2026-11-20 05:00:00+00:00", "old": 2, "new": 3},
            {"ticker": "BBB", "time": "2026-11-20 05:00:00+00:00", "old": 1, "new": 1.5}]
    assert [s["ratio"] for s in m.pick_splits(rows, ["AAA", "BBB"])] == ["3:2", "1,5:1"]


def test_plantilla_agenda_pinta_macro_y_split():
    from app.infrastructure.templates import templates
    events = [{"date": "2026-11-10", "kind": "macro", "label": "IPC", "desc": "IPC de EE. UU., interanual", "unit": "%",
               "hora": "14:30", "period": "oct", "actual": None, "last": 3.7},
              {"date": "2026-11-06", "kind": "macro", "label": "Empleo", "desc": "Empleo no agrícola de EE. UU.", "unit": "k",
               "hora": "14:30", "period": "oct", "actual": -12.0, "last": 29.0},
              {"date": "2026-11-14", "kind": "split", "ticker": "SNDK", "ratio": "8:1", "reverse": False}]
    empty = {"esta": {"upcoming": [], "dividends": [], "done": []}, "proxima": {"upcoming": [], "dividends": []}}
    grid = agenda_grid(datetime.date(2026, 11, 9), empty, empty, events)
    grid[0]["days"][1]["items"] += [dict(events[0], ticker="IPC")] * 8   # fuerza el «+N»
    html = templates.env.get_template("_portada_agenda_semanas.html").render(
        grid=grid, agenda=empty, other=empty, dates_pending=[], theses_ids={})
    assert "IPC de EE. UU., interanual (oct) · 14:30 · anterior 3,70 %" in html
    assert "bi-scissors" in html and "8:1" in html
    assert "IPC, IPC" in html   # «+N» con la etiqueta, no con el ticker
