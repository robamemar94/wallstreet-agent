from app.application.services import quality_price_map_service as m


def test_point_below_min_quality_is_dropped():
    assert m._point("X", {"rules_score": "5/10", "verdict_score": "5/10"}, 10.0, "1") is None


def test_plano_redirects_to_tab():
    from fastapi.testclient import TestClient
    from main import app
    r = TestClient(app).get("/watchlist/plano", follow_redirects=False)
    assert r.headers["location"] == "/watchlist#plano"
