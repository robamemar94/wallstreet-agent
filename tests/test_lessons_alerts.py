import datetime

from app.application.services import lessons_alerts_service as la

TODAY = datetime.date(2026, 10, 28)


def _buy(date, price, t="ZZLA"):
    return {"ticker": t, "date": date, "type": "BUY", "shares": 5.0, "price": price, "currency": "USD"}


def test_averaging_notice_needs_falling_run_recent_and_no_note():
    txs = [_buy("2026-09-01", 100.0), _buy("2026-09-17", 96.0), _buy("2026-10-08", 90.0)]
    held, assets = {"ZZLA"}, {"ZZLA": {"currency": "USD"}}
    got = la.averaging_notices(held, txs, {}, assets, {}, TODAY)
    assert len(got) == 1 and "3 compras seguidas a la baja (100,00 → 90,00 USD)" in got[0]["text"]
    assert got[0]["key"].endswith("|ZZLA|2026-09-01") and got[0]["href"] == "/ticker/ZZLA#diario"
    assert la.averaging_notices(held, txs, {}, assets, {"ZZLA": ["2026-09-20"]}, TODAY) == []          # nota desde que empezó
    assert len(la.averaging_notices(held, txs, {}, assets, {"ZZLA": ["2026-08-01"]}, TODAY)) == 1        # una nota anterior no cuenta
    assert la.averaging_notices(held, txs[:2], {}, assets, {}, TODAY) == []                              # solo 2 compras
    assert la.averaging_notices(held, txs + [_buy("2026-10-20", 95.0)], {}, assets, {}, TODAY) == []     # la última sube: sin racha de 3
    assert la.averaging_notices(held, txs, {}, assets, {}, datetime.date(2027, 3, 1)) == []              # ya no es reciente
    assert la.averaging_notices(set(), txs, {}, assets, {}, TODAY) == []                                 # no la tienes


def test_averaging_ignores_buys_before_a_sale_and_uses_split_adjusted_prices():
    sold = [_buy("2026-08-01", 120.0), _buy("2026-08-10", 110.0), {**_buy("2026-08-20", 105.0), "type": "SELL"},
            _buy("2026-09-17", 96.0), _buy("2026-10-08", 90.0)]
    assert la.averaging_notices({"ZZLA"}, sold, {}, {}, {}, TODAY) == []                                 # tras vender solo hay 2
    # split 2:1 el 10/09: sin ajustar, 100 → 55 → 50 parece una racha a la baja; ajustado es 50 → 55 → 50 y no lo es
    split = [_buy("2026-09-01", 100.0), _buy("2026-09-17", 55.0), _buy("2026-10-08", 50.0)]
    assert len(la.averaging_notices({"ZZLA"}, split, {}, {}, {}, TODAY)) == 1
    assert la.averaging_notices({"ZZLA"}, split, {"ZZLA": [("2026-09-10", 2.0)]}, {}, {}, TODAY) == []


def test_thresholds_come_from_settings_and_fall_back_to_defaults():
    assert la.thresholds(override={}) == la.DEFAULTS
    th = la.thresholds(override={"averaging_buys": 4, "recent_days": "x", "otro": 9})
    assert (th["averaging_buys"], th["recent_days"]) == (4.0, 45)
    txs = [_buy("2026-09-01", 100.0), _buy("2026-09-17", 96.0), _buy("2026-10-08", 90.0)]
    assert la.averaging_notices({"ZZLA"}, txs, {}, {}, {}, TODAY, th) == []                      # piden 4 compras


def test_averaging_text_has_no_decimals_in_currencies_without_cents():
    txs = [_buy("2026-09-01", 30000.0), _buy("2026-09-17", 29500.0), _buy("2026-10-08", 27000.0)]
    got = la.averaging_notices({"ZZLA"}, txs, {}, {"ZZLA": {"currency": "KRW"}}, {}, TODAY)
    assert "(30.000 → 27.000 KRW)" in got[0]["text"]


def test_rebuy_the_same_day_as_the_last_sale_counts():
    txs = [{**_buy("2026-09-01", 100.0), "type": "SELL"}, _buy("2026-09-01", 100.0), _buy("2026-09-17", 96.0), _buy("2026-10-08", 90.0)]
    assert len(la.averaging_notices({"ZZLA"}, txs, {}, {}, {}, TODAY)) == 1


def test_lesson_notices_are_silent_and_outside_the_inbox():
    from app.application.services import notification_service as ns
    item = {"key": "k", "group": "avisos", "type": "lesson_averaging", "kind": "lección · promediar", "ticker": "OMAB", "text": "x",
            "date": "2026-10-28", "read": False, "vigente": True, "portfolio": True, "mute": True}
    assert ns.filter_of(item) == "otros"                                   # la Bandeja deja fuera «otros»
    counts = ns.unread_counts([item])
    assert counts["total"] == counts["all"] == counts["quiet"] == counts["pendientes"] == 0          # ni campana ni globos
    assert ns.unread_counts([{**item, "mute": False}])["total"] == 1                                  # (sin mute sí contaría)
