import pandas as pd
from fastapi.testclient import TestClient


def _history(monkeypatch):
    from app.application.services import price_monitor_service as pm
    idx = pd.date_range("2026-01-01", periods=300, freq="D")
    df = pd.DataFrame({"ZZDIS": [100.0 + i * 0.1 for i in range(300)], "SPY": [400.0 + i * 0.4 for i in range(300)]}, index=idx)
    monkeypatch.setattr(pm, "download_history", lambda symbols, fill=True: df)


def test_discarded_add_tracking_delete(monkeypatch):
    from main import app
    from app.infrastructure.db.database import SessionLocal
    from app.infrastructure.db.models import DBAsset
    _history(monkeypatch)
    c = TestClient(app)
    db = SessionLocal()
    db.add(DBAsset(ticker="ZZDIS", company_name="Prueba", data={"currency": "EUR"})); db.commit()
    try:
        assert c.post("/api/descartadas", json={"ticker": "NOEXISTE9"}).status_code == 400
        assert c.post("/api/descartadas", json={"ticker": "ZZDIS", "date": "2099-01-01"}).status_code == 400
        assert c.post("/api/descartadas", json={"ticker": "ZZDIS", "date": "ayer"}).status_code == 400
        assert c.post("/api/descartadas", json={"ticker": "ZZDIS", "date": "2020-01-01"}).status_code == 400   # antes del histórico
        item = c.post("/api/descartadas", json={"ticker": " zzdis ", "date": "2026-01-11", "reason": " no lo entiendo "}).json()["item"]
        assert (item["ticker"], item["price"], item["currency"], item["reason"]) == ("ZZDIS", 101.0, "EUR", "no lo entiendo")
        got = [i for i in c.get("/api/descartadas").json()["items"] if i["id"] == item["id"]][0]
        assert got["now"] == 129.9 and got["move_pct"] == 28.6          # 101 → 129,9
        assert got["index_pct"] == 28.6 and got["verdict"] in ("acierto", "escapo")
        assert got["dec"] == 2
        # más allá del histórico descargado el seguimiento sigue con los cierres guardados al descartar
        from app.infrastructure.db.models import DBDiscarded
        row = db.get(DBDiscarded, item["id"])
        assert row.index_price == 404.0
        row.date, row.price, row.index_price = "2020-01-01", 100.0, 400.0
        db.commit()
        old = [i for i in c.get("/api/descartadas").json()["items"] if i["id"] == item["id"]][0]
        assert (old["price"], old["move_pct"], old["index_pct"]) == (100.0, 29.9, 29.9)          # 129,9 sobre 100; 519,6 sobre 400
        assert c.delete(f"/api/descartadas/{item['id']}").json() == {"status": "success"}
        assert c.delete(f"/api/descartadas/{item['id']}").status_code == 404
    finally:
        db.query(DBAsset).filter(DBAsset.ticker == "ZZDIS").delete(); db.commit(); db.close()
