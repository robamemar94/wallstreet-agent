from fastapi.testclient import TestClient


def test_lessons_api_and_ticker_view():
    from main import app
    from app.application.services import lessons_service as ls
    from app.infrastructure.db.database import SessionLocal
    c = TestClient(app)
    l = c.post("/api/lecciones", json={"title": "  Regla de prueba  ", "origin": "acierto", "pinned": True}).json()["lesson"]
    assert (l["title"], l["origin"], l["status"], l["source"], l["pinned"]) == ("Regla de prueba", "acierto", "hipotesis", "mia", True)
    assert c.post("/api/lecciones", json={"title": "  "}).status_code == 400
    assert c.post("/api/lecciones", json={"title": "x", "origin": "raro"}).status_code == 400
    assert c.post("/api/lecciones/999999", json={"title": "x"}).status_code == 404
    assert c.post(f"/api/lecciones/{l['id']}/ejemplos", json={"ticker": "NOEXISTE9"}).status_code == 400   # empresa desconocida
    db = SessionLocal()
    from app.infrastructure.db.models import DBAsset
    db.add(DBAsset(ticker="ZZLES", company_name="Prueba")); db.commit()
    ex = c.post(f"/api/lecciones/{l['id']}/ejemplos", json={"ticker": " zzles ", "note": "caso de prueba"}).json()["example"]
    assert (ex["ticker"], ex["note"]) == ("ZZLES", "caso de prueba")
    c.post(f"/api/lecciones/{l['id']}/ejemplos", json={"ticker": "ZZLES", "note": "otra"})       # mismo ticker: no se duplica
    got = ls.for_ticker(db, "zzles")
    assert [(g["id"], g["why"], len(g["examples"])) for g in got] == [(l["id"], "otra", 1)]
    html = c.get("/diario").text
    assert "Regla de prueba" in html and "ZZLES" in html
    assert "Regla de prueba" in c.get("/ticker/ZZLES/diario").text
    assert c.post(f"/api/lecciones/{l['id']}", json={"title": "Regla cambiada", "status": "confirmada", "pinned": False}).json()["lesson"]["status"] == "confirmada"
    assert c.delete(f"/api/lecciones/ejemplos/{ex['id']}").json() == {"status": "success"}
    assert c.delete(f"/api/lecciones/{l['id']}").json() == {"status": "success"}
    assert c.delete(f"/api/lecciones/{l['id']}").status_code == 404
    assert ls.for_ticker(db, "ZZLES") == []
    db.query(DBAsset).filter(DBAsset.ticker == "ZZLES").delete(); db.commit(); db.close()


def test_ai_proposals_are_pending_and_prompt_carries_the_decalogue():
    from main import app
    from app.application.services import lessons_service as ls, report_service as rs
    from app.infrastructure.db.database import SessionLocal
    c = TestClient(app)
    db = SessionLocal()
    fixed = ls.add(db, "Regla fijada de prueba ZZ", "porque sí", pinned=True)
    try:
        assert ls.add_proposals(db, [{"title": "Propuesta ZZ de la IA", "body": "datos", "origin": "acierto"},
                                     {"title": "propuesta zz de la ia"},                        # repetida (sin mayúsculas)
                                     {"title": "Regla fijada de prueba ZZ"},                    # ya existe
                                     {"title": "  "}, "basura", {"title": "Otra ZZ", "origin": "raro"}]) == 1
        prop = next(l for l in ls.all_lessons(db) if l["title"] == "Propuesta ZZ de la IA")
        assert (prop["proposed"], prop["source"], prop["status"], prop["pinned"]) == (True, "ia", "hipotesis", False)
        assert [d["title"] for d in ls.decalogue(db)].count("Propuesta ZZ de la IA") == 0     # pendiente: no entra en el prompt
        assert "Regla fijada de prueba ZZ" in [d["title"] for d in ls.decalogue(db)]
        assert "Propuesta ZZ de la IA" in c.get("/diario").text and "Propuestas de la IA" in c.get("/diario").text
        base = {"label": "T4 2026", "benchmark": "SPY", "kind": "Q"}
        q = rs.ai_prompt(base, {}, None, ls.decalogue(db))
        assert "Regla fijada de prueba ZZ" in q and '"lessons_applied"' in q and '"lesson_proposals"' in q and q.rstrip().endswith("}")
        assert "lessons_applied" not in rs.ai_prompt(base, {}) and "lessons_applied" not in rs.ai_prompt({**base, "kind": "M"}, None, None, ls.decalogue(db))
        assert ls.add_proposals(db, [{"title": "Rechazable ZZ", "origin": "error"}]) == 1
        gone = next(l for l in ls.all_lessons(db) if l["title"] == "Rechazable ZZ")
        assert c.delete(f"/api/lecciones/{gone['id']}").json() == {"status": "success"}              # descartar una propuesta…
        assert ls.add_proposals(db, [{"title": "rechazable zz"}]) == 0                               # …no se vuelve a proponer
        assert ls.add_proposals(db, [{"title": 123, "origin": None}]) == 1                           # basura de la IA: no rompe
        junk = next(l for l in ls.all_lessons(db) if l["title"] == "123")
        c.delete(f"/api/lecciones/{junk['id']}")
        assert c.post("/api/lecciones/999999/aceptar").status_code == 404
        assert c.post(f"/api/lecciones/{fixed['id']}/aceptar").status_code == 404            # solo las propuestas se aceptan
        assert c.post(f"/api/lecciones/{prop['id']}/aceptar").json() == {"status": "success"}
        assert ls.for_ticker(db, "NADA") == [] and not next(l for l in ls.all_lessons(db) if l["id"] == prop["id"])["proposed"]
    finally:
        for l in ls.all_lessons(db):
            if l["title"].endswith("ZZ") or l["title"].endswith("ZZ de la IA"):
                ls.delete(db, l["id"])
        db.close()
