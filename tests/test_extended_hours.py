import datetime

import pandas as pd

from app.interfaces.views import market_views as m


def _bars(ts_utc, price):
    return pd.DataFrame({"MSFT": [price]}, index=pd.DatetimeIndex([pd.Timestamp(ts_utc)]))


def test_post_market_of_last_session():
    data = {"MSFT": {"price": 100.0, "last_date": datetime.date(2026, 10, 15)}}
    q = m.extended_from_bars(_bars("2026-10-15 23:55+00:00", 99.0), data)["MSFT"]   # 19:55 en Nueva York
    assert q["kind"] == "post" and q["pct"] == -1.0 and q["time"] == "01:55"


def test_pre_market_of_today_and_regular_bar_ignored():
    data = {"MSFT": {"price": 100.0, "last_date": datetime.date(2026, 10, 15)}}
    assert m.extended_from_bars(_bars("2026-10-16 12:00+00:00", 102.0), data)["MSFT"]["kind"] == "pre"   # 8:00 NY
    assert m.extended_from_bars(_bars("2026-10-15 19:00+00:00", 102.0), data) == {}   # 15:00 NY: sesión normal
    assert m.extended_from_bars(_bars("2026-10-15 12:00+00:00", 102.0), data) == {}   # pre-market de la sesión ya hecha


def test_ext_quote_only_when_not_open():
    import zoneinfo
    mad = zoneinfo.ZoneInfo("Europe/Madrid")
    ext = {"pct": 1.0, "kind": "post", "date": "2026-10-15"}
    m.INDEX_CACHE["data"]["ZZZT"] = {"price": 1.0, "last_date": datetime.date(2026, 10, 15), "ext": ext}
    try:
        assert m.ext_quote("ZZZT", datetime.datetime(2026, 10, 16, 8, 0, tzinfo=mad)) == ext
        assert m.ext_quote("ZZZT", datetime.datetime(2026, 10, 15, 23, 0, tzinfo=mad)) is None   # ya ha abierto hoy
    finally:
        m.INDEX_CACHE["data"].pop("ZZZT")
    assert not m.is_us_listing("SAP.DE") and m.is_us_listing("MSFT")


def test_ext_tag_always_icon_and_value():
    """Siempre el mismo formato: icono y % (pequeño); en negrita desde ±3 %. icon_only (Actividad del día): solo el icono."""
    from app.infrastructure.templates import templates
    t = templates.env.from_string('{% from "_ui_macros.html" import ext_tag %}{{ ext_tag(e) }}')
    small = t.render(e={"pct": -0.52, "price": 536.65, "kind": "post", "time": "01:55"})
    big = t.render(e={"pct": -6.3, "price": 500.0, "kind": "post", "time": "01:55"})
    assert "bi-moon-stars-fill" in small and "ext-big" not in small and "Post-market: 536,65 (-0,52 %) · 01:55" in small and "-0,5%</span>" in small
    assert "ext-big" in big and "-6,3%</span>" in big
    assert t.render(e={"pct": 0.0, "price": 1, "kind": "pre", "time": "10:00"}).strip() == ""
    icon = templates.env.from_string('{% from "_ui_macros.html" import ext_tag %}{{ ext_tag(e, icon_only=true) }}')
    assert "%</span>" not in icon.render(e={"pct": -6.3, "price": 500.0, "kind": "pre", "time": "12:00"})


def test_stale_pill_puts_ext_icon_first():
    """En las tablas el icono va a la izquierda de la píldora, para que las píldoras queden alineadas."""
    from app.infrastructure.templates import templates
    t = templates.env.from_string('{% from "_ui_macros.html" import stale_pill %}{{ stale_pill(1.2, "2026-10-15", ext=e) }}')
    html = t.render(e={"pct": -1.52, "price": 536.65, "kind": "post", "time": "01:55"})
    assert html.index("ext-tag") < html.index("chg-pill")


