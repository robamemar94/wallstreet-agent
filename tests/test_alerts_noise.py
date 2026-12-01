"""Alertas sin ruido: margen en los límites de zona, una alerta de valoración por empresa y día, y caídas que se
cierran o se reabren sin volver a avisar."""

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.application.services import alerts_service as al, base_valuation_service as bv, price_monitor_service as pm
from app.infrastructure.db.database import Base
from app.infrastructure.repositories.sqlalchemy_asset_repository import SqlAlchemyAssetRepository


E = {"price": 50.0, "ganga": 40.0, "fair": 70.0, "trim": 110.0}   # Justo hasta (70 + 110) / 2 = 90


def test_zone_needs_margin_to_change():
    # límite justo/caro en 90: a 90,5 sigue «justo» hasta pasar el 1 % (91)
    assert al.zone_with_margin(90.5, E, "JUSTO") == "JUSTO"
    assert al.zone_with_margin(91.5, E, "JUSTO") == "CARO"
    assert al.zone_with_margin(89.5, E, "CARO") == "CARO"
    assert al.zone_with_margin(88.5, E, "CARO") == "JUSTO"
    # sin zona anterior, la que toque
    assert al.zone_with_margin(60.0, E, None) == "JUSTO"
    # saltos grandes: la zona confirmada con el margen
    assert al.zone_with_margin(35.0, E, "CARO") == "GANGA"
    # «sobre Barato» (sin Justo) pasa a Justo/Caro al fijar el Justo, sin quedarse atascada
    assert al.zone_with_margin(60.0, E, "SOBRE BARATO") == "JUSTO"
    assert al.zone_with_margin(60.0, {**E, "fair": None}, "JUSTO") == "SOBRE BARATO"
    # sin nivel Barato no hay zona
    assert al.zone_with_margin(60.0, None, "CARO") is None


def _db(monkeypatch, cagrs, high=100.0, closes_fn=None):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    repo = SqlAlchemyAssetRepository(db)
    repo.save_asset_data("AAA", "status", "ACCEPTED")
    repo.toggle_favorite("AAA")
    it = iter(cagrs)
    def live(t, d, price):
        c = next(it)
        return {"cagr": c, "zone": bv.zone(c), "buy_price": 50.0, "inputs": {}}
    monkeypatch.setattr(bv, "live", live)
    monkeypatch.setattr(al.exit_plan_service, "entry_level", lambda t, d, price: E)
    idx = pd.date_range(end=pd.Timestamp.today().normalize(), periods=60, freq="B")
    monkeypatch.setattr(pm, "download_history", lambda symbols, fill=True: pd.DataFrame({"AAA": [high] * 60, "URTH": [100.0] * 60}, index=idx))
    return db, repo


def _val(db):
    return [h for h in al.get_alerts_data(db)["history"] if h["type"] == "VALORACIÓN"]


def test_wts_case_no_back_and_forth(monkeypatch):
    # precio rondando el límite justo/caro (90): ni Caro→Justo ni Justo→Caro
    db, repo = _db(monkeypatch, [10.0] * 5)
    for price in (89.6, 90.4, 89.8, 90.5, 90.2):
        al.run_alerts_scan({"AAA": price}, repo, db, {})
    assert _val(db) == []


def test_one_valuation_alert_per_day_and_reverting_removes_it(monkeypatch):
    db, repo = _db(monkeypatch, [10.0] * 5, high=10.0)   # máximo bajo: ninguna caída que mezcle avisos
    al.run_alerts_scan({"AAA": 100.0}, repo, db, {})            # caro (solo se registra)
    assert al.run_alerts_scan({"AAA": 80.0}, repo, db, {}) == 1   # caro → justo
    assert al.run_alerts_scan({"AAA": 45.0}, repo, db, {}) == 0   # justo → barato el mismo día: se actualiza la de hoy
    (a,) = _val(db)
    assert (a["old_status"], a["new_status"]) == ("CARO", "BARATO")
    al.run_alerts_scan({"AAA": 100.0}, repo, db, {})            # vuelve a caro el mismo día: no ha cambiado nada
    assert _val(db) == []


def _drops(db):
    return [h for h in al.get_alerts_data(db)["history"] if h["type"] == "CAÍDA"]


def test_drop_recovery_keeps_key_and_is_not_new(monkeypatch):
    db, repo = _db(monkeypatch, [None] * 10)
    monkeypatch.setattr(bv, "live", lambda t, d, p: None)
    al.run_alerts_scan({"AAA": 100.0}, repo, db, {})                 # primera pasada (sin caída)
    assert al.run_alerts_scan({"AAA": 88.0}, repo, db, {}) == 1      # −12 %: se abre el episodio
    key_open = al.build_alert_key(_drops(db)[0])
    assert al.run_alerts_scan({"AAA": 97.0}, repo, db, {}) == 0      # se recupera: cierre sin avisar
    (closed,) = _drops(db)
    assert closed["status"] == "cerrada" and al.build_alert_key(closed) == key_open


def test_drop_again_soon_reopens_without_alert_unless_worse(monkeypatch):
    db, repo = _db(monkeypatch, [None] * 10)
    monkeypatch.setattr(bv, "live", lambda t, d, p: None)
    al.run_alerts_scan({"AAA": 100.0}, repo, db, {})                 # primera pasada (sin caída)
    al.run_alerts_scan({"AAA": 88.0}, repo, db, {})                  # −12 %
    al.run_alerts_scan({"AAA": 97.0}, repo, db, {})                  # recuperada
    assert al.run_alerts_scan({"AAA": 89.0}, repo, db, {}) == 0      # vuelve a −11 %: mismo episodio, sin avisar
    (ep,) = _drops(db)
    assert ep["status"] == "abierta"
    assert al.run_alerts_scan({"AAA": 78.0}, repo, db, {}) == 1      # −22 %: peor que antes, ahora sí avisa


def test_limpia_cambios_de_zona_repetidos_en_30_dias():
    from app.application.services.alerts_service import drop_repeated_zone_changes
    z = lambda t, old, new, d: {"type": "VALORACIÓN", "ticker": t, "old_status": old, "new_status": new, "date": f"{d} 10:00:00"}
    hist = [z("SPGI", "PRECIO JUSTO", "BARATA", "2026-07-05"), z("SPGI", "PRECIO JUSTO", "BARATA", "2026-07-07"),   # repetida
            z("SPGI", "PRECIO JUSTO", "BARATA", "2026-07-21"),                                                    # repetida (16 d)
            z("SPGI", "BARATA", "PRECIO JUSTO", "2026-07-08"),                                                    # otro cambio: se queda
            z("SPGI", "PRECIO JUSTO", "BARATA", "2026-09-16"),                                                    # más de 30 d: se queda
            {"type": "CAÍDA", "ticker": "SPGI", "date": "2026-07-06 10:00:00"}]
    out = drop_repeated_zone_changes(hist)
    assert [h["date"][:10] for h in out if h["type"] == "VALORACIÓN"] == ["2026-07-05", "2026-07-08", "2026-09-16"]
    assert any(h["type"] == "CAÍDA" for h in out)
