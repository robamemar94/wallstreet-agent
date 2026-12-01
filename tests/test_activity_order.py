from app.interfaces.views.market_views import activity_key, activity_move, lead_copy


def mv(name, pct, not_open=False, ext_pct=None, kind="pre", price=100.0):
    ext = {"kind": kind, "pct": ext_pct, "price": price * (1 + ext_pct / 100)} if ext_pct is not None else None
    return {"name": name, "pct": pct, "price": price, "not_open": not_open, "ext": ext}


def test_fila_de_hoy_solo_para_el_pre_market_de_al_menos_un_uno_por_ciento():
    assert lead_copy(mv("A", 1, True, 0.9)) is None                # pequeño: solo en «sin abrir», como dato secundario
    assert lead_copy(mv("A", 1, True, 3.0, kind="post")) is None   # post-market de madrugada: corrige su última sesión
    assert lead_copy(mv("A", 1, False, 3.0)) is None               # ya ha abierto hoy
    lead = lead_copy(mv("A", 2.0, True, -1.0))
    assert lead["lead"] and not lead["not_open"] and lead["pct"] == -1.0 and lead["session_pct"] == 2.0
    assert lead["price"] == 100.0   # el precio de la fila es el último cierre; el pre-market va junto al icono


def test_hoy_luego_pre_market_y_en_el_otro_modo_la_ultima_sesion():
    viejo = mv("viejo", 9.0, True, 2.0)
    rows = [viejo, lead_copy(viejo), mv("hoy", 0.5)]
    assert [(m["name"], bool(m.get("lead"))) for m in sorted(rows, key=activity_key)] == [("hoy", False), ("viejo", True), ("viejo", False)]


def test_cada_fila_va_a_su_lista_por_su_propia_cifra():
    m = mv("a", 5.0, True, -3.0)
    assert activity_move(m) > 0                 # «sin abrir»: su última sesión
    assert activity_move(lead_copy(m)) < 0      # hoy: su pre-market


def test_post_market_de_hoy_solo_si_es_de_la_sesion_de_hoy():
    import datetime
    from zoneinfo import ZoneInfo
    from app.interfaces.views import market_views as mvw
    now = datetime.datetime(2026, 10, 21, 23, 0, tzinfo=ZoneInfo("Europe/Madrid"))
    today = now.date()
    mvw.INDEX_CACHE["data"]["ZZTEST"] = {"last_date": today, "ext": {"kind": "post", "pct": -8.0, "date": "2026-10-21"}}
    try:
        assert mvw.post_today("ZZTEST", now)["pct"] == -8.0
        mvw.INDEX_CACHE["data"]["ZZTEST"]["ext"]["date"] = "2026-10-20"   # el de ayer no corrige la sesión de hoy
        assert mvw.post_today("ZZTEST", now) is None
        mvw.INDEX_CACHE["data"]["ZZTEST"]["ext"] = {"kind": "pre", "pct": 3.0, "date": "2026-10-21"}
        assert mvw.post_today("ZZTEST", now) is None
    finally:
        mvw.INDEX_CACHE["data"].pop("ZZTEST", None)