def test_one_window_for_tables_and_portfolio():
    """Tablas (ext_quote) y cartera (ext_day) usan la misma ventana: el post-market de la última sesión vale hasta el
    pre-market siguiente (4:00 en Nueva York), también el fin de semana; el pre-market, hasta que abre."""
    from zoneinfo import ZoneInfo
    mad = ZoneInfo("Europe/Madrid")
    at = lambda *a: datetime.datetime(*a, tzinfo=mad)
    thu, fri = datetime.date(2026, 10, 15), datetime.date(2026, 10, 16)
    post = {"price": 101.0, "chg": 1.0, "pct": 1.0, "kind": "post", "time": "23:00", "date": fri.isoformat()}
    m.INDEX_CACHE["data"]["ZZZT"] = {"price": 100.0, "last_date": fri, "ext": post}
    try:
        assert m.ext_day("ZZZT", at(2026, 10, 16, 23, 0))["today"]
        assert m.post_today("ZZZT", at(2026, 10, 16, 23, 0)) and m.ext_quote("ZZZT", at(2026, 10, 16, 23, 0)) is None
        for when in (at(2026, 10, 17, 0, 30), at(2026, 10, 18, 12, 0), at(2026, 10, 19, 8, 0)):   # sábado, domingo, lunes 8:00
            assert m.ext_quote("ZZZT", when) == post
            assert m.ext_day("ZZZT", when) and not m.ext_day("ZZZT", when)["today"]
        assert m.next_premarket(fri) == datetime.datetime(2026, 10, 19, 4, 0, tzinfo=ZoneInfo("America/New_York"))
        assert m.ext_quote("ZZZT", at(2026, 10, 19, 10, 30)) is None and m.ext_day("ZZZT", at(2026, 10, 19, 10, 30)) is None
        # el post-market guardado de otra sesión no corrige la de hoy
        m.INDEX_CACHE["data"]["ZZZT"] = {"price": 100.0, "last_date": fri, "ext": {**post, "date": thu.isoformat()}}
        assert m.ext_day("ZZZT", at(2026, 10, 16, 23, 0)) is None and m.post_today("ZZZT", at(2026, 10, 16, 23, 0)) is None
        # pre-market: solo el de hoy y si su mercado aún no ha abierto
        pre = {**post, "kind": "pre", "date": fri.isoformat()}
        m.INDEX_CACHE["data"]["ZZZT"] = {"price": 100.0, "last_date": thu, "ext": pre}
        assert m.ext_day("ZZZT", at(2026, 10, 16, 11, 0))["kind"] == "pre" and m.ext_quote("ZZZT", at(2026, 10, 16, 11, 0))
        assert m.ext_day("ZZZT", at(2026, 10, 19, 11, 0)) is None   # el del viernes, el lunes ya no
        m.INDEX_CACHE["data"]["ZZZT"] = {"price": 100.0, "last_date": fri, "ext": pre}
        assert m.ext_day("ZZZT", at(2026, 10, 16, 16, 0)) is None
    finally:
        m.INDEX_CACHE["data"].pop("ZZZT", None)


def test_wants_ext_windows():
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    fri = datetime.date(2026, 10, 16)
    import time
    asked = {"last_date": fri, "ext": None, "ext_asked": time.time()}
    assert m._wants_ext(asked, datetime.datetime(2026, 10, 16, 17, 0, tzinfo=ny))        # post-market
    assert not m._wants_ext(asked, datetime.datetime(2026, 10, 16, 12, 0, tzinfo=ny))    # en sesión
    assert not m._wants_ext(asked, datetime.datetime(2026, 10, 17, 12, 0, tzinfo=ny))    # sábado, ya pedido
    assert m._wants_ext({"last_date": fri}, datetime.datetime(2026, 10, 17, 12, 0, tzinfo=ny))   # tras un reinicio
    # pedido a las 17:00 del viernes y nada más: el sábado se vuelve a pedir, para tener el post-market final
    early = datetime.datetime(2026, 10, 16, 17, 0, tzinfo=ny).timestamp()
    assert m._wants_ext({"last_date": fri, "ext": None, "ext_asked": max(early, m._STARTED)}, datetime.datetime(2026, 10, 17, 12, 0, tzinfo=ny)) == (early > m._STARTED)
    assert not m._wants_ext({"last_date": fri}, datetime.datetime(2026, 10, 16, 12, 0, tzinfo=ny))
    assert m._wants_ext({"last_date": fri}, datetime.datetime(2026, 10, 19, 5, 0, tzinfo=ny))     # pre-market del lunes


def test_ext_day_eur_corrects_session():
    from app.interfaces.views.portfolio_views import ext_day_eur
    post = {"price": 101.0, "chg": 1.0, "pct": 1.0, "kind": "post", "time": "23:00", "today": True}
    x = ext_day_eur(10, post, {"closed": False, "eur": 50.0, "last_abs": None}, 0.9)
    assert x["eur"] == 9.0 and x["session"] == 50.0 and x["total"] == 59.0
    x = ext_day_eur(10, {**post, "kind": "pre"}, {"closed": True, "eur": 0.0, "last_abs": 2.0}, 0.9)
    assert x["session"] is None and x["total"] == 9.0
    # post-market de madrugada (sesión ya no de hoy): solo lo del post-market, como arriba en el «hoy» de la cartera
    x = ext_day_eur(10, post, {"closed": True, "eur": 0.0, "last_abs": 2.0}, 0.9)
    assert x["session"] is None and x["total"] == 9.0


def test_stale_pill_always_last_session():
    """La píldora es siempre la última sesión (todas las filas, de EE. UU. o no); el pre/post-market va al lado."""
    from app.infrastructure.templates import templates
    t = templates.env.from_string('{% from "_ui_macros.html" import stale_pill %}{{ stale_pill(5.45, "2026-10-15", ext=e) }}')
    for e in ({"pct": -4.6, "price": 95.0, "kind": "pre", "time": "12:00"}, {"pct": 1.5, "price": 101.5, "kind": "pre", "time": "12:00"}):
        html = t.render(e=e)
        assert "+5,45%" in html and "bi-sunrise-fill" in html and html.index("ext-tag") < html.index("chg-pill")
    # sale desde ±0,5 %; en gris hasta ±3 %, luego en color y negrita
    assert "ext-tag" not in t.render(e={"pct": 0.8, "price": 100.8, "kind": "pre", "time": "12:00"})
    assert "ext-tag text-body-secondary" in t.render(e={"pct": 1.5, "price": 101.5, "kind": "pre", "time": "12:00"})
    assert "ext-tag text-danger ext-big" in t.render(e={"pct": -4.6, "price": 95.0, "kind": "pre", "time": "12:00"})
